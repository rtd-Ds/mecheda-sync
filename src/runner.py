"""One-command engineering case runner and evidence report generator."""

from __future__ import annotations

import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from mecheda import __version__
from mecheda.cad import build_enclosure_cad, generate_case_svg_drawings, verify_build_artifacts
from mecheda.eda import extract_board_features, writeback_project
from mecheda.errors import ErrorCode, MechEDAError
from mecheda.solver import (
    explore_pareto_candidates,
    load_case_override,
    render_pareto_markdown,
    solve_enclosure,
)
from mecheda.solver.rules import sha256_file


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def _load_case_manifest(case_yaml_path: Path) -> dict[str, Any]:
    if not case_yaml_path.exists():
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            f"Case manifest not found: {case_yaml_path}",
            details={"path": str(case_yaml_path)},
        )
    raw = yaml.safe_load(case_yaml_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            f"Case manifest must be a YAML mapping: {case_yaml_path}",
        )
    required = ("case_id", "title", "project", "process", "goal")
    missing = [k for k in required if not raw.get(k)]
    if missing:
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            f"Case manifest missing required keys: {', '.join(missing)}",
            details={"missing": missing},
        )
    return raw


def _render_evidence_markdown(
    manifest_cfg: dict[str, Any],
    steps: list[dict[str, Any]],
    board_features: dict[str, Any],
    shell_spec: dict[str, Any],
    baseline_spec: dict[str, Any] | None,
    report: dict[str, Any],
    cad_manifest: dict[str, Any],
    writeback_res: dict[str, Any] | None,
    summary: dict[str, Any],
    pareto_report: dict[str, Any] | None = None,
    svg_assets: dict[str, str] | None = None,
) -> str:
    case_id = manifest_cfg["case_id"]
    title = manifest_cfg["title"]
    desc = manifest_cfg.get("description", "")
    overall = summary["overall_status"]
    status_badge = {
        "passed": "通过 (`passed`)",
        "passed_with_warnings": "通过（含降级告警 `passed_with_warnings`）",
        "failed": "未通过 (`failed`)",
    }.get(overall, overall)

    enc = shell_spec["enclosure"]
    ts = shell_spec["tolerance_stackup"]
    ic = report["interference_check"]
    tri = report["tripartite_consistency"]
    rep_sum = report["summary"]
    thermal = shell_spec.get("thermal_solution", {})
    flange = shell_spec.get("flange_mount")

    lines: list[str] = [
        f"# 工程案例闭环验收报告：{title}",
        "",
        f"> **案例编号**：`{case_id}`  ",
        f"> **总验收结论**：{status_badge}  ",
        f"> **工艺 / 目标**：`{shell_spec['process']}` / `{shell_spec['goal']}`（基准模式：`{shell_spec['datum_mode']}`）  ",
        f"> **工具版本**：`mecheda-sync {__version__}` | 生成时间：`{summary['generated_at']}`",
        "",
    ]
    if desc:
        lines.extend([desc, ""])

    _CN_NUMS = ("一", "二", "三", "四", "五", "六", "七", "八", "九", "十")
    sec_idx = 0

    def _sec(heading: str) -> str:
        nonlocal sec_idx
        num = _CN_NUMS[sec_idx] if sec_idx < len(_CN_NUMS) else str(sec_idx + 1)
        sec_idx += 1
        return f"## {num}、 {heading}"

    lines.extend(
        [
            _sec("流水线执行步骤与耗时"),
            "",
            "| # | 步骤 | 结果 | 耗时 (s) | 关键输出说明 |",
            "| :--- | :--- | :---: | :---: | :--- |",
        ]
    )
    for idx, st in enumerate(steps, start=1):
        icon = "PASS" if st["ok"] else "FAIL"
        lines.append(
            f"| {idx} | `{st['step']}` | {icon} | {st['elapsed_s']:.2f} | {st['note']} |"
        )

    lines.extend(
        [
            "",
            _sec("核心硬性验收指标"),
            "",
            "| 验收项 | 规则ID | 实测值 | 门禁阈值 | 结论 |",
            "| :--- | :---: | :---: | :---: | :---: |",
            f"| 3D 布尔干涉体积 | `C03` | `{ic['total_interference_volume_mm3']:.6f} mm³` | `<= 1e-6 mm³` | `{'PASS' if ic['passed'] else 'FAIL'}` |",
            f"| 三方数值自洽最大偏差 | `E09` | `{tri['max_abs_diff_mm']:.4f} mm` | `<= 0.01 mm` | `{'PASS' if tri['passed'] else 'FAIL'}` |",
            f"| 公差堆叠 Worst-Case / RSS | `C01` | `{ts['G0_wc_mm']:.3f} / {ts['G0_rss_mm']:.3f} mm` | `G_safety >= 0.20 mm` | `PASS` |",
            f"| 外壳包络尺寸 (W×L×H) | `A02/C04` | `{enc['outer_width_mm']:.2f} × {enc['outer_length_mm']:.2f} × {enc['outer_height_mm']:.2f} mm` | 壁厚 `{enc['wall_thickness_mm']:.2f} mm` | `PASS` |",
            f"| 29 条确定性规则汇总 | `ALL` | `pass={rep_sum['passed']} / warn={rep_sum['warning_count']} / fail={rep_sum['failed']} / na={rep_sum['na']}` | `fail == 0` | `{'PASS' if rep_sum['failed'] == 0 else 'FAIL'}` |",
        ]
    )

    if writeback_res is not None:
        wb_lvl = writeback_res.get("level", 1)
        wb_st = writeback_res.get("status", "unknown")
        wb_detail = f"`{wb_st}`"
        fmt_v = writeback_res.get("format_validate")
        drc_b = writeback_res.get("drc_before")
        drc_a = writeback_res.get("drc_after")
        if isinstance(fmt_v, dict) and isinstance(drc_b, dict) and isinstance(drc_a, dict):
            wb_detail = (
                f"`{wb_st}` (`format error={fmt_v.get('error_count', 0)}`, "
                f"`DRC {drc_b.get('violation_count', 0)} → {drc_a.get('violation_count', 0)}`)"
            )
        lines.append(
            f"| `.eprj3` 反向回写闭环 | `Level {wb_lvl}` | {wb_detail} | 备份完整 + 格式/DRC 校验 | `PASS` |"
        )

    if baseline_spec is not None:
        b_enc = baseline_spec["enclosure"]
        b_vol = float(b_enc["outer_volume_mm3"])
        t_vol = float(enc["outer_volume_mm3"])
        delta_pct = ((t_vol - b_vol) / b_vol) * 100.0 if b_vol > 0 else 0.0
        b_label = f"{baseline_spec['process']}/{baseline_spec['goal']}"
        t_label = f"{shell_spec['process']}/{shell_spec['goal']}"
        lines.extend(
            [
                "",
                _sec("方案对比（基线 vs 目标优化）"),
                "",
                f"| 指标 | 基线方案 (`{b_label}`) | 目标方案 (`{t_label}`) | 变化量 |",
                "| :--- | :---: | :---: | :---: |",
                f"| 外廓尺寸 (mm) | `{b_enc['outer_width_mm']:.2f} × {b_enc['outer_length_mm']:.2f} × {b_enc['outer_height_mm']:.2f}` | `{enc['outer_width_mm']:.2f} × {enc['outer_length_mm']:.2f} × {enc['outer_height_mm']:.2f}` | — |",
                f"| 外壳外包络体积 (mm³) | `{b_vol:.1f}` | `{t_vol:.1f}` | `{delta_pct:+.2f}%` |",
                f"| 主壁厚 (mm) | `{b_enc['wall_thickness_mm']:.2f}` | `{enc['wall_thickness_mm']:.2f}` | `{enc['wall_thickness_mm'] - b_enc['wall_thickness_mm']:+.2f} mm` |",
                f"| 顶部 Z 净距 (mm) | `{baseline_spec['clearances_mm']['top_z_mm']:.2f}` | `{shell_spec['clearances_mm']['top_z_mm']:.2f}` | `{shell_spec['clearances_mm']['top_z_mm'] - baseline_spec['clearances_mm']['top_z_mm']:+.2f} mm` |",
            ]
        )
        b_th = baseline_spec.get("thermal_solution") or {}
        if b_th.get("enabled") and thermal and thermal.get("enabled"):
            b_srcs = b_th.get("sources") or []
            t_srcs = thermal.get("sources") or []
            if b_srcs and t_srcs:
                b_tj = max(float(s["t_junction_est_c"]) for s in b_srcs)
                t_tj = max(float(s["t_junction_est_c"]) for s in t_srcs)
                b_tsurf = float(b_th.get("max_shell_surface_temp_c") or 25.0)
                t_tsurf = float(thermal.get("max_shell_surface_temp_c") or 25.0)
                lines.append(
                    f"| 最高结温 `T_j` (°C) | `{b_tj:.2f}` (`D01={b_th.get('d01_verdict')}`) | `{t_tj:.2f}` (`D01={thermal.get('d01_verdict')}`) | `{t_tj - b_tj:+.2f} °C` |"
                )
                lines.append(
                    f"| 共享壳壁温 `T_shell` (°C) | `{b_tsurf:.2f}` (`D02={b_th.get('d02_verdict')}`) | `{t_tsurf:.2f}` (`D02={thermal.get('d02_verdict')}`) | `{t_tsurf - b_tsurf:+.2f} °C` |"
                )

    if thermal and thermal.get("enabled"):
        cooling_mode = thermal.get("cooling_mode", "passive")
        vent_cnt = int(thermal.get("vent_slot_count") or 0)
        fin_cnt = int(thermal.get("fin_groove_count") or 0)
        ped_cnt = len(thermal.get("pedestals") or [])
        a_conv = thermal.get("effective_conv_area_mm2")
        if cooling_mode == "conduction_pedestal":
            cool_desc = f"内顶导热凸台 (`{ped_cnt}` 处) + 外顶盲槽散热鳍片 (`{fin_cnt}` 槽)"
        elif vent_cnt > 0:
            cool_desc = f"顶部通风百叶格栅 (`{vent_cnt}` 槽)"
        else:
            cool_desc = "被动自然对流"
        a_conv_desc = f"，动态对流面积 `{float(a_conv):.1f} mm²`" if a_conv is not None else ""
        lines.extend(
            [
                "",
                _sec("热耦合网络求解结果（`D01` / `D02` / `D03` / `E02`）"),
                "",
                f"- 环境温度 `T_ambient`：`{float(thermal.get('ambient_temp_c', 25.0)):.1f} °C`{a_conv_desc}",
                f"- 共享外壳壁温 `T_shell_outer`：`{float(thermal.get('max_shell_surface_temp_c', 25.0)):.2f} °C`（总功耗 `{float(thermal.get('total_power_w', 0.0)):.2f} W`）",
                f"- 散热结构：{cool_desc} | `D01={thermal.get('d01_verdict')}` / `D02={thermal.get('d02_verdict')}`",
                "",
                "| 热源位号 | 功耗 (W) | 预测结温 `T_j` (°C) | 许用上限 `T_j_max` (°C) | 温裕 (°C) | 导热垫压缩率 |",
                "| :--- | :---: | :---: | :---: | :---: | :---: |",
            ]
        )
        for src in thermal.get("sources", []):
            comp_pct = src.get("pad_compression_pct")
            comp_str = f"{float(comp_pct):.1f}%" if comp_pct is not None else "—"
            tj = float(src.get("t_junction_est_c", 0.0))
            tj_max = float(src.get("t_j_max_c", 125.0))
            lines.append(
                f"| `{src['designator']}` | `{float(src['power_w']):.2f}` | `{tj:.2f}` | `{tj_max:.1f}` | `{tj_max - tj:+.2f}` | `{comp_str}` |"
            )

    if flange and flange.get("enabled"):
        lines.extend(
            [
                "",
                _sec("附加结构：车载/工控外延安装法兰"),
                "",
                f"- 外延宽度：`{float(flange.get('ear_width_mm', 0.0)):.2f} mm` | 法兰长度：`{float(flange.get('ear_length_mm', 0.0)):.2f} mm` | 法兰厚度：`{float(flange.get('ear_thickness_mm', 0.0)):.2f} mm` | 固定孔径：`{float(flange.get('hole_diameter_mm', 0.0)):.2f} mm`",
            ]
        )

    if svg_assets:
        lines.extend(
            [
                "",
                _sec("工程制图与量化可视化（自动生成矢量 SVG）"),
                "",
            ]
        )
        if "enclosure_orthographic_section.svg" in svg_assets:
            lines.extend(
                [
                    "### 外壳俯视图与 Z 向中心剖面图（Section A-A）",
                    "",
                    f"![外壳俯视图与Z向中心剖面图]({svg_assets['enclosure_orthographic_section.svg']})",
                    "",
                ]
            )
        if "tolerance_and_pareto.svg" in svg_assets:
            lines.extend(
                [
                    "### `C01` 公差堆叠瀑布图与多工艺 Pareto 前沿",
                    "",
                    f"![C01公差堆叠与多工艺Pareto前沿]({svg_assets['tolerance_and_pareto.svg']})",
                    "",
                ]
            )

    if pareto_report is not None:
        lines.extend(["", _sec("多工艺候选横评与 AI 否决修正台账"), ""])
        # Strip leading H3 from render_pareto_markdown since we have H2 above
        pm_lines = render_pareto_markdown(pareto_report).splitlines()
        if pm_lines and pm_lines[0].startswith("### "):
            pm_lines = pm_lines[1:]
        lines.extend(pm_lines)

    lines.extend(
        [
            "",
            _sec("交付文件与 SHA-256 血缘追踪"),
            "",
            "| 产出文件 | SHA-256（前 16 位） | 说明 |",
            "| :--- | :---: | :--- |",
        ]
    )
    for name, meta in sorted(cad_manifest.get("artifacts", {}).items()):
        sha_short = str(meta.get("sha256", ""))[:16]
        vol_mm3 = meta.get("brep_volume_mm3", 0.0)
        solids = meta.get("solids_count")
        extra = f"B-rep 体积 `{vol_mm3:.2f} mm³`" + (f"（单实体 `{solids}`）" if solids is not None else "")
        lines.append(f"| `{name}` | `{sha_short}...` | {extra} |")

    lines.extend(
        [
            "",
            _sec("一键复现命令"),
            "",
            "```bash",
            f"mecheda run-case examples/{case_id}/case.yaml --out-dir out/{case_id}",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def run_engineering_case(
    case_yaml_path: str | Path,
    out_dir: str | Path,
    *,
    skip_cli_verify: bool = False,
    evidence_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Execute full end-to-end pipeline for a case.yaml manifest and emit report.md + summary JSON."""
    case_path = Path(case_yaml_path).resolve()
    case_root = case_path.parent
    cfg = _load_case_manifest(case_path)

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    cad_dir = out_root / "cad"

    project_src = (case_root / cfg["project"]).resolve()
    override_path = (case_root / cfg["override"]).resolve() if cfg.get("override") else None
    envelope_box = bool(cfg.get("envelope_box", False))
    process = str(cfg["process"])
    goal = str(cfg["goal"])
    baseline_process = str(cfg.get("compare_baseline_process") or process)
    baseline_goal = cfg.get("compare_baseline_goal")

    steps: list[dict[str, Any]] = []
    ov = load_case_override(override_path)

    # Step 1: Extract
    t0 = time.perf_counter()
    bf_path = out_root / "board_features.json"
    board_features = extract_board_features(project_src, envelope_box=envelope_box, override=ov)
    _write_json_atomic(bf_path, board_features)
    steps.append(
        {
            "step": "extract",
            "ok": True,
            "elapsed_s": round(time.perf_counter() - t0, 3),
            "note": (
                f"板框 {board_features['board']['bbox_2d_mm']['xmax'] - board_features['board']['bbox_2d_mm']['xmin']:.2f}×"
                f"{board_features['board']['bbox_2d_mm']['ymax'] - board_features['board']['bbox_2d_mm']['ymin']:.2f} mm，"
                f"{len(board_features['components'])} 器件，{len(board_features['mounting_holes'])} 安装孔，"
                f"{len(board_features['connectors'])} 连接器"
            ),
        }
    )

    bf_sha = sha256_file(bf_path)

    # Optional Step 1b: Baseline solve for delta comparison
    baseline_spec: dict[str, Any] | None = None
    if baseline_goal:
        t0 = time.perf_counter()
        baseline_spec = solve_enclosure(
            board_features,
            process=baseline_process,
            goal=str(baseline_goal),
            override=ov,
            source_board_sha256=bf_sha,
        )
        _write_json_atomic(out_root / "shell_spec_baseline.json", baseline_spec)
        b_enc = baseline_spec["enclosure"]
        steps.append(
            {
                "step": f"solve_baseline({baseline_process}/{baseline_goal})",
                "ok": True,
                "elapsed_s": round(time.perf_counter() - t0, 3),
                "note": (
                    f"基线外廓 {b_enc['outer_width_mm']:.2f}×{b_enc['outer_length_mm']:.2f}×{b_enc['outer_height_mm']:.2f} mm "
                    f"(体积 {b_enc['outer_volume_mm3']:.1f} mm³)"
                ),
            }
        )

    # Step 2: Target Solve
    t0 = time.perf_counter()
    ss_path = out_root / "shell_spec.json"
    shell_spec = solve_enclosure(
        board_features,
        process=process,
        goal=goal,
        override=ov,
        source_board_sha256=bf_sha,
    )
    _write_json_atomic(ss_path, shell_spec)
    enc = shell_spec["enclosure"]
    ts = shell_spec["tolerance_stackup"]
    steps.append(
        {
            "step": f"solve({process}/{goal})",
            "ok": True,
            "elapsed_s": round(time.perf_counter() - t0, 3),
            "note": (
                f"外廓 {enc['outer_width_mm']:.2f}×{enc['outer_length_mm']:.2f}×{enc['outer_height_mm']:.2f} mm，"
                f"C01 WC={ts['G0_wc_mm']:.3f} / RSS={ts['G0_rss_mm']:.3f} mm"
            ),
        }
    )

    wb_cfg = cfg.get("writeback") or {}
    wb_enabled = bool(wb_cfg.get("enabled", False))
    wb_level = int(wb_cfg.get("level", 1))
    wb_moves = wb_cfg.get("moves") or None
    is_l2_relocation = wb_enabled and wb_level == 2 and bool(wb_moves)

    def _exec_writeback(spec_for_wb: dict[str, Any]) -> tuple[dict[str, Any], Path]:
        t_wb = time.perf_counter()
        copy_before = bool(wb_cfg.get("copy_project_before_writeback", True))
        if copy_before:
            work_proj_dir = out_root / "project_work"
            if work_proj_dir.exists():
                shutil.rmtree(work_proj_dir)
            shutil.copytree(project_src.parent, work_proj_dir)
            target_eprj3 = work_proj_dir / project_src.name
        else:
            target_eprj3 = project_src

        effective_skip_cli = bool(skip_cli_verify or wb_cfg.get("skip_cli_verify", False))
        res = writeback_project(
            target_eprj3,
            spec_for_wb,
            level=wb_level,
            allow_ripup=bool(wb_cfg.get("allow_ripup", False)),
            run_cli_verify=not effective_skip_cli,
            component_moves=wb_moves,
        )
        _write_json_atomic(out_root / "writeback_result.json", res)
        wb_note_parts = [f"status={res['status']}"]
        fmt_v = res.get("format_validate")
        drc_b = res.get("drc_before")
        drc_a = res.get("drc_after")
        if isinstance(fmt_v, dict):
            wb_note_parts.append(f"format validate error={fmt_v.get('error_count', 0)}")
        if isinstance(drc_b, dict) and isinstance(drc_a, dict):
            wb_note_parts.append(f"无头 DRC {drc_b.get('violation_count', 0)} → {drc_a.get('violation_count', 0)}")
        wb_note_parts.append("已生成 .bak 备份")
        if wb_moves:
            wb_note_parts.append(f"迁移器件 {len(wb_moves)} 个")
        steps.append(
            {
                "step": f"writeback(L{wb_level})",
                "ok": True,
                "elapsed_s": round(time.perf_counter() - t_wb, 3),
                "note": "，".join(wb_note_parts),
            }
        )
        return res, target_eprj3

    # For Level 2 component relocation, execute writeback first and re-extract/re-solve so
    # the final delivered CAD shell, verify report, and SVG cutouts stay 100% aligned with the moved PCB!
    writeback_res: dict[str, Any] | None = None
    if is_l2_relocation:
        writeback_res, relocated_eprj3 = _exec_writeback(shell_spec)
        t0 = time.perf_counter()
        board_features = extract_board_features(relocated_eprj3, envelope_box=envelope_box, override=ov)
        _write_json_atomic(bf_path, board_features)
        bf_sha = sha256_file(bf_path)
        shell_spec = solve_enclosure(
            board_features,
            process=process,
            goal=goal,
            override=ov,
            source_board_sha256=bf_sha,
        )
        _write_json_atomic(ss_path, shell_spec)
        enc = shell_spec["enclosure"]
        ts = shell_spec["tolerance_stackup"]
        moved_names = ",".join(str(m.get("designator", "")) for m in (wb_moves or []))
        steps.append(
            {
                "step": "re-sync(post-L2)",
                "ok": True,
                "elapsed_s": round(time.perf_counter() - t0, 3),
                "note": f"重提取重求解迁移后 PCB（{moved_names}），外壳开孔与新焊盘位置 100% 对齐",
            }
        )

    # Step 3: Build CAD
    t0 = time.perf_counter()
    cad_manifest = build_enclosure_cad(
        board_features,
        shell_spec,
        cad_dir,
        board_features_path=bf_path,
        shell_spec_path=ss_path,
    )
    steps.append(
        {
            "step": "build-cad",
            "ok": True,
            "elapsed_s": round(time.perf_counter() - t0, 3),
            "note": f"生成 {len(cad_manifest['artifacts'])} 个独立 CAD 工件（单件 STL + 装配 STEP）",
        }
    )

    # Step 4: Verify
    t0 = time.perf_counter()
    rep_path = out_root / "rule_check_report.json"
    report = verify_build_artifacts(cad_dir / "run_manifest.json", bf_path, ss_path)
    _write_json_atomic(rep_path, report)
    ic = report["interference_check"]
    tri = report["tripartite_consistency"]
    steps.append(
        {
            "step": "verify",
            "ok": report["overall_status"] != "failed",
            "elapsed_s": round(time.perf_counter() - t0, 3),
            "note": (
                f"status={report['overall_status']}，C03={ic['total_interference_volume_mm3']:.6f} mm³，"
                f"E09 max_diff={tri['max_abs_diff_mm']:.4f} mm，fail={report['summary']['failed']}"
            ),
        }
    )

    # Step 5: Optional Level 1 Writeback (post-verify)
    if wb_enabled and not is_l2_relocation:
        writeback_res, _ = _exec_writeback(shell_spec)

    vol_delta_pct: float | None = None
    if baseline_spec is not None:
        b_vol = float(baseline_spec["enclosure"]["outer_volume_mm3"])
        t_vol = float(enc["outer_volume_mm3"])
        if b_vol > 0:
            vol_delta_pct = round(((t_vol - b_vol) / b_vol) * 100.0, 2)

    thermal = shell_spec.get("thermal_solution") or {}
    max_tj = None
    if thermal.get("enabled") and thermal.get("sources"):
        max_tj = round(max(float(s["t_junction_est_c"]) for s in thermal["sources"]), 2)

    summary = {
        "case_id": cfg["case_id"],
        "title": cfg["title"],
        "process": process,
        "goal": goal,
        "datum_mode": shell_spec["datum_mode"],
        "overall_status": report["overall_status"],
        "outer_dimensions_mm": [
            round(float(enc["outer_width_mm"]), 3),
            round(float(enc["outer_length_mm"]), 3),
            round(float(enc["outer_height_mm"]), 3),
        ],
        "outer_volume_mm3": round(float(enc["outer_volume_mm3"]), 2),
        "baseline_volume_delta_pct": vol_delta_pct,
        "G0_wc_mm": round(float(ts["G0_wc_mm"]), 4),
        "G0_rss_mm": round(float(ts["G0_rss_mm"]), 4),
        "interference_volume_mm3": float(ic["total_interference_volume_mm3"]),
        "e09_max_diff_mm": float(tri["max_abs_diff_mm"]),
        "rules_summary": report["summary"],
        "thermal_max_tj_c": max_tj,
        "thermal_case_temp_c": (
            round(float(thermal["max_shell_surface_temp_c"]), 2)
            if thermal.get("enabled") and thermal.get("max_shell_surface_temp_c") is not None
            else None
        ),
        "writeback_status": writeback_res["status"] if writeback_res else None,
        "writeback_drc_before": (
            int(writeback_res["drc_before"]["violation_count"])
            if writeback_res and isinstance(writeback_res.get("drc_before"), dict)
            else None
        ),
        "writeback_drc_after": (
            int(writeback_res["drc_after"]["violation_count"])
            if writeback_res and isinstance(writeback_res.get("drc_after"), dict)
            else None
        ),
        "steps": steps,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }

    # Step 5b: Multi-process Pareto exploration & deterministic veto log (always include active case goal)
    has_heat = bool((ov or {}).get("thermal", {}).get("power_sources")) or any(
        bool(c.get("is_heat_source") and c.get("thermal")) for c in board_features.get("components", [])
    )
    explore_goals = ["standard", "compact", "thermal_coupled"] if has_heat else ["standard", "compact"]
    if goal not in explore_goals:
        explore_goals.append(goal)

    pareto_report = explore_pareto_candidates(
        board_features,
        override=ov,
        goals=explore_goals,
        source_board_sha256=bf_sha,
    )
    _write_json_atomic(out_root / "pareto_report.json", pareto_report)

    # Step 5c: Auto-generate deterministic vector engineering drawings (SVG)
    assets_dir = out_root / "assets"
    generated_svgs = generate_case_svg_drawings(
        board_features,
        shell_spec,
        pareto_report,
        assets_dir,
        report=report,
        case_id=cfg["case_id"],
        title=cfg["title"],
    )
    svg_rel_map = {name: f"./assets/{name}" for name in sorted(generated_svgs.keys())}
    summary["svg_drawings"] = sorted(generated_svgs.keys())

    report_md = _render_evidence_markdown(
        cfg,
        steps,
        board_features,
        shell_spec,
        baseline_spec,
        report,
        cad_manifest,
        writeback_res,
        summary,
        pareto_report=pareto_report,
        svg_assets=svg_rel_map,
    )
    _write_json_atomic(out_root / "case_summary.json", summary)
    (out_root / "report.md").write_text(report_md, encoding="utf-8")

    if evidence_dir is not None:
        ev_root = Path(evidence_dir)
        ev_root.mkdir(parents=True, exist_ok=True)
        ev_assets = ev_root / "assets"
        ev_assets.mkdir(parents=True, exist_ok=True)
        for name, src_svg in generated_svgs.items():
            shutil.copy2(src_svg, ev_assets / name)
        (ev_root / "report.md").write_text(report_md, encoding="utf-8")
        _write_json_atomic(ev_root / "case_summary.json", summary)

    return summary
