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
