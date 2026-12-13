"""P9.1 industrial CAD polish verification tests."""

from __future__ import annotations

import json
import math
from pathlib import Path

from build123d import GeomType, import_step

from mecheda.cad.enclosure_builder import build_enclosure_cad
from mecheda.cad.verifier import _analyze_stl_topology, verify_build_artifacts
from mecheda.eda.epcb2_parser import extract_board_features
from mecheda.runner import run_engineering_case
from mecheda.solver.engine import solve_enclosure
from mecheda.solver.rules import sha256_file
from test_vertical_slice import _create_sample_eprj3

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_p91_case2_cnc_thermal_pedestal_bottom_z_exact_and_zero_interference(tmp_path: Path) -> None:
    out_dir = tmp_path / "case2_polish"
    summary = run_engineering_case(
        REPO_ROOT / "examples" / "case2_power_thermal" / "case.yaml",
        out_dir,
        skip_cli_verify=True,
    )
    assert summary["overall_status"] == "passed"
    assert summary["interference_volume_mm3"] <= 1e-6
    assert summary["rules_summary"]["failed"] == 0

    spec = json.loads((out_dir / "shell_spec.json").read_text(encoding="utf-8"))
    th = spec["thermal_solution"]
    assert th["cooling_mode"] == "conduction_pedestal"
    assert th["vent_slot_count"] == 0
    assert th["fin_groove_count"] > 0
    assert len(th["pedestals"]) >= 2

    # Measure downward-facing planar faces on upper_shell.step at each pedestal XY center
    upper = import_step(str(out_dir / "cad" / "upper_shell.step"))
    downward_faces = []
    for f in upper.faces():
        if f.geom_type != GeomType.PLANE:
            continue
        n = f.normal_at()
        if float(n.Z) < -0.99:
            bb = f.bounding_box()
            downward_faces.append((bb.min.X, bb.max.X, bb.min.Y, bb.max.Y, float(bb.min.Z)))

    for ped in th["pedestals"]:
        px, py = float(ped["center_cad_mm"][0]), float(ped["center_cad_mm"][1])
        expected_z = float(ped["comp_top_z_mm"]) + float(ped["tim_compressed_mm"])
        assert math.isclose(float(ped["bottom_z_mm"]), expected_z, abs_tol=1e-3)

        matched_z = [
            fz
            for (x0, x1, y0, y1, fz) in downward_faces
            if (x0 - 0.1 <= px <= x1 + 0.1) and (y0 - 0.1 <= py <= y1 + 0.1) and abs(fz - expected_z) < 0.05
        ]
        assert matched_z, f"Pedestal {ped['designator']} downward face at Z={expected_z} not found in upper_shell.step"
        assert min(abs(z - expected_z) for z in matched_z) < 0.01


def test_p91_cutout_flare_overmold_recess_and_watertight_stl(tmp_path: Path) -> None:
    proj = _create_sample_eprj3(tmp_path, routed=False)
    bf = extract_board_features(proj)
    # Set connector protrusion=0.0 so overmold_recess_mm activates on 2.0mm resin wall
    for conn in bf["connectors"]:
        conn["protrusion_past_board_edge_mm"] = 0.0
    bf_path = tmp_path / "bf.json"
    bf_path.write_text(json.dumps(bf, indent=2), encoding="utf-8")
    spec = solve_enclosure(bf, process="3d_print_resin", goal="standard", source_board_sha256=sha256_file(bf_path))

    assert spec["enclosure"]["top_bottom_edge_finish"] == {"style": "fillet", "size_mm": 0.8}
    assert any(
        isinstance(c.get("overmold_recess_mm"), dict) and c["overmold_recess_mm"]["enabled"]
        for c in spec["cutouts"]
    )

    ss_path = tmp_path / "ss.json"
    ss_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    cad_dir = tmp_path / "cad"
    build_enclosure_cad(bf, spec, cad_dir, board_features_path=bf_path, shell_spec_path=ss_path)

    for stl_name in ("upper_shell.stl", "lower_shell.stl"):
        topo = _analyze_stl_topology(cad_dir / stl_name)
        assert topo["connected_solids"] == 1
        assert topo["is_watertight"] is True
        assert topo["boundary_edges"] == 0
        assert topo["non_manifold_edges"] == 0

    rep = verify_build_artifacts(cad_dir / "run_manifest.json", bf_path, ss_path)
    rules = {r["rule_id"]: r for r in rep["rules"]}
    assert rules["C03"]["verdict"] == "pass"
    assert rules["C06"]["verdict"] == "pass"
    assert rules["A17"]["verdict"] == "pass"


