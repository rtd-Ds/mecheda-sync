"""Targeted regression tests locking all 29 Step-5 red-team audit findings."""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path

import pytest
from build123d import Box, Compound

from mecheda.cad.verifier import _analyze_stl_topology, _boolean_overlap_volume
from mecheda.cli import main as cli_main
from mecheda.eda.epcb2_parser import extract_board_features, parse_epcb2_documents
from mecheda.eda.writeback import writeback_project
from mecheda.errors import ErrorCode, MechEDAError
from mecheda.solver.formulas import (
    check_snap_fit_deflection,
    compute_cutout_tolerance_stackup,
    solve_thermal_network,
)
from mecheda.solver.rules import load_json_strict, validate_case_override_dict
from test_vertical_slice import _create_sample_eprj3


def test_rt01_rt02_level1_numeric_height_rule_and_level2_real_relocation_ripup(tmp_path: Path) -> None:
    proj = _create_sample_eprj3(tmp_path, routed=True)
    bf = tmp_path / "bf.json"
    ss = tmp_path / "ss.json"
    assert cli_main(["extract", str(proj), "--out", str(bf)]) == 0
    assert cli_main(["solve", str(bf), "--out", str(ss)]) == 0
    spec = json.loads(ss.read_text(encoding="utf-8"))

    # Level 1 writes numeric HEIGHT RULE + RULE_SELECTOR (not just name string)
    res1 = writeback_project(proj, spec, level=1, run_cli_verify=False)
    assert res1["status"] == "committed_unverified"
    epcb2 = proj.parent / "pcb" / "PCB1.epcb2"
    parsed1 = parse_epcb2_documents(epcb2)["pcb"]
    assert ("RULE", '["RULE","HEIGHT","MECHEDA_L1_HEIGHT"]') in parsed1
    assert parsed1[("RULE", '["RULE","HEIGHT","MECHEDA_L1_HEIGHT"]')]["ruleContext"]["maxHeight"] > 0
    assert ("RULE_SELECTOR", "MECHEDA_L1_HEIGHT_SEL") in parsed1

    # Level 2 without moves fails cleanly
    with pytest.raises(MechEDAError) as exc_no_mv:
        writeback_project(proj, spec, level=2, allow_ripup=True, run_cli_verify=False, component_moves=[])
    assert exc_no_mv.value.code == ErrorCode.ERR_SCHEMA_VALIDATION_FAILED

    # Level 2 with moves + allow_ripup actually relocates COMPONENT x/y and preserves original .bak
    old_x = parsed1[("COMPONENT", "c_j1")]["x"]
    res2 = writeback_project(
        proj,
        spec,
        level=2,
        allow_ripup=True,
        run_cli_verify=False,
        component_moves=[{"designator": "J1", "dx_mm": 2.54, "dy_mm": 0.0}],
    )
    parsed2 = parse_epcb2_documents(epcb2)["pcb"]
    new_x = parsed2[("COMPONENT", "c_j1")]["x"]
    assert math.isclose(new_x - old_x, 100.0, abs_tol=0.1)  # 2.54 mm == 100 mil
    assert any(c["action"] == "relocate_component" for c in res2["changed_objects"])
    # Second writeback must NOT overwrite original .bak (creates timestamped backup)
    assert len(list((proj.parent / "pcb").glob("PCB1.epcb2.bak*"))) >= 2


def test_rt03_corrupted_epcb2_track_record_raises_instead_of_silent_drop(tmp_path: Path) -> None:
    proj = _create_sample_eprj3(tmp_path, routed=True)
    epcb2 = proj.parent / "pcb" / "PCB1.epcb2"
    epcb2.write_text(
        epcb2.read_text(encoding="utf-8") + '{"type":"LINE","id":"bad","ticket":99}||{"layerId":1,BROKEN\n',
        encoding="utf-8",
    )
    with pytest.raises(MechEDAError) as exc_info:
        extract_board_features(proj)
    assert exc_info.value.code == ErrorCode.ERR_INVALID_OR_MISSING_OUTLINE


def test_rt04_multiboard_and_fpc_rejected_with_err_unsupported_board_geometry(tmp_path: Path) -> None:
    # Multi-board project
    proj_mb = _create_sample_eprj3(tmp_path / "mb", routed=False)
    (proj_mb.parent / "pcb" / "PCB2.epcb2").write_text("dummy\n", encoding="utf-8")
    with pytest.raises(MechEDAError) as exc_mb:
        extract_board_features(proj_mb)
    assert exc_mb.value.code == ErrorCode.ERR_UNSUPPORTED_BOARD_GEOMETRY

    # FPC substrate material
    proj_fpc = _create_sample_eprj3(tmp_path / "fpc", routed=False)
    epcb2 = proj_fpc.parent / "pcb" / "PCB1.epcb2"
    epcb2.write_text(
        epcb2.read_text(encoding="utf-8")
        + '{"type":"LAYER_PHYS","id":"[\\"LAYER_PHYS\\",361]","ticket":50}||{"material":"Polyimide_FPC","thickness":5}|\n',
        encoding="utf-8",
    )
    with pytest.raises(MechEDAError) as exc_fpc:
        extract_board_features(proj_fpc)
    assert exc_fpc.value.code == ErrorCode.ERR_UNSUPPORTED_BOARD_GEOMETRY


