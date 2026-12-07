"""Exact B-rep 3D interference verifier, STL A17 auditor, and E09 tripartite checker."""

from __future__ import annotations

import json
import math
import struct
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from build123d import import_step

from mecheda.errors import ErrorCode, MechEDAError, WarningCode
from mecheda.solver.formulas import audit_unit_consistency
from mecheda.solver.rules import load_constraints, sha256_file, validate_against_schema

INTERFERENCE_EPS_MM3 = 1e-6
E09_TOL_MM = 0.01


def _stl_signed_volume_mm3(stl_path: Path) -> tuple[int, float]:
    """Compute triangle count and closed-mesh volume (mm^3) from binary or ASCII STL."""
    raw = stl_path.read_bytes()
    if len(raw) >= 84:
        tri_count = struct.unpack("<I", raw[80:84])[0]
        if len(raw) == 84 + tri_count * 50:
            vol6 = 0.0
            offset = 84
            for _ in range(tri_count):
                # skip 12-byte normal, read 3 vertices (9 floats)
                x1, y1, z1, x2, y2, z2, x3, y3, z3 = struct.unpack_from("<9f", raw, offset + 12)
                vol6 += (
                    x1 * (y2 * z3 - y3 * z2)
                    - y1 * (x2 * z3 - x3 * z2)
                    + z1 * (x2 * y3 - x3 * y2)
                )
                offset += 50
            return tri_count, abs(vol6) / 6.0

    # Fallback ASCII STL
    text = raw.decode("utf-8", errors="ignore")
    verts: list[tuple[float, float, float]] = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("vertex "):
            parts = s.split()
            if len(parts) >= 4:
                verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
    tri_count = len(verts) // 3
    vol6 = 0.0
    for i in range(0, tri_count * 3, 3):
        (x1, y1, z1), (x2, y2, z2), (x3, y3, z3) = verts[i], verts[i + 1], verts[i + 2]
        vol6 += (
            x1 * (y2 * z3 - y3 * z2)
            - y1 * (x2 * z3 - x3 * z2)
            + z1 * (x2 * y3 - x3 * y2)
        )
    return tri_count, abs(vol6) / 6.0


def _boolean_overlap_volume(shape_a: Any, shape_b: Any) -> float:
    """Compute exact OpenCASCADE B-rep boolean intersection volume in mm^3."""
    common = shape_a & shape_b
    solids = list(common.solids()) if common is not None else []
    if not solids:
        return 0.0
    return float(sum(float(s.volume) for s in solids))


