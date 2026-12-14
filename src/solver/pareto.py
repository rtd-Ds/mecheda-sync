"""Multi-process Pareto frontier explorer and deterministic AI veto/remediation log."""

from __future__ import annotations

import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from mecheda import __version__
from mecheda.errors import ErrorCode, MechEDAError
from mecheda.solver.engine import solve_enclosure
from mecheda.solver.rules import load_constraints, sha256_json, validate_against_schema, validate_case_override_dict

DEFAULT_PROCESSES: tuple[str, ...] = (
    "3d_print_resin",
    "3d_print_nylon",
    "cnc_alu",
    "injection_mold",
)


def _dominates(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    """Return True if objective vector a Pareto-dominates b (all <=, at least one <)."""
    eps = 1e-9
    le_all = all(x <= y + eps for x, y in zip(a, b))
    lt_any = any(x < y - eps for x, y in zip(a, b))
    return le_all and lt_any


def _build_remediation(process: str, goal: str, rule_ids: list[str]) -> str:
    rset = set(rule_ids)
    if "D01" in rset or "D02" in rset or "E02" in rset:
        if process != "cnc_alu":
            return (
                "Switch to 'cnc_alu' with goal='thermal_coupled' (conduction_pedestal + TIM pad + blind fin grooves) "
                "to eliminate plastic HDT softening and reduce junction temperature."
            )
        return "Increase enclosure surface area / fin grooves, improve TIM conductivity, or reduce power dissipation."
    if "A04" in rset or "A05" in rset:
        return (
            "Prismatic CAD walls have 0 deg draft; either switch to 3D printing / CNC for prototype/low-volume "
            "or add >= 1.0 deg outer / >= 0.5 deg inner draft before injection-mold tooling."
        )
    if "ERR_NO_FEASIBLE_SOLUTION" in rset or ("C04" in rset and goal == "compact"):
        return (
            "Compact -20% volume target violates minimum wall/clearance rules; use goal='standard' "
            "or reduce tallest component height / PCB footprint."
        )
    return "Adjust process profile, goal preset, or case_override parameters to satisfy violated constraints."


def explore_pareto_candidates(
    board_features: dict[str, Any],
    *,
    override: dict[str, Any] | None = None,
    processes: Sequence[str] | None = None,
    goals: Sequence[str] | None = None,
    datum_modes: Sequence[str | None] | None = None,
    source_board_sha256: str | None = None,
    verify_cad: bool = False,
) -> dict[str, Any]:
    """Evaluate process x goal x datum candidates, emit veto_log and 4D Pareto non-dominated front.

    When verify_cad=False (default fast analytical screening), evaluates solver constraints and
    known prismatic draft specification. When verify_cad=True, builds B-rep CAD and runs all 29
    rules (C03 boolean overlap, A17 STL 2-manifold, A04/A05 measured B-rep draft, E09) per candidate.
    """
    validate_against_schema(board_features, "board_features.schema.json")
    constraints = load_constraints()
    applied_ov = validate_case_override_dict(override) if override else {}

    has_heat_sources = bool((applied_ov.get("thermal") or {}).get("power_sources")) or any(
        bool(c.get("is_heat_source") and c.get("thermal")) for c in board_features.get("components", [])
    )

    proc_list = list(processes) if processes else list(DEFAULT_PROCESSES)
    if goals:
        goal_list = list(goals)
    else:
        goal_list = ["standard", "compact", "thermal_coupled"] if has_heat_sources else ["standard", "compact"]

    datum_list: list[str | None] = list(datum_modes) if datum_modes else [None]
    multi_datum = len(datum_list) > 1
    bf_sha = source_board_sha256 or sha256_json(board_features)

    candidates: list[dict[str, Any]] = []
    veto_log: list[dict[str, Any]] = []

    cad_work_dir: Path | None = None
    bf_tmp_path: Path | None = None
    if verify_cad:
        from mecheda.cad.enclosure_builder import build_enclosure_cad
        from mecheda.cad.verifier import verify_build_artifacts
        from mecheda.solver.rules import sha256_file

        cad_work_dir = Path(tempfile.mkdtemp(prefix="mecheda_pareto_cad_"))
        bf_tmp_path = cad_work_dir / "board_features.json"
        bf_tmp_path.write_text(json.dumps(board_features, indent=2, ensure_ascii=False), encoding="utf-8")
        bf_sha = sha256_file(bf_tmp_path)

    try:
        for proc in proc_list:
            profile = constraints["process_profiles"].get(proc)
            if not profile:
                raise MechEDAError(
                    ErrorCode.ERR_PROCESS_CONSTRAINT_BLOCKER,
                    f"Unsupported process in explore: {proc!r}",
                )
            cost_idx = float(profile.get("relative_cost_index", 1.0))
            hdt_c = profile.get("hdt_temp_c")
            touch_c = float(profile["max_touch_surface_temp_c"])

            for goal in goal_list:
                for dmode in datum_list:
                    cand_id = f"{proc}__{goal}" + (f"__{dmode}" if (multi_datum and dmode) else "")
                    cand_ov = dict(applied_ov) if applied_ov else {}
                    if dmode is not None:
                        cand_ov["datum_mode"] = dmode
                    eff_ov = cand_ov if cand_ov else None

                    try:
                        spec = solve_enclosure(
                            board_features,
                            process=proc,
                            goal=goal,
                            override=eff_ov,
                            source_board_sha256=bf_sha,
                        )
                    except MechEDAError as exc:
                        rule_ids: list[str] = []
                        if isinstance(exc.details, dict):
                            if isinstance(exc.details.get("conflicting_rule_ids"), list):
                                rule_ids = [str(r) for r in exc.details["conflicting_rule_ids"]]
                            elif exc.details.get("rule_id"):
                                rule_ids = [str(exc.details["rule_id"])]
                        if not rule_ids:
                            rule_ids = [exc.code.value]
                        fix = _build_remediation(proc, goal, rule_ids)
                        veto_log.append(
                            {
                                "candidate_id": cand_id,
                                "process": proc,
                                "goal": goal,
                                "datum_mode": dmode or applied_ov.get("datum_mode") or "auto",
                                "veto_rule_ids": rule_ids,
                                "reason": exc.message,
                                "recommended_fix": fix,
                            }
                        )
                        candidates.append(
                            {
                                "candidate_id": cand_id,
                                "process": proc,
                                "goal": goal,
                                "datum_mode": dmode or applied_ov.get("datum_mode") or "auto",
                                "feasible": False,
                                "cad_verified": False,
                                "on_pareto_front": False,
                                "veto_rule_ids": rule_ids,
                                "reason": exc.message,
                                "objectives": None,
                            }
                        )
                        continue

                    enc = spec["enclosure"]
                    ts = spec["tolerance_stackup"]
                    th = spec.get("thermal_solution") or {}
                    srcs = th.get("sources") or []

                    outer_vol = float(enc["outer_volume_mm3"])
                    g0_sel = float(ts["selected_half_clearance_mm"])
                    ambient_c = float(th.get("ambient_temp_c", 25.0))
                    t_shell = (
                        float(th["max_shell_surface_temp_c"])
                        if th.get("enabled") and th.get("max_shell_surface_temp_c") is not None
                        else ambient_c
                    )
                    max_tj = (
                        max(float(s["t_junction_est_c"]) for s in srcs)
                        if srcs
                        else ambient_c
                    )

                    veto_rules: list[str] = []
                    reasons: list[str] = []
                    cad_verified = False

                    if verify_cad and cad_work_dir is not None and bf_tmp_path is not None:
                        cand_dir = cad_work_dir / cand_id
                        cand_dir.mkdir(parents=True, exist_ok=True)
                        ss_tmp = cand_dir / "shell_spec.json"
                        ss_tmp.write_text(json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8")
                        try:
                            build_enclosure_cad(
                                board_features,
                                spec,
                                cand_dir / "cad",
                                board_features_path=bf_tmp_path,
                                shell_spec_path=ss_tmp,
                            )
                            rep = verify_build_artifacts(
                                cand_dir / "cad" / "run_manifest.json",
                                bf_tmp_path,
                                ss_tmp,
                            )
                            cad_verified = True
                            for r in rep.get("rules", []):
                                if r.get("verdict") == "fail":
                                    veto_rules.append(str(r["rule_id"]))
                                    reasons.append(f"{r['rule_id']}: {r['evidence']}")
                        except MechEDAError as exc:
                            veto_rules.append(exc.code.value)
                            reasons.append(exc.message)
                    else:
                        if th.get("enabled") and srcs:
                            if th.get("d01_verdict") == "fail":
                                veto_rules.append("D01")
                                reasons.append(f"Junction/case temperature limit exceeded (max T_j={max_tj:.2f}C).")
                            if th.get("d02_verdict") == "fail":
                                veto_rules.append("D02")
                                lim = min(touch_c, float(hdt_c)) if hdt_c is not None else touch_c
                                if hdt_c is not None and t_shell > float(hdt_c):
                                    reasons.append(
                                        f"Outer shell temp {t_shell:.2f}C exceeds material HDT {float(hdt_c):.1f}C (limit {lim:.1f}C)."
                                    )
                                else:
                                    reasons.append(f"Outer shell temp {t_shell:.2f}C exceeds touch limit {lim:.1f}C.")
                            for s in srcs:
                                if (float(s["t_j_max_c"]) - float(s["t_junction_est_c"])) < 15.0 - 1e-9:
                                    if "E02" not in veto_rules:
                                        veto_rules.append("E02")
                                        reasons.append("Thermal derating margin < 15.0C.")
                                if s.get("power_rated_w") is not None:
                                    if (float(s["power_w"]) / float(s["power_rated_w"])) * 100.0 > 80.0 + 1e-9:
                                        if "E02" not in veto_rules:
                                            veto_rules.append("E02")
                                            reasons.append("Component power derating > 80%.")

                        if proc == "injection_mold":
                            veto_rules.extend(["A04", "A05"])
                            reasons.append(
                                "Analytical pre-check: parametric generator builds 0.0 deg vertical sidewalls "
                                "(injection_mold requires >= 1.0 deg outer / >= 0.5 deg inner draft)."
                            )

                    feasible = len(veto_rules) == 0
                    objectives = {
                        "outer_volume_mm3": round(outer_vol, 2),
                        "max_t_junction_c": round(max_tj, 2),
                        "G0_selected_mm": round(g0_sel, 4),
                        "relative_cost_index": round(cost_idx, 2),
                    }

                    if not feasible:
                        reason_str = " ".join(reasons)
                        veto_log.append(
                            {
                                "candidate_id": cand_id,
                                "process": proc,
                                "goal": goal,
                                "datum_mode": spec["datum_mode"],
                                "veto_rule_ids": veto_rules,
                                "reason": reason_str,
                                "recommended_fix": _build_remediation(proc, goal, veto_rules),
                            }
                        )

                    candidates.append(
                        {
                            "candidate_id": cand_id,
                            "process": proc,
                            "goal": goal,
                            "datum_mode": spec["datum_mode"],
                            "cooling_mode": th.get("cooling_mode") if th else "passive",
                            "feasible": feasible,
                            "cad_verified": cad_verified,
                            "on_pareto_front": False,
                            "veto_rule_ids": veto_rules,
                            "reason": (
                                " ".join(reasons)
                                if reasons
                                else (
                                    "All 29 B-rep CAD & solver constraints passed."
                                    if cad_verified
                                    else "Analytical solver screening passed (run with --verify-cad for B-rep proof)."
                                )
                            ),
                            "t_shell_outer_c": round(t_shell, 2),
                            "objectives": objectives,
                        }
                    )
    finally:
        if cad_work_dir is not None and cad_work_dir.exists():
            shutil.rmtree(cad_work_dir, ignore_errors=True)

    # Compute 4D non-dominated Pareto front among feasible candidates
    feasible_cands = [c for c in candidates if c["feasible"] and c["objectives"] is not None]
    vecs = {
        c["candidate_id"]: (
            float(c["objectives"]["outer_volume_mm3"]),
            float(c["objectives"]["max_t_junction_c"]),
            float(c["objectives"]["G0_selected_mm"]),
            float(c["objectives"]["relative_cost_index"]),
        )
        for c in feasible_cands
    }

    pareto_front_ids: list[str] = []
    for c in feasible_cands:
        cid = c["candidate_id"]
        v = vecs[cid]
        dominated = any(
            _dominates(vecs[other["candidate_id"]], v)
            for other in feasible_cands
            if other["candidate_id"] != cid
        )
        if not dominated:
            c["on_pareto_front"] = True
            pareto_front_ids.append(cid)

    recommended_id: str | None = None
    if pareto_front_ids:
        front_cands = [c for c in feasible_cands if c["candidate_id"] in pareto_front_ids]
        mins = [min(vecs[c["candidate_id"]][i] for c in front_cands) for i in range(4)]
        maxs = [max(vecs[c["candidate_id"]][i] for c in front_cands) for i in range(4)]

        def _norm_score(cid: str) -> float:
            v = vecs[cid]
            return sum(
                ((v[i] - mins[i]) / (maxs[i] - mins[i])) if (maxs[i] - mins[i]) > 1e-9 else 0.0
                for i in range(4)
            )

        def _rec_key(cid: str) -> tuple[float, int, int]:
            c_obj = next(c for c in front_cands if c["candidate_id"] == cid)
            goal_prio = (
                0 if (has_heat_sources and c_obj["goal"] == "thermal_coupled")
                else (1 if c_obj["goal"] == "standard" else 2)
            )
            return (round(_norm_score(cid), 9), goal_prio, pareto_front_ids.index(cid))

        recommended_id = min(pareto_front_ids, key=_rec_key)

    return {
        "schema_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "solver_version": __version__,
        "source_board_sha256": bf_sha,
        "evaluation_stage": "cad_brep_verified" if verify_cad else "analytical_solver_screening",
        "objectives_schema": [
            "outer_volume_mm3",
            "max_t_junction_c",
            "G0_selected_mm",
            "relative_cost_index",
        ],
        "summary": {
            "total_candidates": len(candidates),
            "feasible_count": len(feasible_cands),
            "vetoed_count": len(veto_log),
            "pareto_front_count": len(pareto_front_ids),
        },
        "recommended_candidate_id": recommended_id,
        "pareto_front_ids": pareto_front_ids,
        "candidates": candidates,
        "veto_log": veto_log,
    }


def render_pareto_markdown(pareto_report: dict[str, Any]) -> str:
    """Render deterministic Pareto frontier & AI veto/remediation log as Markdown."""
    s = pareto_report["summary"]
    stage = pareto_report.get("evaluation_stage", "analytical_solver_screening")
    lines: list[str] = [
        "### 多工艺候选横评与 AI 否决修正台账",
        "",
        f"- 评估深度：`{stage}` | 候选总数：`{s['total_candidates']}` | 可行解：`{s['feasible_count']}` | 确定性否决：`{s['vetoed_count']}` | 4 维 Pareto 前沿：`{s['pareto_front_count']}`",
        f"- 推荐均衡前沿解（4 维等权 Min-Max 归一化）：`{pareto_report.get('recommended_candidate_id') or '无可行解'}`",
        "",
        "| 候选方案 | 工艺 | 目标 | 体积 (mm³) | 壳温 / 最高结温 (°C) | 公差 G0 (mm) | 成本指数 | 状态 |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for c in pareto_report.get("candidates", []):
        obj = c.get("objectives")
        if obj:
            vol_s = f"{obj['outer_volume_mm3']:.1f}"
            temp_s = f"{c.get('t_shell_outer_c', 25.0):.1f} / {obj['max_t_junction_c']:.1f}"
            g0_s = f"{obj['G0_selected_mm']:.3f}"
            cost_s = f"{obj['relative_cost_index']:.1f}"
        else:
            vol_s = temp_s = g0_s = cost_s = "—"
        if c.get("on_pareto_front"):
            st = "**PARETO**"
        elif c.get("feasible"):
            st = "FEASIBLE"
        else:
            st = f"VETO (`{','.join(c.get('veto_rule_ids', []))}`)"
        lines.append(
            f"| `{c['candidate_id']}` | `{c['process']}` | `{c['goal']}` | `{vol_s}` | `{temp_s}` | `{g0_s}` | `{cost_s}` | {st} |"
        )

    veto_log = pareto_report.get("veto_log", [])
    if veto_log:
        lines.extend(
            [
                "",
                "#### 确定性否决修正台账（Veto Log）",
                "",
                "| 被否决方案 | 触发规则 | 否决原因 | 推荐修正路径 |",
                "| :--- | :---: | :--- | :--- |",
            ]
        )
        for v in veto_log:
            rids = ", ".join(v.get("veto_rule_ids", []))
            lines.append(
                f"| `{v['candidate_id']}` | `{rids}` | {v['reason']} | {v['recommended_fix']} |"
            )
    lines.append("")
    return "\n".join(lines)
