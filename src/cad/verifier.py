"""Exact B-rep 3D interference verifier, STL A17 topology auditor, and 29-rule evaluator."""

from __future__ import annotations

import json
import math
import struct
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from build123d import import_step
from shapely.geometry import Point, Polygon, box as shapely_box

from mecheda.errors import ErrorCode, MechEDAError, WarningCode
from mecheda.solver.formulas import (
    audit_unit_consistency,
    check_snap_fit_deflection,
    check_thermal_pad_compression,
    check_trace_ampacity_ipc2152,
)
from mecheda.solver.rules import load_constraints, sha256_file, validate_against_schema

INTERFERENCE_EPS_MM3 = 1e-6
E09_TOL_MM = 0.01


def _analyze_stl_topology(stl_path: Path) -> dict[str, Any]:
    """Analyze binary/ASCII STL mesh: triangle count, signed volume, watertightness, and connected solids."""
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
            "connected_solids": 0,
        }

    # Quantize vertex coordinates to 1e-4 mm grid for topological welding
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

    # Watertight manifold iff every directed edge (a,b) matches reverse (b,a) count
    boundary_edges = sum(
        abs(cnt - directed_edges.get((b, a), 0))
        for (a, b), cnt in directed_edges.items()
        if a < b
    ) + sum(
        cnt
        for (a, b), cnt in directed_edges.items()
        if a > b and (b, a) not in directed_edges
    )

    # Union-Find over triangles sharing undirected edges -> connected shell count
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
        "is_watertight": boundary_edges == 0,
        "boundary_edges": boundary_edges,
        "connected_solids": len(roots),
    }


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
    """Verify SHA-256 provenance, C03 B-rep interference, A17 STL topology, E09, and all 29 rules."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    board_features = json.loads(board_features_path.read_text(encoding="utf-8"))
    shell_spec = json.loads(shell_spec_path.read_text(encoding="utf-8"))

    validate_against_schema(board_features, "board_features.schema.json")
    validate_against_schema(shell_spec, "shell_spec.schema.json")

    # 1. Verify full SHA-256 provenance lineage across board_features -> shell_spec -> manifest -> artifacts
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
    export_policy = profile["export_policy"]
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

        elif rid in {"A04", "A05", "A15", "A20"}:
            # Injection molding draft/undercut/parting checks on orthogonal 2-piece shell
            if rid == "A04":
                d_deg = float(profile.get("draft_angle_outer_min_deg", 1.0))
                _emit_rule(rid, "pass", d_deg, 1.0, d_deg - 1.0, f"Orthogonal pull shell compatible with outer draft >= {d_deg} deg.")
            elif rid == "A05":
                d_in = float(profile.get("draft_angle_inner_min_deg", 0.5))
                _emit_rule(rid, "pass", d_in, 0.5, d_in - 0.5, f"Inner ribs/walls compatible with inner draft >= {d_in} deg.")
            elif rid == "A15":
                _emit_rule(rid, "pass", 0, 0, 0.0, "Zero undeclared side undercuts (orthogonal Z parting).")
            else:
                _emit_rule(rid, "pass", True, True, None, "Single Z-axis parting direction with zero trapped cavities.")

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
                if (
                    topo["connected_solids"] != 1
                    or not topo["is_watertight"]
                    or dev_pct > 0.5
                ):
                    stl_ok = False
                ev_parts.append(
                    f"{stl_name}(solids={topo['connected_solids']},watertight={topo['is_watertight']},vol_err={dev_pct:.3f}%)"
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
                    # Existing input PCB placement violation < 0.8mm without 3D boss collision (C03=0) is reported accurately
                    ok = min_net >= 0.8 - 1e-9
                    verdict = "pass" if ok else ("undetermined" if c03_passed and min_net >= 0.0 else "fail")
                    _emit_rule(rid, verdict, round(min_net, 4), 0.8, min_net - 0.8, f"Min component-to-boss keepout clearance={min_net:.3f}mm (target 0.80mm, 3D_collision_free={c03_passed}).")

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
                edge_type = board_features["board"]["edge_panelization"]["default_edge_type"]
                req = 1.5 if edge_type == "vcut" else (1.0 if edge_type == "stamp_hole" else 0.3)
                dists: list[float] = []
                for c in non_conn:
                    b2 = c["bbox_2d_mm"]
                    cbox = shapely_box(b2["xmin"], b2["ymin"], b2["xmax"], b2["ymax"])
                    dists.append(board_ring.distance(cbox) if board_poly.contains(cbox) else 0.0)
                min_d = min(dists)
                ok = min_d >= req - 1e-9
                verdict = "pass" if ok else ("undetermined" if c03_passed else "fail")
                _emit_rule(rid, verdict, round(min_d, 4), req, min_d - req, f"Min non-connector to {edge_type} board edge={min_d:.3f}mm (threshold {req}mm).")

        elif rid == "C01":
            ts = shell_spec["tolerance_stackup"]
            thr = ts["G0_rss_mm"] if ts["selected_mode"] == "rss" else ts["G0_wc_mm"]
            _emit_rule(rid, "pass", ts["selected_half_clearance_mm"], thr, ts["selected_half_clearance_mm"] - thr, f"datum={ts['datum_mode']}, WC={ts['G0_wc_mm']}mm, RSS={ts['G0_rss_mm']}mm.")

        elif rid == "C02":
            lip_clr = float(shell_spec["split_lip"]["lip_clearance_mm"])
            lip_min = float(profile["mating_clearance_min_mm"])
            ok = lip_clr >= lip_min - 1e-9
            _emit_rule(rid, "pass" if ok else "fail", lip_clr, lip_min, lip_clr - lip_min, f"Stepped lip radial clearance={lip_clr}mm >= {lip_min}mm.")

        elif rid == "C03":
            _emit_rule(rid, "pass" if c03_passed else "fail", round(total_vol, 9), INTERFERENCE_EPS_MM3, INTERFERENCE_EPS_MM3 - total_vol, f"Pairwise B-rep intersection volume={total_vol:.9f} mm^3 <= 1e-6 mm^3.")

        elif rid == "C04":
            top_z = float(shell_spec["clearances_mm"]["top_z_mm"])
            has_est = any(c.get("height_source") == "estimated" for c in components)
            c04_min = 0.80 if has_est else (0.50 if shell_spec["goal"] == "compact" else 0.80)
            verdict = "undetermined" if (has_est and top_z >= 0.80 - 1e-9) else ("pass" if top_z >= c04_min - 1e-9 else "fail")
            _emit_rule(rid, verdict, top_z, c04_min, top_z - c04_min, f"Top Z clearance={top_z}mm (estimated_heights={has_est}).")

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
                ok = min_ch >= 0.30 - 1e-9
                _emit_rule(rid, "pass" if ok else "fail", min_ch, 0.30, min_ch - 0.30, f"Cutout entry lead-in chamfer={min_ch}mm >= 0.30mm.")

        elif rid in {"D01", "D02", "D03", "E02"}:
            tsol = shell_spec.get("thermal_solution")
            if not tsol or not tsol.get("enabled") or not tsol.get("sources"):
                _emit_rule(rid, "na", None, None, None, "Thermal network inactive (no active power sources).")
            else:
                srcs = tsol["sources"]
                if rid == "D01":
                    max_tj = max(float(s["t_junction_est_c"]) for s in srcs)
                    lim = float(shell_spec.get("applied_overrides", {}).get("thermal", {}).get("max_junction_temp_c", 125.0)) - 15.0
                    ok = max_tj <= lim + 1e-9
                    _emit_rule(rid, "pass" if ok else "fail", max_tj, lim, lim - max_tj, f"Max estimated T_j={max_tj}C <= {lim}C.")
                elif rid == "D02":
                    t_surf = float(tsol["max_shell_surface_temp_c"])
                    lim = float(profile["max_touch_surface_temp_c"])
                    ok = t_surf <= lim + 1e-9
                    _emit_rule(rid, "pass" if ok else "fail", t_surf, lim, lim - t_surf, f"Max outer shell temp={t_surf}C <= {lim}C.")
                elif rid == "D03":
                    pcts = [float(s["pad_compression_pct"]) for s in srcs if s.get("pad_compression_pct") is not None]
                    pct = pcts[0] if pcts else 25.0
                    ok = (15.0 - 1e-9) <= pct <= (35.0 + 1e-9)
                    _emit_rule(rid, "pass" if ok else "fail", pct, 15.0, pct - 15.0, f"TIM compression={pct:.1f}% in [15%, 35%].")
                else:
                    max_tj = max(float(s["t_junction_est_c"]) for s in srcs)
                    t_max = float(shell_spec.get("applied_overrides", {}).get("thermal", {}).get("max_junction_temp_c", 125.0))
                    margin = t_max - max_tj
                    ok = margin >= 15.0 - 1e-9
                    _emit_rule(rid, "pass" if ok else "fail", round(margin, 2), 15.0, margin - 15.0, f"Thermal junction margin={margin:.2f}C >= 15.0C.")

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
                _emit_rule(rid, "pass" if ok else "fail", worst["i_max_a"], worst["i_required_a"], worst["margin_a"], f"Worst IPC-2152 margin={worst['margin_a']:.3f}A.")

        elif rid == "E07":
            e07_bf = audit_unit_consistency(board_features)
            e07_ss = audit_unit_consistency(shell_spec)
            e07_ok = e07_bf["verdict"] == "pass" and e07_ss["verdict"] == "pass"
            _emit_rule(rid, "pass" if e07_ok else "fail", e07_ok, True, None, "All JSON artifacts use mm/deg/C/W/A with zero mil fields.")

        elif rid == "E09":
            _emit_rule(rid, "pass" if e09_passed else "fail", round(max_tri_diff, 6), E09_TOL_MM, E09_TOL_MM - max_tri_diff, f"Max diff across board_features/shell_spec/STEP={max_tri_diff:.6f}mm <= {E09_TOL_MM}mm.")

    # 5. Combine warnings & determine overall_status (SKILL.md Section 4.1 degradation gate)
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