def test_p91_board_edge_slot_generates_clamping_ledges_with_zero_interference(tmp_path: Path) -> None:
    proj = _create_sample_eprj3(tmp_path, routed=False)
    bf = extract_board_features(proj)
    # Remove mounting holes so solver selects board_edge_slot datum mode
    bf["mounting_holes"] = []
    bf_path = tmp_path / "bf.json"
    bf_path.write_text(json.dumps(bf, indent=2), encoding="utf-8")
    spec = solve_enclosure(bf, process="3d_print_nylon", goal="standard", source_board_sha256=sha256_file(bf_path))

    assert spec["datum_mode"] == "board_edge_slot"
    assert spec["fastening"]["screw_bosses"] == []
    assert isinstance(spec["board_edge_slots"], dict) and spec["board_edge_slots"]["enabled"] is True
    assert spec["split_lip"]["local_rim_thickened"] is True  # nylon 1.8mm triggers external rim collar

    ss_path = tmp_path / "ss.json"
    ss_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    cad_dir = tmp_path / "cad"
    m_with = build_enclosure_cad(bf, spec, cad_dir, board_features_path=bf_path, shell_spec_path=ss_path)

    # Compare against disabled board_edge_slots to confirm real B-rep ledges were added
    spec_no_slot = json.loads(json.dumps(spec))
    spec_no_slot["board_edge_slots"] = None
    cad_dir_no = tmp_path / "cad_no"
    m_without = build_enclosure_cad(bf, spec_no_slot, cad_dir_no)
    assert m_with["artifacts"]["lower_shell.step"]["brep_volume_mm3"] > m_without["artifacts"]["lower_shell.step"]["brep_volume_mm3"]
    assert m_with["artifacts"]["upper_shell.step"]["brep_volume_mm3"] > m_without["artifacts"]["upper_shell.step"]["brep_volume_mm3"]

    rep = verify_build_artifacts(cad_dir / "run_manifest.json", bf_path, ss_path)
    rules = {r["rule_id"]: r for r in rep["rules"]}
    assert rules["C03"]["verdict"] == "pass"
    assert rules["A17"]["verdict"] == "pass"
    assert rules["E09"]["verdict"] == "pass"


def test_audit01_plain_wall_cutout_flare_preserved_when_rim_thickened(tmp_path: Path) -> None:
    """When local_rim_thickened is active, plain-wall segments outside the collar must keep full 0.40mm 45-deg flare."""
    out_dir = tmp_path / "case1_flare"
    summary = run_engineering_case(
        REPO_ROOT / "examples" / "case1_compact_mcu" / "case.yaml",
        out_dir,
        skip_cli_verify=True,
    )
    assert summary["overall_status"] == "passed"
    spec = json.loads((out_dir / "shell_spec.json").read_text(encoding="utf-8"))
    assert spec["split_lip"]["local_rim_thickened"] is True
    outer_w = float(spec["enclosure"]["outer_width_mm"])
    x_plain_wall = -outer_w / 2.0  # west plain wall X coordinate

    upper = import_step(str(out_dir / "cad" / "upper_shell.step"))
    # Find the top flare face of west cutout J1 (above collar, Z > 4.5, tilted 45 deg in XZ)
    flare_depths = []
    for f in upper.faces():
        if f.geom_type != GeomType.PLANE:
            continue
        bb = f.bounding_box()
        if bb.max.Z > 4.5 and bb.min.X <= x_plain_wall + 0.05:
            n = f.normal_at()
            if abs(abs(float(n.X)) - math.sqrt(0.5)) < 0.05 and abs(abs(float(n.Z)) - math.sqrt(0.5)) < 0.05:
                flare_depths.append(float(bb.max.X) - x_plain_wall)
    assert flare_depths, "Expected 45-deg entry flare face on plain upper west wall for Case 1 J1"
    assert max(flare_depths) >= 0.39