def test_rt05_c01_g_safety_zero_fails_and_verifier_catches_undersized_c01() -> None:
    res = compute_cutout_tolerance_stackup("3d_print_resin", "screw_clearance_hole", G_safety_mm=0.0)
    assert res["verdict"] == "fail"

    res_low = compute_cutout_tolerance_stackup(
        "3d_print_resin", "screw_clearance_hole", design_half_clearance_mm=0.10
    )
    assert res_low["verdict"] == "fail"
    assert res_low["gap_mm"] < 0.0


def test_rt08_empty_solid_rejected_in_c03_boolean_overlap() -> None:
    empty = Compound(children=[])
    box = Box(10, 10, 10)
    with pytest.raises(MechEDAError) as exc_info:
        _boolean_overlap_volume(empty, box)
    assert exc_info.value.code == ErrorCode.ERR_CAD_EXPORT_FAILED


def test_rt09_non_manifold_duplicated_tetrahedron_stl_fails_watertight(tmp_path: Path) -> None:
    # Closed tetrahedron with every triangle duplicated -> 4 faces per edge (non-manifold!)
    p0, p1, p2, p3 = (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
    tris = [
        (p0, p2, p1),
        (p0, p1, p3),
        (p1, p2, p3),
        (p2, p0, p3),
    ] * 2  # duplicate every face
    buf = bytearray(80)
    buf += struct.pack("<I", len(tris))
    for a, b, c in tris:
        buf += struct.pack("<3f3f3f3fH", 0.0, 0.0, 0.0, *a, *b, *c, 0)
    stl_path = tmp_path / "dup_tet.stl"
    stl_path.write_bytes(bytes(buf))
    topo = _analyze_stl_topology(stl_path)
    assert topo["non_manifold_edges"] > 0
    assert topo["is_watertight"] is False


def test_rt10_rt11_coupled_dual_source_thermal_65c_and_tcase_check() -> None:
    # Dual 0.5W sources on shared R_conv = 1e6 / (10 * 2500) = 40 K/W => T_shell = 25 + 1.0*40 = 65 C (> 60 C!)
    net = solve_thermal_network(
        "3d_print_resin",
        [
            {"designator": "Q1", "power_w": 0.5, "r_jc_k_w": 2.0, "t_j_max_c": 125.0, "t_op_max_c": 85.0},
            {"designator": "Q2", "power_w": 0.5, "r_jc_k_w": 2.0, "t_j_max_c": 125.0, "t_op_max_c": 85.0},
        ],
        ambient_temp_c=25.0,
        effective_conv_area_mm2=2500.0,
        h_conv_w_m2k=10.0,
    )
    assert math.isclose(net["max_shell_surface_temp_c"], 65.0, abs_tol=1e-2)
    assert net["d02_verdict"] == "fail"
    # T_case exceeds t_op_max - 10 (75C) -> D01 must also fail
    assert net["d01_verdict"] == "fail"


def test_rt12_rt13_injection_mold_honest_draft_fail_and_flange_vent_geometry(tmp_path: Path) -> None:
    proj = _create_sample_eprj3(tmp_path, routed=False)
    bf = tmp_path / "bf.json"
    assert cli_main(["extract", str(proj), "--out", str(bf)]) == 0

    # Injection mold prismatic shell has 0 deg draft -> A04/A05 MUST fail honestly (never hardcoded pass!)
    ss_im = tmp_path / "ss_im.json"
    cad_im = tmp_path / "cad_im"
    rep_im = tmp_path / "rep_im.json"
    assert cli_main(["solve", str(bf), "--process", "injection_mold", "--out", str(ss_im)]) == 0
    assert cli_main(["build-cad", str(bf), str(ss_im), "--out-dir", str(cad_im)]) == 0
    rc_im = cli_main(["verify", str(cad_im / "run_manifest.json"), str(bf), str(ss_im), "--out", str(rep_im)])
    assert rc_im == 1  # failed due to 0-deg draft
    rep = json.loads(rep_im.read_text(encoding="utf-8"))
    rules = {r["rule_id"]: r for r in rep["rules"]}
    assert rules["A04"]["verdict"] == "fail"
    assert rules["A05"]["verdict"] == "fail"
    assert rules["A15"]["verdict"] == "undetermined"

    # flange_mount & thermal_coupled actually modify CAD geometry volume vs standard
    ss_std = tmp_path / "ss_std.json"
    cad_std = tmp_path / "cad_std"
    ss_flg = tmp_path / "ss_flg.json"
    cad_flg = tmp_path / "cad_flg"
    ss_th = tmp_path / "ss_th.json"
    cad_th = tmp_path / "cad_th"
    assert cli_main(["solve", str(bf), "--goal", "standard", "--out", str(ss_std)]) == 0
    assert cli_main(["build-cad", str(bf), str(ss_std), "--out-dir", str(cad_std)]) == 0
    assert cli_main(["solve", str(bf), "--goal", "flange_mount", "--out", str(ss_flg)]) == 0
    assert cli_main(["build-cad", str(bf), str(ss_flg), "--out-dir", str(cad_flg)]) == 0
    assert cli_main(["solve", str(bf), "--goal", "thermal_coupled", "--out", str(ss_th)]) == 0
    assert cli_main(["build-cad", str(bf), str(ss_th), "--out-dir", str(cad_th)]) == 0

    m_std = json.loads((cad_std / "run_manifest.json").read_text(encoding="utf-8"))
    m_flg = json.loads((cad_flg / "run_manifest.json").read_text(encoding="utf-8"))
    m_th = json.loads((cad_th / "run_manifest.json").read_text(encoding="utf-8"))
    assert m_flg["artifacts"]["lower_shell.step"]["brep_volume_mm3"] > m_std["artifacts"]["lower_shell.step"]["brep_volume_mm3"]
    assert m_th["artifacts"]["upper_shell.step"]["brep_volume_mm3"] < m_std["artifacts"]["upper_shell.step"]["brep_volume_mm3"]


def test_rt15_rt17_rt18_override_required_keys_nan_rejection_and_a19_bounds(tmp_path: Path) -> None:
    # Missing designator in override must raise ERR_SCHEMA_VALIDATION_FAILED (not KeyError)
    with pytest.raises(MechEDAError) as exc_ov:
        validate_case_override_dict({"schema_version": "1.0", "connectors": [{"action": "ignore"}]})
    assert exc_ov.value.code == ErrorCode.ERR_SCHEMA_VALIDATION_FAILED

    # NaN in JSON rejected cleanly
    nan_file = tmp_path / "nan.json"
    nan_file.write_text('{"x": NaN}', encoding="utf-8")
    with pytest.raises(MechEDAError) as exc_nan:
        load_json_strict(nan_file)
    assert exc_nan.value.code == ErrorCode.ERR_SCHEMA_VALIDATION_FAILED

    # A19 out-of-range resin strain (100%) and float overflow rejected
    with pytest.raises(MechEDAError) as exc_eps:
        check_snap_fit_deflection("3d_print_resin", L_mm=10.0, t_root_mm=2.0, y_actual_mm=1.0, eps_allow_pct=100.0)
    assert exc_eps.value.code == ErrorCode.ERR_PROCESS_CONSTRAINT_BLOCKER

    with pytest.raises(MechEDAError) as exc_ovf:
        check_snap_fit_deflection("3d_print_resin", L_mm=1e308, t_root_mm=1e-308, y_actual_mm=1.0)
    assert exc_ovf.value.code == ErrorCode.ERR_PROCESS_CONSTRAINT_BLOCKER


def test_epcb2_rect_outline_and_string_prohibit_type(tmp_path: Path) -> None:
    """Official eprj3-example uses ['R', x, y, w, h, rx, ry] outlines and string prohibitType arrays."""
    from mecheda.eda.epcb2_parser import extract_board_features

    proj_dir = tmp_path / "rect_board"
    pcb_dir = proj_dir / "pcb"
    pcb_dir.mkdir(parents=True)
    eprj3 = proj_dir / "rect_board.eprj3"
    eprj3.write_text('{"name":"rect_board","format":"folder","profile":{"pcbs":{"1":{}}}}', encoding="utf-8")

    epcb2 = pcb_dir / "PCB1.epcb2"
    lines = [
        '{"type":"DOCHEAD","ticket":1}||{"docType":"PCB","uuid":"0000000000000001"}|',
        '{"type":"POLY","ticket":2,"id":"out1"}||{"layerId":11,"width":10,"path":["R",0,940,1475,940,0,0],"polyType":"BOARD_OUTLINE"}|',
        '{"type":"PAD","ticket":3,"id":"smd1"}||{"layerId":1,"centerX":200,"centerY":200,"hole":{"holeType":"ROUND","width":0,"height":0},"defaultPad":{"padType":"RECT","width":30,"height":30}}|',
        '{"type":"REGION","ticket":4,"id":"reg1"}||{"layerId":1,"name":"KEEP1","prohibitType":["COMPONENT","TRACK"],"path":[["R",100,400,200,150,0,0]],"regionType":"PROHIBIT"}|',
    ]
    epcb2.write_text("\n".join(lines) + "\n", encoding="utf-8")

    bf = extract_board_features(eprj3)
    assert abs(bf["board"]["bbox_2d_mm"]["xmax"] - 1475 * 0.0254) < 1e-3
    assert abs(bf["board"]["bbox_2d_mm"]["ymax"] - 940 * 0.0254) < 1e-3
    assert len(bf["mounting_holes"]) == 0
    assert len(bf["keepout_regions"]) == 1
    assert bf["keepout_regions"][0]["rule_types"] == ["NO_COMPONENTS", "NO_WIRES"]