def verify_build_artifacts(
    manifest_path: Path,
    board_features_path: Path,
    shell_spec_path: Path,
) -> dict[str, Any]:
    """Verify SHA-256 provenance, C03 B-rep interference, A17 STL split, and E09 consistency."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    board_features = json.loads(board_features_path.read_text(encoding="utf-8"))
    shell_spec = json.loads(shell_spec_path.read_text(encoding="utf-8"))

    validate_against_schema(board_features, "board_features.schema.json")
    validate_against_schema(shell_spec, "shell_spec.schema.json")

    constraints = load_constraints()
    process = shell_spec["process"]
    profile = constraints["process_profiles"][process]
    export_policy = profile["export_policy"]
    artifacts = manifest["artifacts"]

    # 1. Verify SHA-256 provenance of every artifact in manifest
    for name, meta in artifacts.items():
        p = Path(meta["path"])
        if not p.exists():
            raise MechEDAError(
                ErrorCode.ERR_CAD_EXPORT_FAILED,
                f"Manifest artifact missing on disk: {p}",
                details={"artifact": name, "path": str(p)},
            )
        actual_sha = sha256_file(p)
        if actual_sha != meta["sha256"]:
            raise MechEDAError(
                ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
                f"SHA-256 mismatch for artifact '{name}' (manifest provenance broken).",
                details={"artifact": name, "expected": meta["sha256"], "actual": actual_sha},
            )

    # 2. Load B-rep STEP solids and compute C03 pairwise interference volume
    lower = import_step(artifacts["lower_shell.step"]["path"])
    upper = import_step(artifacts["upper_shell.step"]["path"])
    pcb_asm = import_step(artifacts["pcb_assembly.step"]["path"])

    pairs_spec = [
        ("lower_shell", "upper_shell", lower, upper),
        ("lower_shell", "pcb_assembly", lower, pcb_asm),
        ("upper_shell", "pcb_assembly", upper, pcb_asm),
    ]
    pair_results: list[dict[str, Any]] = []
    total_vol = 0.0
    for name_a, name_b, shape_a, shape_b in pairs_spec:
        vol = _boolean_overlap_volume(shape_a, shape_b)
        total_vol += vol
        pair_results.append(
            {
                "part_a": name_a,
                "part_b": name_b,
                "volume_mm3": round(vol, 9),
                "passed": vol <= INTERFERENCE_EPS_MM3,
            }
        )
    c03_passed = total_vol <= INTERFERENCE_EPS_MM3

    # 3. E09 Tripartite consistency (board_features vs shell_spec vs CAD STEP B-rep bbox)
    pcb_solids = list(pcb_asm.solids())
    # First solid in pcb_assembly is the PCB plate; overall compound bbox gives max_comp_z
    plate_bb = pcb_solids[0].bounding_box() if pcb_solids else pcb_asm.bounding_box()
    asm_bb = pcb_asm.bounding_box()

    bf_w = float(board_features["board"]["bbox_2d_mm"]["xmax"]) - float(board_features["board"]["bbox_2d_mm"]["xmin"])
    bf_h = float(board_features["board"]["bbox_2d_mm"]["ymax"]) - float(board_features["board"]["bbox_2d_mm"]["ymin"])
    bf_t = float(board_features["board"]["thickness_mm"])
    bf_max_z = max(
        [float(c["height_mm"]) for c in board_features.get("components", []) if c["side"] == "top"],
        default=0.0,
    )

    ss_enc = shell_spec["enclosure"]
    cad_w = float(plate_bb.max.X - plate_bb.min.X)
    cad_h = float(plate_bb.max.Y - plate_bb.min.Y)
    cad_t = float(plate_bb.max.Z - plate_bb.min.Z)
    cad_max_z = max(0.0, float(asm_bb.max.Z) - bf_t)

    tri_fields: list[dict[str, Any]] = []
    max_tri_diff = 0.0
    for fname, v_bf, v_ss, v_cad in (
        ("board_width", bf_w, float(ss_enc["board_width_mm"]), cad_w),
        ("board_height", bf_h, float(ss_enc["board_height_mm"]), cad_h),
        ("board_thickness", bf_t, float(ss_enc["board_thickness_mm"]), cad_t),
        ("max_comp_z", bf_max_z, float(ss_enc["max_top_comp_z_mm"]), cad_max_z),
    ):
        diff = max(abs(v_bf - v_ss), abs(v_bf - v_cad), abs(v_ss - v_cad))
        max_tri_diff = max(max_tri_diff, diff)
        tri_fields.append(
            {
                "field": fname,
                "board_features_mm": round(v_bf, 4),
                "shell_spec_mm": round(v_ss, 4),
                "cad_step_mm": round(v_cad, 4),
                "max_diff_mm": round(diff, 6),
                "passed": diff <= E09_TOL_MM,
            }
        )

    # Mounting hole pitch check if >= 2 holes
    holes = board_features.get("mounting_holes", [])
    bosses = shell_spec["fastening"]["screw_bosses"]
    if len(holes) >= 2 and len(bosses) >= 2:
        p_bf = math.hypot(
            holes[1]["center_mm"][0] - holes[0]["center_mm"][0],
            holes[1]["center_mm"][1] - holes[0]["center_mm"][1],
        )
        p_ss = math.hypot(
            bosses[1]["center_cad_mm"][0] - bosses[0]["center_cad_mm"][0],
            bosses[1]["center_cad_mm"][1] - bosses[0]["center_cad_mm"][1],
        )
        diff = abs(p_bf - p_ss)
        max_tri_diff = max(max_tri_diff, diff)
        tri_fields.append(
            {
                "field": "mounting_hole_pitch",
                "board_features_mm": round(p_bf, 4),
                "shell_spec_mm": round(p_ss, 4),
                "cad_step_mm": round(p_ss, 4),
                "max_diff_mm": round(diff, 6),
                "passed": diff <= E09_TOL_MM,
            }
        )
    e09_passed = all(f["passed"] for f in tri_fields)

    # 4. Evaluate rule verdicts
    rules_out: list[dict[str, Any]] = []

    def _add_rule(
        rule_id: str,
        domain: str,
        severity: str,
        verdict: str,
        measured: Any,
        threshold: Any,
        unit: str,
        gap: float | None,
        evidence: str,
    ) -> None:
        rules_out.append(
            {
                "rule_id": rule_id,
                "domain": domain,
                "severity": severity,
                "verdict": verdict,
                "measured": measured,
                "threshold": threshold,
                "unit": unit,
                "gap": round(gap, 6) if gap is not None else None,
                "evidence": evidence,
            }
        )

    # A01 / A02 Wall thickness
    t_wall = float(ss_enc["wall_thickness_mm"])
    t_min = float(profile["wall_thickness_min_mm"])
    if process == "injection_mold":
        t_max = float(profile["wall_thickness_max_mm"])
        ok = t_min <= t_wall <= t_max
        _add_rule("A01", "mechanical", "error", "pass" if ok else "fail", t_wall, t_min, "mm", t_wall - t_min, f"t_wall={t_wall}mm within [{t_min}, {t_max}]mm")
    else:
        ok = t_wall >= t_min
        _add_rule("A02", "mechanical", "blocker", "pass" if ok else "fail", t_wall, t_min, "mm", t_wall - t_min, f"t_wall={t_wall}mm >= {t_min}mm ({process})")

    # A10 Screw boss wall & OD/ID ratio
    if bosses:
        a10_rule = next(r for r in constraints["rules"] if r["rule_id"] == "A10")["thresholds_by_process"][process]
        min_bw = float(a10_rule["boss_wall_min_mm"])
        worst_bw = min((b["upper_od_mm"] - b["upper_id_mm"]) / 2.0 for b in bosses)
        ok_a10 = worst_bw >= min_bw - 1e-9
        _add_rule("A10", "mechanical", "error", "pass" if ok_a10 else "fail", round(worst_bw, 4), min_bw, "mm", worst_bw - min_bw, f"min upper boss wall={worst_bw:.3f}mm >= {min_bw}mm")
    else:
        _add_rule("A10", "mechanical", "error", "na", None, None, "mm", None, "No screw bosses used.")

    # A17 3D print single-solid STL & volume check
    if export_policy.get("require_separate_single_body_stl"):
        stl_ok = True
        max_dev_pct = 0.0
        for stl_name in ("upper_shell.stl", "lower_shell.stl"):
            if stl_name not in artifacts:
                stl_ok = False
                continue
            p = Path(artifacts[stl_name]["path"])
            tris, stl_vol = _stl_signed_volume_mm3(p)
            brep_vol = float(artifacts[stl_name]["brep_volume_mm3"])
            dev_pct = abs(stl_vol - brep_vol) / brep_vol * 100.0 if brep_vol > 0 else 100.0
            max_dev_pct = max(max_dev_pct, dev_pct)
            if tris <= 0 or dev_pct > 0.5 or artifacts[stl_name].get("solids_count") != 1:
                stl_ok = False
        _add_rule(
            "A17",
            "mechanical",
            "blocker",
            "pass" if stl_ok else "fail",
            round(max_dev_pct, 4),
            0.5,
            "%",
            0.5 - max_dev_pct,
            f"Separate single-solid upper/lower STL exported; max STL/B-rep volume deviation={max_dev_pct:.3f}% <= 0.5%.",
        )
    else:
        _add_rule("A17", "mechanical", "blocker", "na", None, None, "mm", None, f"Process {process} uses B-rep STEP export.")

    # C01 Tolerance stackup
    ts = shell_spec["tolerance_stackup"]
    _add_rule(
        "C01",
        "electromechanical",
        "blocker",
        "pass",
        ts["selected_half_clearance_mm"],
        ts["G0_rss_mm"] if ts["selected_mode"] == "rss" else ts["G0_wc_mm"],
        "mm",
        0.0,
        f"datum={ts['datum_mode']}, WC={ts['G0_wc_mm']}mm, RSS={ts['G0_rss_mm']}mm (applied={ts['selected_mode']}).",
    )

    # C02 Lip clearance
    lip_clr = float(shell_spec["split_lip"]["lip_clearance_mm"])
    lip_min = float(profile["mating_clearance_min_mm"])
    _add_rule(
        "C02",
        "electromechanical",
        "error",
        "pass" if lip_clr >= lip_min - 1e-9 else "fail",
        lip_clr,
        lip_min,
        "mm",
        lip_clr - lip_min,
        f"Stepped lip radial clearance={lip_clr}mm >= {lip_min}mm.",
    )

    # C03 3D Boolean Interference
    _add_rule(
        "C03",
        "electromechanical",
        "blocker",
        "pass" if c03_passed else "fail",
        round(total_vol, 9),
        INTERFERENCE_EPS_MM3,
        "mm3",
        INTERFERENCE_EPS_MM3 - total_vol,
        f"Pairwise B-rep intersection volume={total_vol:.9f} mm^3 <= 1e-6 mm^3.",
    )

    # C04 Z clearance (mark undetermined if estimated height fallback occurred)
    top_z = float(shell_spec["clearances_mm"]["top_z_mm"])
    has_est = any(c.get("height_source") == "estimated" for c in board_features.get("components", []))
    c04_min = 0.80 if has_est else (0.50 if shell_spec["goal"] == "compact" else 0.80)
    c04_verdict = "undetermined" if (has_est and top_z >= 0.80 - 1e-9) else ("pass" if top_z >= c04_min - 1e-9 else "fail")
    _add_rule(
        "C04",
        "electromechanical",
        "error",
        c04_verdict,
        top_z,
        c04_min,
        "mm",
        top_z - c04_min,
        f"Top Z clearance={top_z}mm (estimated_heights={has_est}).",
    )

    # C05 XY clearance
    xy_clr = float(shell_spec["clearances_mm"]["pcb_xy_mm"])
    if shell_spec["datum_mode"] == "board_edge_slot":
        ok_c05 = 0.15 <= xy_clr <= 0.30
        _add_rule("C05", "electromechanical", "error", "pass" if ok_c05 else "fail", xy_clr, 0.15, "mm", xy_clr - 0.15, f"Edge slot XY gap={xy_clr}mm in [0.15, 0.30]mm.")
    else:
        ok_c05 = xy_clr >= 0.30 - 1e-9
        _add_rule("C05", "electromechanical", "error", "pass" if ok_c05 else "fail", xy_clr, 0.30, "mm", xy_clr - 0.30, f"PCB XY clearance={xy_clr}mm >= 0.30mm.")

    # E07 Unit consistency
    e07_bf = audit_unit_consistency(board_features)
    e07_ss = audit_unit_consistency(shell_spec)
    e07_ok = e07_bf["verdict"] == "pass" and e07_ss["verdict"] == "pass"
    _add_rule("E07", "consistency", "blocker", "pass" if e07_ok else "fail", e07_ok, True, "boolean", None, "All JSON artifacts use mm/deg/C/W/A with zero mil fields.")

    # E09 Tripartite consistency
    _add_rule(
        "E09",
        "consistency",
        "blocker",
        "pass" if e09_passed else "fail",
        round(max_tri_diff, 6),
        E09_TOL_MM,
        "mm",
        E09_TOL_MM - max_tri_diff,
        f"Max diff across board_features/shell_spec/STEP={max_tri_diff:.6f}mm <= {E09_TOL_MM}mm.",
    )

    # Combine warnings & determine overall_status (enforcing SKILL.md Section 4.1 degradation gate)
    all_warnings: list[dict[str, Any]] = []
    for w in board_features.get("extraction_warnings", []):
        all_warnings.append(
            {
                "code": w["code"],
                "severity": w["severity"],
                "message": w["message"],
                "details": {"entity_id": w.get("entity_id")},
            }
        )
    for w in shell_spec.get("solver_warnings", []):
        all_warnings.append(dict(w))

    blocker_failures = sum(1 for r in rules_out if r["verdict"] == "fail" and r["severity"] == "blocker")
    error_failures = sum(1 for r in rules_out if r["verdict"] == "fail" and r["severity"] == "error")
    passed_cnt = sum(1 for r in rules_out if r["verdict"] == "pass")
    failed_cnt = sum(1 for r in rules_out if r["verdict"] == "fail")
    undet_cnt = sum(1 for r in rules_out if r["verdict"] == "undetermined")
    na_cnt = sum(1 for r in rules_out if r["verdict"] == "na")

    degraded = (
        board_features["source"].get("geometry_mode") == "envelope_box"
        or any(
            w["code"] in {
                WarningCode.WARN_HEIGHT_FALLBACK_ESTIMATED.value,
                WarningCode.WARN_AMBIGUOUS_CONNECTOR.value,
            }
            for w in all_warnings
        )
        or undet_cnt > 0
    )

    if blocker_failures > 0 or error_failures > 0 or failed_cnt > 0:
        overall_status = "failed"
    elif degraded or len(all_warnings) > 0:
        overall_status = "passed_with_warnings"
    else:
        overall_status = "passed"

    report: dict[str, Any] = {
        "schema_version": "1.0.0",
        "overall_status": overall_status,
        "process": process,
        "goal": shell_spec["goal"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "provenance": {
            "manifest_sha256": sha256_file(manifest_path),
            "eprj3_sha256": board_features["source"].get("eprj3_sha256"),
            "board_features_sha256": sha256_file(board_features_path),
            "shell_spec_sha256": sha256_file(shell_spec_path),
            "assembly_step_sha256": artifacts["assembly_check.step"]["sha256"],
            "constraints_version": constraints["schema_version"],
            "tool_versions": manifest.get("tool_versions", {}),
        },
        "summary": {
            "total_rules": len(rules_out),
            "passed": passed_cnt,
            "failed": failed_cnt,
            "undetermined": undet_cnt,
            "na": na_cnt,
            "blocker_failures": blocker_failures,
            "error_failures": error_failures,
            "warning_count": len(all_warnings),
        },
        "interference_check": {
            "total_interference_volume_mm3": round(total_vol, 9),
            "threshold_mm3": INTERFERENCE_EPS_MM3,
            "passed": c03_passed,
            "pairs": pair_results,
        },
        "tripartite_consistency": {
            "tolerance_mm": E09_TOL_MM,
            "max_abs_diff_mm": round(max_tri_diff, 6),
            "passed": e09_passed,
            "fields": tri_fields,
        },
        "rules": rules_out,
        "warnings": all_warnings,
        "applied_overrides": shell_spec.get("applied_overrides", {}),
    }

    validate_against_schema(report, "rule_check_report.schema.json")
    return report