def test_audit02_case3_overmold_recess_clamped_below_top_fillet(tmp_path: Path) -> None:
    """Overmold recess on tall connector J1 must stay strictly below top outer fillet without notching roof edge."""
    out_dir = tmp_path / "case3_clamp"
    summary = run_engineering_case(
        REPO_ROOT / "examples" / "case3_can_flange" / "case.yaml",
        out_dir,
        skip_cli_verify=True,
    )
    assert summary["overall_status"] == "passed"
    spec = json.loads((out_dir / "shell_spec.json").read_text(encoding="utf-8"))
    outer_z_max = float(spec["enclosure"]["outer_z_max_mm"])
    outer_w = float(spec["enclosure"]["outer_width_mm"])
    end_r = float(spec["enclosure"]["top_bottom_edge_finish"]["size_mm"])

    j1 = next(c for c in spec["cutouts"] if c["designator"] == "J1")
    rec = j1["overmold_recess_mm"]
    assert rec is not None and rec["enabled"] is True
    rec_cz = float(rec["center_on_face_cad_mm"][1])
    rec_top_z = rec_cz + float(rec["height_mm"]) / 2.0
    assert rec_top_z <= outer_z_max - (end_r + 0.35) + 1e-4

    # Top flat roof face at Z == outer_z_max must retain full symmetric X span [-outer_w/2 + end_r, +outer_w/2 - end_r]
    upper = import_step(str(out_dir / "cad" / "upper_shell.step"))
    top_face = upper.faces().sort_by()[-1]
    tbb = top_face.bounding_box()
    expected_half_x = outer_w / 2.0 - end_r
    assert math.isclose(abs(float(tbb.min.X)), expected_half_x, abs_tol=0.05)
    assert math.isclose(abs(float(tbb.max.X)), expected_half_x, abs_tol=0.05)


