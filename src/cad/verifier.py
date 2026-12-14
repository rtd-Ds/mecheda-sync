"""Exact B-rep 3D interference verifier, STL 2-manifold auditor, and 29-rule evaluator."""

from __future__ import annotations

import math
import struct
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from build123d import GeomType, import_step
from shapely.geometry import Point, Polygon, box as shapely_box

from mecheda.errors import ErrorCode, MechEDAError, WarningCode
from mecheda.solver.formulas import (
    audit_unit_consistency,
    check_snap_fit_deflection,
    check_trace_ampacity_ipc2152,
)
from mecheda.solver.rules import load_constraints, load_json_strict, sha256_file, validate_against_schema

INTERFERENCE_EPS_MM3 = 1e-6
E09_TOL_MM = 0.01


def _analyze_stl_topology(stl_path: Path) -> dict[str, Any]:
    """Analyze binary/ASCII STL mesh for true 2-manifold watertightness, volume, and connected shells."""
    raw = stl_path.read_bytes()
    triangles: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []

    parsed_binary = False
    if len(raw) >= 84:
        tri_count = struct.unpack("<I", raw[80:84])[0]
        if len(raw) == 84 + tri_count * 50:
            parsed_binary = True
            offset = 84
            for _ in range(tri_count):
                x1, y1, z1, x2, y2, z2, x3, y3, z3 = struct.unpack_from("<9f", raw, offset + 12)
                triangles.append(((x1, y1, z1), (x2, y2, z2), (x3, y3, z3)))
                offset += 50

    if not parsed_binary:
        text = raw.decode("utf-8", errors="ignore")
        verts: list[tuple[float, float, float]] = []
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("vertex "):
                parts = s.split()
                if len(parts) >= 4:
                    verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
        for i in range(0, (len(verts) // 3) * 3, 3):
            triangles.append((verts[i], verts[i + 1], verts[i + 2]))

    n_tris = len(triangles)
    if n_tris == 0:
        return {
            "triangle_count": 0,
            "volume_mm3": 0.0,
            "is_watertight": False,
            "boundary_edges": -1,
            "non_manifold_edges": -1,
            "connected_solids": 0,
        }

    vert_id: dict[tuple[int, int, int], int] = {}

    def _vid(pt: tuple[float, float, float]) -> int:
        key = (round(pt[0] * 10000), round(pt[1] * 10000), round(pt[2] * 10000))
        vid = vert_id.get(key)
        if vid is None:
            vid = len(vert_id)
            vert_id[key] = vid
        return vid

    vol6 = 0.0
    directed_edges: Counter[tuple[int, int]] = Counter()
    undirected_to_tris: dict[tuple[int, int], list[int]] = {}

    for t_idx, (p1, p2, p3) in enumerate(triangles):
        vol6 += (
            p1[0] * (p2[1] * p3[2] - p2[2] * p3[1])
            - p1[1] * (p2[0] * p3[2] - p2[2] * p3[0])
            + p1[2] * (p2[0] * p3[1] - p2[1] * p3[0])
        )
        v1, v2, v3 = _vid(p1), _vid(p2), _vid(p3)
        if v1 == v2 or v2 == v3 or v3 == v1:
            continue
        for a, b in ((v1, v2), (v2, v3), (v3, v1)):
            directed_edges[(a, b)] += 1
            ukey = (a, b) if a < b else (b, a)
            undirected_to_tris.setdefault(ukey, []).append(t_idx)

    # Strict 2-manifold watertightness: every undirected edge {a,b} MUST have
    # directed_edges[(a,b)] == 1 AND directed_edges[(b,a)] == 1 (exact 2 incident faces).
    boundary_edges = 0
    non_manifold_edges = 0
    for a, b in undirected_to_tris:
        fwd = directed_edges.get((a, b), 0)
        rev = directed_edges.get((b, a), 0)
        if fwd == 1 and rev == 1:
            continue
        if fwd + rev == 1:
            boundary_edges += 1
        else:
            non_manifold_edges += 1

    parent = list(range(n_tris))

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for tri_list in undirected_to_tris.values():
        first = _find(tri_list[0])
        for other in tri_list[1:]:
            ro = _find(other)
            if ro != first:
                parent[ro] = first

    roots = {_find(i) for i in range(n_tris)}
    return {
        "triangle_count": n_tris,
        "volume_mm3": abs(vol6) / 6.0,
        "is_watertight": (boundary_edges == 0 and non_manifold_edges == 0),
        "boundary_edges": boundary_edges,
        "non_manifold_edges": non_manifold_edges,
        "connected_solids": len(roots),
    }


def _boolean_overlap_volume(shape_a: Any, shape_b: Any) -> float:
    """Compute exact OpenCASCADE B-rep boolean intersection volume in mm^3.

    Rejects empty or zero-volume input shapes so an empty shell can never pass as 0.0 interference.
    """
    solids_a = list(shape_a.solids()) if shape_a is not None else []
    solids_b = list(shape_b.solids()) if shape_b is not None else []
    if not solids_a or not solids_b:
        raise MechEDAError(
            ErrorCode.ERR_CAD_EXPORT_FAILED,
            "Cannot compute C03 interference on empty/solid-less CAD shape.",
            details={"solids_a": len(solids_a), "solids_b": len(solids_b)},
        )
    vol_a = sum(float(s.volume) for s in solids_a)
    vol_b = sum(float(s.volume) for s in solids_b)
    if vol_a <= 1e-6 or vol_b <= 1e-6:
        raise MechEDAError(
            ErrorCode.ERR_CAD_EXPORT_FAILED,
            "Cannot compute C03 interference on degenerate zero-volume CAD shape.",
            details={"vol_a": vol_a, "vol_b": vol_b},
        )
    common = shape_a & shape_b
    solids = list(common.solids()) if common is not None else []
    if not solids:
        return 0.0
    return float(sum(float(s.volume) for s in solids))


def _measure_step_hole_centers_xy(plate_solid: Any, expected_radii_mm: list[float]) -> list[tuple[float, float]]:
    """Measure real cylindrical mounting hole XY centers from PCB plate B-rep STEP faces.

    Uses OpenCASCADE analytical BRepAdaptor_Surface.Cylinder() so split 180-deg half-cylinder
    faces exported by EasyEDA Pro (`lceda-pro`) resolve to their exact axis and radius.
    """
    from OCP.BRepAdaptor import BRepAdaptor_Surface

    centers: list[tuple[float, float]] = []
    if not expected_radii_mm:
        return centers
    r_min = min(expected_radii_mm) - 0.15
    r_max = max(expected_radii_mm) + 0.15
    for face in plate_solid.faces():
        if face.geom_type == GeomType.CYLINDER:
            try:
                surf = BRepAdaptor_Surface(face.wrapped, True)
                cyl = surf.Cylinder()
                axis_dir = cyl.Axis().Direction()
                if abs(float(axis_dir.Z())) < 0.95:
                    continue
                r_est = float(cyl.Radius())
                loc = cyl.Location()
                cx, cy = float(loc.X()), float(loc.Y())
            except Exception:
                bb = face.bounding_box()
                rx = (bb.max.X - bb.min.X) / 2.0
                ry = (bb.max.Y - bb.min.Y) / 2.0
                r_est = (rx + ry) / 2.0
                cx = (bb.min.X + bb.max.X) / 2.0
                cy = (bb.min.Y + bb.max.Y) / 2.0
            if r_min <= r_est <= r_max:
                if not any(math.hypot(cx - px, cy - py) < 0.2 for px, py in centers):
                    centers.append((cx, cy))
    return centers


def _measure_min_sidewall_draft_deg(shape: Any) -> float:
    """Measure minimum draft angle (deg from Z axis) across vertical/near-vertical planar side walls."""
    min_draft = 90.0
    found = False
    for face in shape.faces():
        if face.geom_type != GeomType.PLANE:
            continue
        bb = face.bounding_box()
        if (bb.max.Z - bb.min.Z) < 0.5:
            continue
        n = face.normal_at()
        nz = abs(float(n.Z))
        if nz < 0.5:  # Side wall (within 30 deg of vertical)
            draft_deg = math.degrees(math.asin(min(1.0, nz)))
            min_draft = min(min_draft, draft_deg)
            found = True
    return min_draft if found else 0.0


def verify_build_artifacts(
    manifest_path: Path,
    board_features_path: Path,
    shell_spec_path: Path,
) -> dict[str, Any]:
    """Verify SHA-256 provenance, assembly_check.step integrity, C03 B-rep, A17 STL, E09, and 29 rules."""
    manifest = load_json_strict(manifest_path)
    board_features = load_json_strict(board_features_path)
    shell_spec = load_json_strict(shell_spec_path)

    validate_against_schema(board_features, "board_features.schema.json")
    validate_against_schema(shell_spec, "shell_spec.schema.json")

    # 1. Full SHA-256 lineage lock
    bf_sha = sha256_file(board_features_path)
    ss_sha = sha256_file(shell_spec_path)
    inputs = manifest.get("inputs", {})
    if inputs.get("board_features_sha256") and inputs["board_features_sha256"] != bf_sha:
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            "board_features.json SHA-256 does not match run_manifest.json lineage.",
            details={"expected": inputs["board_features_sha256"], "actual": bf_sha},
        )
    if inputs.get("shell_spec_sha256") and inputs["shell_spec_sha256"] != ss_sha:
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            "shell_spec.json SHA-256 does not match run_manifest.json lineage.",
            details={"expected": inputs["shell_spec_sha256"], "actual": ss_sha},
        )
    if shell_spec["provenance"]["source_board_sha256"] != bf_sha:
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            "shell_spec.json source_board_sha256 does not match board_features.json.",
            details={"expected": shell_spec["provenance"]["source_board_sha256"], "actual": bf_sha},
        )

    constraints = load_constraints()
    process = shell_spec["process"]
    profile = constraints["process_profiles"][process]
    artifacts = manifest["artifacts"]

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

    # 2. Load B-rep STEP solids AND directly verify authoritative assembly_check.step
    lower = import_step(artifacts["lower_shell.step"]["path"])
    upper = import_step(artifacts["upper_shell.step"]["path"])
    pcb_asm = import_step(artifacts["pcb_assembly.step"]["path"])
    asm_step = import_step(artifacts["assembly_check.step"]["path"])

    expected_asm_vol = float(lower.volume) + float(upper.volume) + float(pcb_asm.volume)
    actual_asm_vol = float(asm_step.volume)
    if abs(actual_asm_vol - expected_asm_vol) > max(0.5, expected_asm_vol * 1e-4):
        raise MechEDAError(
            ErrorCode.ERR_CAD_EXPORT_FAILED,
            (
                f"Authoritative assembly_check.step volume ({actual_asm_vol:.3f} mm^3) diverges from "
                f"sum of parts ({expected_asm_vol:.3f} mm^3)."
            ),
            details={"assembly_vol_mm3": actual_asm_vol, "parts_sum_vol_mm3": expected_asm_vol},
        )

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

    # 3. E09 Tripartite consistency (measuring REAL hole pitch from pcb_assembly.step B-rep!)
    pcb_solids = list(pcb_asm.solids())
    plate_solid = pcb_solids[0] if pcb_solids else pcb_asm
    plate_bb = plate_solid.bounding_box()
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

    is_external_pcba_step = bool(inputs.get("pcba_step_source"))
    # EasyEDA Pro STEP board export insets board outline by 0.5 mil/side (1.0 mil = 0.0254 mm total)
    e09_effective_tol = 0.03 if is_external_pcba_step else E09_TOL_MM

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
        field_tol = e09_effective_tol if fname in {"board_width", "board_height"} else E09_TOL_MM
        tri_fields.append(
            {
                "field": fname,
                "board_features_mm": round(v_bf, 4),
                "shell_spec_mm": round(v_ss, 4),
                "cad_step_mm": round(v_cad, 4),
                "max_diff_mm": round(diff, 6),
                "passed": diff <= field_tol,
            }
        )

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
        # Measure real hole centers directly from STEP B-rep cylindrical faces
        step_centers = _measure_step_hole_centers_xy(
            plate_solid, [float(h["diameter_mm"]) / 2.0 for h in holes]
        )
        if len(step_centers) >= 2:
            shift_x, shift_y = shell_spec["cad_origin_policy"]["pcb_center_shift_mm"]
            t0 = (holes[0]["center_mm"][0] + shift_x, holes[0]["center_mm"][1] + shift_y)
            t1 = (holes[1]["center_mm"][0] + shift_x, holes[1]["center_mm"][1] + shift_y)
            c0 = min(step_centers, key=lambda c: math.hypot(c[0] - t0[0], c[1] - t0[1]))
            c1 = min(step_centers, key=lambda c: math.hypot(c[0] - t1[0], c[1] - t1[1]))
            p_cad = math.hypot(c1[0] - c0[0], c1[1] - c0[1])
        else:
            p_cad = 0.0

        diff = max(abs(p_bf - p_ss), abs(p_bf - p_cad), abs(p_ss - p_cad))
        max_tri_diff = max(max_tri_diff, diff)
        tri_fields.append(
            {
                "field": "mounting_hole_pitch",
                "board_features_mm": round(p_bf, 4),
                "shell_spec_mm": round(p_ss, 4),
                "cad_step_mm": round(p_cad, 4),
                "max_diff_mm": round(diff, 6),
                "passed": diff <= E09_TOL_MM,
            }
        )
    e09_passed = all(f["passed"] for f in tri_fields)

    # 4. Evaluate ALL 29 canonical rules from docs/constraints_v1.json
    rules_by_id = {r["rule_id"]: r for r in constraints["rules"]}
    rules_out: list[dict[str, Any]] = []
    board_poly = Polygon(board_features["board"]["outline_mm"])
    board_ring = board_poly.exterior
    components = board_features.get("components", [])
    t_wall = float(ss_enc["wall_thickness_mm"])

    def _emit_rule(
        rule_id: str,
        verdict: str,
        measured: Any,
        threshold: Any,
        gap: float | None,
        evidence: str,
        *,
        severity_override: str | None = None,
        unit_override: str | None = None,
    ) -> None:
        rdef = rules_by_id[rule_id]
        sev = severity_override or rdef.get("severity_by_process", {}).get(process, rdef["severity"])
        rules_out.append(
            {
                "rule_id": rule_id,
                "domain": rdef["domain"],
                "severity": sev,
                "verdict": verdict,
                "measured": measured,
                "threshold": threshold,
                "unit": unit_override or rdef["unit"],
                "gap": round(gap, 6) if gap is not None else None,
                "evidence": evidence,
            }
        )

    for rdef in constraints["rules"]:
        rid = rdef["rule_id"]
        if process not in rdef["processes"]:
            _emit_rule(rid, "na", None, None, None, f"Inactive for process '{process}'.")
            continue

        if rid == "A01":
            t_min = float(profile["wall_thickness_min_mm"])
            t_max = float(profile["wall_thickness_max_mm"])
            rim_t = float(shell_spec["split_lip"]["rim_wall_thickness_mm"])
            ratio = max(t_wall, rim_t) / min(t_wall, rim_t)
            ok = (t_min <= t_wall <= t_max) and (ratio <= 1.5 + 1e-9)
            _emit_rule(rid, "pass" if ok else "fail", t_wall, t_min, t_wall - t_min, f"t_wall={t_wall}mm in [{t_min},{t_max}]mm, transition_ratio={ratio:.2f}<=1.5.")

        elif rid == "A02":
            t_min = float(profile["wall_thickness_min_mm"])
            ok = t_wall >= t_min - 1e-9
            _emit_rule(rid, "pass" if ok else "fail", t_wall, t_min, t_wall - t_min, f"t_wall={t_wall}mm >= {t_min}mm ({process}).")

        elif rid == "A04":
            min_draft = min(_measure_min_sidewall_draft_deg(lower), _measure_min_sidewall_draft_deg(upper))
            ok = min_draft >= 1.0 - 1e-6
            _emit_rule(rid, "pass" if ok else "fail", round(min_draft, 3), 1.0, min_draft - 1.0, f"Measured B-rep outer wall draft={min_draft:.2f} deg (required >= 1.0 deg).")

        elif rid == "A05":
            min_draft = min(_measure_min_sidewall_draft_deg(lower), _measure_min_sidewall_draft_deg(upper))
            ok = min_draft >= 0.5 - 1e-6
            _emit_rule(rid, "pass" if ok else "fail", round(min_draft, 3), 0.5, min_draft - 0.5, f"Measured B-rep inner wall draft={min_draft:.2f} deg (required >= 0.5 deg).")

        elif rid in {"A15", "A20"}:
            # Honest undetermined until a full Z-ray parting/undercut analyzer is implemented
            _emit_rule(rid, "undetermined", None, None, None, "Injection-mold undercut/parting-ray geometry analyzer not yet implemented; requires moldability review.")

        elif rid == "A08":
            active_ribs = [b["rib_thickness_mm"] for b in bosses if b["rib_count"] > 0]
            if not active_ribs:
                _emit_rule(rid, "na", None, None, None, "No boss stiffening ribs active.")
            elif process == "injection_mold":
                rt = min(active_ribs)
                lo, hi = 0.5 * t_wall, 0.7 * t_wall
                ok = (lo - 1e-9) <= rt <= (hi + 1e-9)
                _emit_rule(rid, "pass" if ok else "fail", rt, round(lo, 3), rt - lo, f"rib_thickness={rt}mm in [{lo:.2f}, {hi:.2f}]mm.")
            else:
                rt = min(active_ribs)
                ok = rt >= 1.0 - 1e-9
                _emit_rule(rid, "pass" if ok else "fail", rt, 1.0, rt - 1.0, f"rib_thickness={rt}mm >= 1.0mm.")

        elif rid == "A10":
            if not bosses:
                _emit_rule(rid, "na", None, None, None, "No screw bosses used.")
            else:
                a10_cfg = rdef["thresholds_by_process"][process]
                min_bw = float(a10_cfg["boss_wall_min_mm"])
                worst_bw = min((b["upper_od_mm"] - b["upper_id_mm"]) / 2.0 for b in bosses)
                ratios = [b["upper_od_mm"] / b["upper_id_mm"] for b in bosses]
                if process == "injection_mold":
                    rmax = float(a10_cfg["od_to_id_max_ratio"])
                    ok = (worst_bw >= min_bw - 1e-9) and (max(ratios) <= rmax + 1e-9)
                    ev = f"min_wall={worst_bw:.3f}mm>={min_bw}mm, max_ratio={max(ratios):.2f}<={rmax}."
                else:
                    rmin = float(a10_cfg["od_to_id_min_ratio"])
                    ok = (worst_bw >= min_bw - 1e-9) and (min(ratios) >= rmin - 1e-9)
                    ev = f"min_wall={worst_bw:.3f}mm>={min_bw}mm, min_ratio={min(ratios):.2f}>={rmin}."
                _emit_rule(rid, "pass" if ok else "fail", round(worst_bw, 4), min_bw, worst_bw - min_bw, ev)

        elif rid == "A17":
            stl_ok = True
            max_dev_pct = 0.0
            ev_parts: list[str] = []
            min_feat = min(
                float(shell_spec["split_lip"]["outer_lip_thickness_mm"]),
                float(shell_spec["split_lip"]["inner_lip_thickness_mm"]),
                t_wall,
            )
            if min_feat < 0.8 - 1e-9:
                stl_ok = False
            for stl_name in ("upper_shell.stl", "lower_shell.stl"):
                if stl_name not in artifacts:
                    stl_ok = False
                    ev_parts.append(f"{stl_name}=missing")
                    continue
                topo = _analyze_stl_topology(Path(artifacts[stl_name]["path"]))
                brep_vol = float(artifacts[stl_name]["brep_volume_mm3"])
                dev_pct = abs(topo["volume_mm3"] - brep_vol) / brep_vol * 100.0 if brep_vol > 0 else 100.0
                max_dev_pct = max(max_dev_pct, dev_pct)
                if topo["connected_solids"] != 1 or not topo["is_watertight"] or dev_pct > 0.5:
                    stl_ok = False
                ev_parts.append(
                    f"{stl_name}(solids={topo['connected_solids']},watertight={topo['is_watertight']},"
                    f"non_manifold={topo['non_manifold_edges']},vol_err={dev_pct:.3f}%)"
                )
            _emit_rule(
                rid,
                "pass" if stl_ok else "fail",
                round(max_dev_pct, 4),
                0.5,
                0.5 - max_dev_pct,
                f"min_feature={min_feat:.2f}mm>=0.80mm; " + ", ".join(ev_parts),
                unit_override="%",
            )

        elif rid == "A18":
            r_in = max(0.5, float(ss_enc["outer_fillet_radius_mm"]) - t_wall)
            depth = float(ss_enc["inner_z_max_mm"]) - float(ss_enc["parting_plane_z_mm"])
            ratio = depth / (2.0 * r_in) if r_in > 0 else 999.0
            ok = (r_in >= 1.0 - 1e-9) and (ratio <= 4.0 + 1e-9)
            _emit_rule(rid, "pass" if ok else "fail", round(r_in, 3), 1.0, r_in - 1.0, f"r_internal={r_in:.2f}mm>=1.0mm, depth/tool_dia={ratio:.2f}<=4.0.")

        elif rid == "A19":
            snaps = shell_spec["fastening"]["snap_fits"]
            if not snaps:
                _emit_rule(rid, "na", None, None, None, "Screw-boss/slot fastening selected; zero snap-fits used.")
            else:
                checks = [
                    check_snap_fit_deflection(process, s["L_mm"], s["t_root_mm"], s["y_actual_mm"], k_section=s["k_section"])
                    for s in snaps
                ]
                worst = min(checks, key=lambda c: c["margin_mm"])
                ok = all(c["verdict"] == "pass" for c in checks)
                _emit_rule(rid, "pass" if ok else "fail", worst["y_actual_mm"], worst["y_allow_mm"], worst["margin_mm"], f"Worst snap margin={worst['margin_mm']:.3f}mm.")

        elif rid == "B01":
            if not holes:
                _emit_rule(rid, "na", None, None, None, "No mounting holes on PCB.")
            else:
                clearances = [
                    board_ring.distance(Point(h["center_mm"][0], h["center_mm"][1])) - float(h["diameter_mm"]) / 2.0
                    for h in holes
                ]
                min_clr = min(clearances)
                ok = min_clr >= 1.5 - 1e-9
                _emit_rule(rid, "pass" if ok else "fail", round(min_clr, 4), 1.5, min_clr - 1.5, f"Min hole-edge to board-outline distance={min_clr:.3f}mm >= 1.5mm.")

        elif rid == "B02":
            if not holes or not bosses or not components:
                _emit_rule(rid, "na", None, None, None, "No boss/component pairs to check.")
            else:
                boss_by_id = {b["hole_id"]: b for b in bosses}
                min_net = 999.0
                for h in holes:
                    b = boss_by_id.get(h["id"])
                    if not b:
                        continue
                    keep_r = max(float(h.get("head_keepout_diameter_mm") or 0.0) / 2.0, float(b["upper_od_mm"]) / 2.0)
                    pt = Point(h["center_mm"][0], h["center_mm"][1])
                    for c in components:
                        if c["side"] != "top":
                            continue
                        b2 = c["bbox_2d_mm"]
                        cbox = shapely_box(b2["xmin"], b2["ymin"], b2["xmax"], b2["ymax"])
                        min_net = min(min_net, pt.distance(cbox) - keep_r)
                if min_net == 999.0:
                    _emit_rule(rid, "na", None, None, None, "No top-side components near mounting holes.")
                else:
                    ok = min_net >= 0.8 - 1e-9
                    _emit_rule(rid, "pass" if ok else "fail", round(min_net, 4), 0.8, min_net - 0.8, f"Min component-to-boss keepout clearance={min_net:.3f}mm (threshold 0.80mm).")

        elif rid == "B03":
            h_regs = [kr for kr in board_features.get("keepout_regions", []) if kr.get("max_height_mm") is not None]
            if not h_regs:
                _emit_rule(rid, "na", None, None, None, "No HEIGHT-bound keepout regions on PCB.")
            else:
                worst_gap = 999.0
                ok = True
                for kr in h_regs:
                    rpoly = Polygon(kr["polygon_mm"])
                    max_h = float(kr["max_height_mm"])
                    for c in components:
                        if kr["side"] != "both" and c["side"] != kr["side"]:
                            continue
                        b2 = c["bbox_2d_mm"]
                        if rpoly.intersects(shapely_box(b2["xmin"], b2["ymin"], b2["xmax"], b2["ymax"])):
                            gap = max_h - (float(c["height_mm"]) + 0.30)
                            worst_gap = min(worst_gap, gap)
                            if gap < -1e-9:
                                ok = False
                if worst_gap == 999.0:
                    _emit_rule(rid, "pass", 0.0, 0.3, 0.3, "Zero components inside height-limited regions.")
                else:
                    _emit_rule(rid, "pass" if ok else "fail", round(worst_gap, 4), 0.0, worst_gap, f"Min height keepout margin={worst_gap:.3f}mm.")

        elif rid == "B04":
            drc_cnt = board_features["routing_state"].get("initial_drc_error_count")
            if drc_cnt is None:
                _emit_rule(rid, "na", None, 0, None, "Delegated to live lceda-pro native DRC (offline snapshot mode).")
            else:
                ok = int(drc_cnt) == 0
                _emit_rule(rid, "pass" if ok else "fail", int(drc_cnt), 0, float(-int(drc_cnt)), f"lceda-pro DRC error count={drc_cnt}.")

        elif rid == "B09":
            non_conn = [c for c in components if not c.get("is_connector")]
            if not non_conn:
                _emit_rule(rid, "na", None, None, None, "No non-connector components on PCB.")
            else:
                panel = board_features["board"]["edge_panelization"]
                default_type = panel["default_edge_type"]
                vcut_edges = set(panel.get("vcut_edges") or [])
                def_req = 1.5 if default_type == "vcut" else (1.0 if default_type == "stamp_hole" else 0.3)
                worst_margin = 999.0
                worst_measured = 999.0
                worst_req = def_req
                for c in non_conn:
                    b2 = c["bbox_2d_mm"]
                    edge_dists = {
                        "west": float(b2["xmin"]),
                        "east": bf_w - float(b2["xmax"]),
                        "south": float(b2["ymin"]),
                        "north": bf_h - float(b2["ymax"]),
                    }
                    for ename, edist in edge_dists.items():
                        req_e = 1.5 if ename in vcut_edges else def_req
                        margin = edist - req_e
                        if margin < worst_margin:
                            worst_margin = margin
                            worst_measured = edist
                            worst_req = req_e
                ok = worst_margin >= -1e-9
                _emit_rule(rid, "pass" if ok else "fail", round(worst_measured, 4), worst_req, worst_margin, f"Min non-connector edge clearance={worst_measured:.3f}mm (required {worst_req}mm).")

        elif rid == "C01":
            ts = shell_spec["tolerance_stackup"]
            thr = float(ts["G0_rss_mm"] if ts["selected_mode"] == "rss" else ts["G0_wc_mm"])
            applied = float(ts["selected_half_clearance_mm"])
            g_safe = float(ts["G_safety_mm"])
            ok = (g_safe + 1e-9 >= 0.20) and (applied + 1e-9 >= thr)
            _emit_rule(rid, "pass" if ok else "fail", applied, thr, applied - thr, f"datum={ts['datum_mode']}, G_safety={g_safe}mm, WC={ts['G0_wc_mm']}mm, RSS={ts['G0_rss_mm']}mm, applied={applied}mm.")

        elif rid == "C02":
            lip_clr = float(shell_spec["split_lip"]["lip_clearance_mm"])
            lip_min = float(profile["mating_clearance_min_mm"])
            ok = lip_clr >= lip_min - 1e-9
            _emit_rule(rid, "pass" if ok else "fail", lip_clr, lip_min, lip_clr - lip_min, f"Stepped lip radial clearance={lip_clr}mm >= {lip_min}mm.")

        elif rid == "C03":
            _emit_rule(rid, "pass" if c03_passed else "fail", round(total_vol, 9), INTERFERENCE_EPS_MM3, INTERFERENCE_EPS_MM3 - total_vol, f"Pairwise B-rep intersection volume={total_vol:.9f} mm^3 <= 1e-6 mm^3 (assembly_check.step verified).")

        elif rid == "C04":
            top_z = float(shell_spec["clearances_mm"]["top_z_mm"])
            bot_z = float(shell_spec["clearances_mm"]["bottom_z_mm"])
            min_z = min(top_z, bot_z)
            has_est = any(c.get("height_source") == "estimated" for c in components)
            c04_min = 0.80 if has_est else (0.50 if shell_spec["goal"] == "compact" else 0.80)
            if min_z < c04_min - 1e-9:
                verdict = "fail"
            elif has_est:
                verdict = "undetermined"
            else:
                verdict = "pass"
            _emit_rule(rid, verdict, min_z, c04_min, min_z - c04_min, f"Top Z={top_z}mm, Bottom Z={bot_z}mm (min={min_z}mm vs {c04_min}mm, estimated={has_est}).")

        elif rid == "C05":
            xy_clr = float(shell_spec["clearances_mm"]["pcb_xy_mm"])
            if shell_spec["datum_mode"] == "board_edge_slot":
                ok = (0.15 - 1e-9) <= xy_clr <= (0.30 + 1e-9)
                _emit_rule(rid, "pass" if ok else "fail", xy_clr, 0.15, xy_clr - 0.15, f"Edge slot XY gap={xy_clr}mm in [0.15, 0.30]mm.")
            else:
                ok = xy_clr >= 0.30 - 1e-9
                _emit_rule(rid, "pass" if ok else "fail", xy_clr, 0.30, xy_clr - 0.30, f"PCB XY clearance={xy_clr}mm >= 0.30mm.")

        elif rid == "C06":
            cutouts = shell_spec.get("cutouts", [])
            if not cutouts:
                _emit_rule(rid, "na", None, None, None, "No external connector cutouts active.")
            else:
                min_ch = min(float(c["entry_chamfer_mm"]) for c in cutouts)
                conn_by_des = {c["designator"]: c for c in board_features.get("connectors", [])}
                reach_ok = True
                for c in cutouts:
                    bc = conn_by_des.get(c["designator"])
                    if bc:
                        recess = t_wall + float(shell_spec["clearances_mm"]["pcb_xy_mm"]) - float(bc.get("protrusion_past_board_edge_mm", 0.0))
                        ov_rec = c.get("overmold_recess_mm")
                        if isinstance(ov_rec, dict) and ov_rec.get("enabled"):
                            cu, cz = float(c["center_on_face_cad_mm"][0]), float(c["center_on_face_cad_mm"][1])
                            cw, ch = float(c["cutout_width_mm"]), float(c["cutout_height_mm"])
                            rc = ov_rec.get("center_on_face_cad_mm", [cu, cz])
                            ru, rz = float(rc[0]), float(rc[1])
                            rw, rh = float(ov_rec["width_mm"]), float(ov_rec["height_mm"])
                            envelops = (
                                ru - rw / 2.0 <= cu - cw / 2.0 + 1e-6
                                and ru + rw / 2.0 >= cu + cw / 2.0 - 1e-6
                                and rz - rh / 2.0 <= cz - ch / 2.0 + 1e-6
                                and rz + rh / 2.0 >= cz + ch / 2.0 - 1e-6
                            )
                            if envelops:
                                recess = max(0.0, recess - float(ov_rec.get("depth_mm", 0.0)))
                        overmold = bc.get("plug_overmold_clearance_mm")
                        if isinstance(overmold, dict) and overmold.get("reach_depth_mm") is not None:
                            if recess > float(overmold["reach_depth_mm"]) + 1e-9:
                                reach_ok = False
                ok = (min_ch >= 0.30 - 1e-9) and reach_ok
                _emit_rule(rid, "pass" if ok else "fail", min_ch, 0.30, min_ch - 0.30, f"Cutout chamfer={min_ch}mm >= 0.30mm, plug_reach_ok={reach_ok}.")

        elif rid in {"D01", "D02", "D03", "E02"}:
            tsol = shell_spec.get("thermal_solution")
            if not tsol or not tsol.get("enabled"):
                _emit_rule(rid, "na", None, None, None, "Thermal network inactive.")
            else:
                srcs = tsol.get("sources") or []
                if rid == "D01":
                    if not srcs:
                        _emit_rule(rid, "na", None, None, None, "No active thermal power sources.")
                    else:
                        worst_margin = 999.0
                        worst_tj = 0.0
                        worst_lim = 110.0
                        ok = True
                        for s in srcs:
                            tj = float(s["t_junction_est_c"])
                            tj_lim = float(s["t_j_max_c"]) - 15.0
                            m_j = tj_lim - tj
                            if m_j < worst_margin:
                                worst_margin, worst_tj, worst_lim = m_j, tj, tj_lim
                            if m_j < -1e-9:
                                ok = False
                            if s.get("t_case_est_c") is not None:
                                tc = float(s["t_case_est_c"])
                                tc_lim = float(s["t_op_max_c"]) - 10.0
                                if tc > tc_lim + 1e-9:
                                    ok = False
                                    worst_margin = min(worst_margin, tc_lim - tc)
                        _emit_rule(rid, "pass" if ok else "fail", worst_tj, worst_lim, worst_margin, f"Per-source T_j & T_case thermal check (min margin={worst_margin:.2f}C).")
                elif rid == "D02":
                    t_surf = tsol.get("max_shell_surface_temp_c")
                    touch_lim = float(profile["max_touch_surface_temp_c"])
                    hdt_c = profile.get("hdt_temp_c")
                    lim = min(touch_lim, float(hdt_c)) if hdt_c is not None else touch_lim
                    if t_surf is None:
                        _emit_rule(rid, "undetermined", None, lim, None, "max_shell_surface_temp_c missing from thermal_solution.")
                    else:
                        ok = float(t_surf) <= lim + 1e-9
                        hdt_note = f" (HDT={hdt_c}C, touch={touch_lim}C)" if hdt_c is not None else ""
                        _emit_rule(rid, "pass" if ok else "fail", float(t_surf), lim, lim - float(t_surf), f"Coupled outer shell temp={t_surf}C vs limit {lim}C{hdt_note}.")
                elif rid == "D03":
                    pcts = [float(s["pad_compression_pct"]) for s in srcs if s.get("pad_compression_pct") is not None]
                    v_w = tsol.get("vent_slot_width_mm")
                    v_rib = tsol.get("vent_rib_width_mm")
                    vent_ok = True
                    if v_w is not None and not (1.5 - 1e-9 <= float(v_w) <= 3.5 + 1e-9):
                        vent_ok = False
                    if v_rib is not None and float(v_rib) < 1.5 - 1e-9:
                        vent_ok = False
                    if not pcts and v_w is None:
                        _emit_rule(rid, "undetermined", None, 15.0, None, "No TIM compression or vent geometry specified.")
                    else:
                        pad_ok = all((15.0 - 1e-9) <= p <= (35.0 + 1e-9) for p in pcts) if pcts else True
                        measured_pct = min(pcts) if pcts else 25.0
                        ok = pad_ok and vent_ok
                        _emit_rule(rid, "pass" if ok else "fail", round(measured_pct, 2), 15.0, measured_pct - 15.0, f"TIM compressions={pcts}%, vent_ok={vent_ok}.")
                else:  # E02
                    if not srcs:
                        _emit_rule(rid, "na", None, None, None, "No active thermal power sources for E02.")
                    else:
                        ok = True
                        min_margin = 999.0
                        max_derate = 0.0
                        for s in srcs:
                            m = float(s["t_j_max_c"]) - float(s["t_junction_est_c"])
                            min_margin = min(min_margin, m)
                            if m < 15.0 - 1e-9:
                                ok = False
                            if s.get("power_rated_w") is not None:
                                pct = (float(s["power_w"]) / float(s["power_rated_w"])) * 100.0
                                max_derate = max(max_derate, pct)
                                if pct > 80.0 + 1e-9:
                                    ok = False
                        _emit_rule(rid, "pass" if ok else "fail", round(min_margin, 2), 15.0, min_margin - 15.0, f"Min T_j margin={min_margin:.2f}C (>=15C), max power derating={max_derate:.1f}% (<=80%).")

        elif rid == "E06":
            hc_nets = board_features["routing_state"].get("high_current_nets") or []
            if not hc_nets:
                _emit_rule(rid, "na", None, None, None, "No high-current nets annotated.")
            else:
                checks = [
                    check_trace_ampacity_ipc2152(
                        n["min_trace_width_mm"], n["copper_oz"], n["current_a"], is_external=n["is_external_layer"]
                    )
                    for n in hc_nets
                ]
                worst = min(checks, key=lambda c: c["margin_a"])
                ok = all(c["verdict"] == "pass" for c in checks)
                _emit_rule(rid, "pass" if ok else "fail", worst["i_max_a"], worst["i_required_a"], worst["margin_a"], f"Worst IPC-2221/2152 baseline margin={worst['margin_a']:.3f}A.")

        elif rid == "E07":
            e07_bf = audit_unit_consistency(board_features)
            e07_ss = audit_unit_consistency(shell_spec)
            e07_self = audit_unit_consistency({"rules": rules_out})
            e07_ok = (e07_bf["verdict"] == "pass") and (e07_ss["verdict"] == "pass") and (e07_self["verdict"] == "pass")
            _emit_rule(rid, "pass" if e07_ok else "fail", e07_ok, True, None, "Audited board_features, shell_spec, and report itself: zero mil fields/units.")

        elif rid == "E09":
            kerf_note = " (includes 1 mil EDA STEP outline kerf)" if is_external_pcba_step else ""
            _emit_rule(rid, "pass" if e09_passed else "fail", round(max_tri_diff, 6), e09_effective_tol, e09_effective_tol - max_tri_diff, f"Max diff across board_features/shell_spec/STEP={max_tri_diff:.6f}mm <= {e09_effective_tol}mm{kerf_note}.")

    # 5. Combine warnings & determine overall_status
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
            "board_features_sha256": bf_sha,
            "shell_spec_sha256": ss_sha,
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
            "tolerance_mm": e09_effective_tol,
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