def test_audit05_06_10_true_45deg_ribs_bridge_guard_and_no_fabricated_pedestal(tmp_path: Path) -> None:
    # 1. Verify Case 2 boss stiffening ribs have exact 45.0 deg hypotenuse normals (not ~68 deg)
    out_dir = tmp_path / "case2_ribs"
    run_engineering_case(
        REPO_ROOT / "examples" / "case2_power_thermal" / "case.yaml",
        out_dir,
        skip_cli_verify=True,
    )
    spec2 = json.loads((out_dir / "shell_spec.json").read_text(encoding="utf-8"))
    inner_w = float(spec2["enclosure"]["inner_width_mm"])
    inner_l = float(spec2["enclosure"]["inner_length_mm"])
    inner_z_max = float(spec2["enclosure"]["inner_z_max_mm"])
    board_t = float(spec2["enclosure"]["board_thickness_mm"])

    upper = import_step(str(out_dir / "cad" / "upper_shell.step"))
    rib_angles = []
    for f in upper.faces():
        if f.geom_type != GeomType.PLANE:
            continue
        bb = f.bounding_box()
        # Inside cavity (away from outer chamfer / lip), inclined plane
        if (
            bb.min.X > -inner_w / 2.0 + 0.1
            and bb.max.X < inner_w / 2.0 - 0.1
            and bb.min.Y > -inner_l / 2.0 + 0.1
            and bb.max.Y < inner_l / 2.0 - 0.1
            and bb.min.Z >= board_t + 0.5
            and bb.max.Z <= inner_z_max + 0.05
        ):
            n = f.normal_at()
            nz = abs(float(n.Z))
            if 0.15 < nz < 0.95:
                rib_angles.append(math.degrees(math.acos(nz)))
    assert rib_angles, "Expected inclined boss stiffening rib faces inside upper cavity"
    for ang in rib_angles:
        assert math.isclose(ang, 45.0, abs_tol=0.2), f"Rib angle {ang:.2f} deg != 45.0 deg"

    # 2. Audit #6: ghost/non-top thermal designator must NOT fabricate a pedestal at (0,0)
    proj = _create_sample_eprj3(tmp_path / "ghost_ped", routed=False)
    bf = extract_board_features(proj)
    ov_ghost = {
        "schema_version": "1.0",
        "thermal": {
            "power_sources": [
                {"designator": "U_NONEXISTENT", "power_w": 1.0, "r_jc_k_w": 3.0, "t_j_max_c": 125.0}
            ]
        },
    }
    spec_ghost = solve_enclosure(bf, process="cnc_alu", goal="thermal_coupled", override=ov_ghost)
    assert spec_ghost["thermal_solution"]["pedestals"] == []
    assert any(w["code"] == "WARN_PEDESTAL_TARGET_NOT_ON_TOP" for w in spec_ghost["solver_warnings"])

    # 3. Audit #10: component placed inside <2.5mm near-wall boss bridge corridor must not collide with bridged rib
    bf_bridge = json.loads(json.dumps(bf))
    # West inner wall is at x = -0.45 (pcb_xy=0.45); hole at x=4.0 (M2 r_boss=2.1 -> boss edge at 1.9, w_gap=2.35 < 2.5!)
    # Place C_WALL at x in [-0.25, -0.12] so dist to hole center is 4.12 >= 4.10 (rib_count==4!) while inside bridge corridor!
    bf_bridge["mounting_holes"][0]["center_mm"] = [4.0, 15.0]
    bf_bridge["mounting_holes"][0]["diameter_mm"] = 2.2
    c_wall = json.loads(json.dumps(bf_bridge["components"][0]))
    c_wall.update(
        {
            "primitive_id": "c_corridor",
            "designator": "C_WALL",
            "side": "top",
            "mounting_type": "smd",
            "is_connector": True,
            "is_heat_source": False,
            "center_mm": [-0.18, 15.0],
            "rotation_deg": 0.0,
            "bbox_2d_mm": {"xmin": -0.25, "ymin": 14.2, "xmax": -0.12, "ymax": 15.8},
            "height_mm": 6.5,
            "height_source": "property",
            "bbox_3d_mm": {"xmin": -0.25, "ymin": 14.2, "zmin": 1.6, "xmax": -0.12, "ymax": 15.8, "zmax": 8.1},
        }
    )
    bf_bridge["components"] = [c_wall]
    bf_bridge["connectors"] = []
    bf_b_path = tmp_path / "bf_bridge.json"
    bf_b_path.write_text(json.dumps(bf_bridge, indent=2), encoding="utf-8")
    spec_b = solve_enclosure(
        bf_bridge, process="3d_print_resin", goal="standard", source_board_sha256=sha256_file(bf_b_path)
    )
    assert spec_b["fastening"]["screw_bosses"][0]["rib_count"] == 4
    ss_b_path = tmp_path / "ss_bridge.json"
    ss_b_path.write_text(json.dumps(spec_b, indent=2), encoding="utf-8")
    cad_b = tmp_path / "cad_bridge"
    build_enclosure_cad(bf_bridge, spec_b, cad_b, board_features_path=bf_b_path, shell_spec_path=ss_b_path)
    rep_b = verify_build_artifacts(cad_b / "run_manifest.json", bf_b_path, ss_b_path)
    rules_b = {r["rule_id"]: r for r in rep_b["rules"]}
    assert rules_b["C03"]["verdict"] == "pass"
    assert rep_b["interference_check"]["total_interference_volume_mm3"] <= 1e-6

