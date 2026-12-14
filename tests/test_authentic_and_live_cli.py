"""P9.3 tests: authentic multi-document .eprj3 projects, --live-cli STEP fusion, and --pcba-step assembly."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from build123d import Align, Box, Compound, Cylinder, Location, export_step

from mecheda.cad.enclosure_builder import build_enclosure_cad
from mecheda.cad.verifier import verify_build_artifacts
from mecheda.eda.epcb2_parser import extract_board_features, parse_epcb2_documents, resolve_epcb2_path
from mecheda.eda.lceda_cli import check_lceda_doctor, format_validate_file
from mecheda.errors import MechEDAError
from mecheda.solver.engine import solve_enclosure
from mecheda.solver.rules import sha256_file

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    ("case_dir", "proj_file", "min_comps", "min_tracks"),
    [
        ("case1_compact_mcu", "compact_mcu.eprj3", 7, 10),
        ("case2_power_thermal", "power_thermal.eprj3", 7, 12),
        ("case3_can_flange", "can_flange.eprj3", 6, 9),
    ],
)
def test_p93_authentic_case_projects_have_complete_multidoc_epcb2(
    case_dir: str,
    proj_file: str,
    min_comps: int,
    min_tracks: int,
) -> None:
    proj = REPO_ROOT / "examples" / case_dir / "project" / proj_file
    proj_meta, epcb2 = resolve_epcb2_path(proj)
    assert proj_meta["format"] == "folder"
    assert proj_meta["pcb_count"] == 1
    assert len(proj_meta["profile"]["boards"]) == 1
    assert len(proj_meta["profile"]["pcbs"]) == 1

    parsed = parse_epcb2_documents(epcb2)
    assert len(parsed["footprints"]) >= min_comps
    assert len(parsed["devices"]) >= min_comps
    # Verify footprints contain real PADs and top silkscreen (layer 3)
    for fp_recs in parsed["footprints"].values():
        assert any(rt == "PAD" for (rt, _) in fp_recs)
        assert any(rt == "POLY" and rec.get("layerId") == 3 for (rt, _), rec in fp_recs.items())

    # Verify PCB main doc has LAYER_PHYS, NET, PAD_NET, STRING silkscreen, and routed LINEs
    pcb = parsed["pcb"]
    assert any(rt == "LAYER_PHYS" for (rt, _) in pcb)
    assert any(rt == "NET" and rid != '["NET",""]' for (rt, rid) in pcb)
    assert any(rt == "PAD_NET" for (rt, _) in pcb)
    assert any(rt == "STRING" and rec.get("layerId") == 3 for (rt, _), rec in pcb.items())

    bf = extract_board_features(proj)
    assert len(bf["components"]) >= min_comps
    assert bf["routing_state"]["is_routed"] is True
    assert bf["routing_state"]["track_count"] >= min_tracks
    assert bf["board"]["thickness_source"] == "pcb_stackup_api"
    assert abs(bf["board"]["thickness_mm"] - 1.6) < 0.01
    # Authentic devices carry explicit Height + LCSC Supplier Part -> zero estimated fallback
    assert all(c["height_source"] == "property" for c in bf["components"])
    assert all(c["lcsc_part"] and c["lcsc_part"].startswith("C") for c in bf["components"])


def test_p93_live_cli_step_height_upgrade_and_pcba_step_assembly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    proj = REPO_ROOT / "examples" / "case1_compact_mcu" / "project" / "compact_mcu.eprj3"
    bf_base = extract_board_features(proj)
    bw = bf_base["board"]["bbox_2d_mm"]["xmax"]
    bh = bf_base["board"]["bbox_2d_mm"]["ymax"]
    bt = bf_base["board"]["thickness_mm"]

    # Build a synthetic "exported PCBA STEP" shifted to an arbitrary world offset (+100, +50, +10)
    # with drilled mounting holes and a component solid over U1 with exact height 2.40 mm
    plate: Any = Box(bw, bh, bt, align=(Align.MIN, Align.MIN, Align.MIN))
    for h in bf_base["mounting_holes"]:
        hx, hy = h["center_mm"]
        hr = h["diameter_mm"] / 2.0
        plate = plate - Cylinder(hr, bt + 2.0).move(Location((hx, hy, bt / 2.0)))

    u1 = next(c for c in bf_base["components"] if c["designator"] == "U1")
    u1_cx, u1_cy = u1["center_mm"]
    u1_solid = Box(6.0, 6.0, 2.40, align=(Align.CENTER, Align.CENTER, Align.MIN)).move(
        Location((u1_cx, u1_cy, bt))
    )
    shifted = Compound(children=[plate, u1_solid]).move(Location((100.0, 50.0, 10.0)))
    exported_step = tmp_path / "exported_pcba.step"
    export_step(shifted, str(exported_step))

    def _fake_export_live(project_path: Path, *, export_step_path: Path | None = None, timeout_s: float = 120.0) -> dict[str, Any]:
        return {
            "pcb_uuid": "fake_pcb",
            "pcb_name": "PCB1",
            "initial_drc_error_count": 0,
            "components": [
                {"designator": "U1", "other_props": {"Height": "1.6mm"}, "model_3d": None},
            ],
            "step_export_path": str(exported_step),
            "lceda_cli_version": "lceda-pro 4.1.126-mock",
        }

    monkeypatch.setattr("mecheda.eda.epcb2_parser.export_live_pcba_data", _fake_export_live)

    bf_live = extract_board_features(proj, live_cli=True, export_step_path=exported_step)
    assert bf_live["source"]["extraction_modes"] == ["epcb2_disk", "cli_api", "step_ocp"]
    assert bf_live["source"]["step_export_path"] == str(exported_step)
    assert bf_live["routing_state"]["initial_drc_error_count"] == 0
    u1_live = next(c for c in bf_live["components"] if c["designator"] == "U1")
    assert u1_live["height_source"] == "step_bbox"
    assert abs(u1_live["height_mm"] - 2.40) < 0.01

    # Also test build-cad --pcba-step alignment into assembly_check.step
    bf_path = tmp_path / "bf_live.json"
    bf_path.write_text(json.dumps(bf_live, indent=2), encoding="utf-8")
    spec = solve_enclosure(bf_live, process="3d_print_resin", goal="standard", source_board_sha256=sha256_file(bf_path))
    ss_path = tmp_path / "ss_live.json"
    ss_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")

    # Build a full-component synthetic STEP matching bf_live so E09 max_comp_z matches too
    all_parts: list[Any] = [plate]
    for c in bf_live["components"]:
        b3 = c["bbox_3d_mm"]
        dx = b3["xmax"] - b3["xmin"]
        dy = b3["ymax"] - b3["ymin"]
        dz = b3["zmax"] - b3["zmin"]
        ccx = (b3["xmin"] + b3["xmax"]) / 2.0
        ccy = (b3["ymin"] + b3["ymax"]) / 2.0
        ccz = (b3["zmin"] + b3["zmax"]) / 2.0
        all_parts.append(Box(dx, dy, dz).move(Location((ccx, ccy, ccz))))
    full_step = tmp_path / "full_pcba_shifted.step"
    export_step(Compound(children=all_parts).move(Location((123.0, -45.0, 7.5))), str(full_step))

    cad_dir = tmp_path / "cad_live"
    manifest = build_enclosure_cad(
        bf_live,
        spec,
        cad_dir,
        board_features_path=bf_path,
        shell_spec_path=ss_path,
        pcba_step_path=full_step,
    )
    assert manifest["inputs"]["pcba_step_source"] == str(full_step.resolve())

    rep = verify_build_artifacts(cad_dir / "run_manifest.json", bf_path, ss_path)
    assert rep["interference_check"]["passed"] is True
    assert rep["interference_check"]["total_interference_volume_mm3"] <= 1e-6
    assert rep["tripartite_consistency"]["passed"] is True
    assert rep["tripartite_consistency"]["max_abs_diff_mm"] <= 0.01
    rules = {r["rule_id"]: r for r in rep["rules"]}
    assert rules["B04"]["verdict"] == "pass"


def test_p941_pcba_step_split_half_cylinder_and_skin_thickness_and_export_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Lock P9.4.1 fixes: lceda-pro 180-deg split hole faces, 51nm mil-rounding skin, 1mil kerf, and export error."""
    from mecheda.eda.lceda_cli import export_live_pcba_data
    from mecheda.errors import ErrorCode

    # 1. Verify export_live_pcba_data raises ERR_CAD_EXPORT_FAILED if --export-step fails in JS
    monkeypatch.setattr("mecheda.eda.lceda_cli.check_lceda_doctor", lambda: {"available": True, "bridge_version": "4.1.126"})
    monkeypatch.setattr(
        "mecheda.eda.lceda_cli._invoke_on_active_pcb",
        lambda *_a, **_kw: {
            "pcb_uuid": "p1",
            "pcb_name": "PCB1",
            "initial_drc_error_count": 0,
            "components": [],
            "step_base64": None,
            "step_error": "mock get3DFile failure",
        },
    )
    with pytest.raises(MechEDAError) as exc_info:
        export_live_pcba_data(
            REPO_ROOT / "examples" / "case1_compact_mcu" / "project" / "compact_mcu.eprj3",
            export_step_path=tmp_path / "missing.step",
        )
    assert exc_info.value.code == ErrorCode.ERR_CAD_EXPORT_FAILED

    # 2. Verify real-like STEP with 1-mil board kerf (0.0253mm), +0.00005mm mil-rounding thickness,
    #    and split half-cylinder hole faces passes BOTH C03 and E09!
    proj = REPO_ROOT / "examples" / "case1_compact_mcu" / "project" / "compact_mcu.eprj3"
    bf = extract_board_features(proj)
    bf_path = tmp_path / "bf.json"
    bf_path.write_text(json.dumps(bf, indent=2), encoding="utf-8")
    spec = solve_enclosure(bf, process="3d_print_resin", goal="compact", source_board_sha256=sha256_file(bf_path))
    ss_path = tmp_path / "ss.json"
    ss_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")

    bw = bf["board"]["bbox_2d_mm"]["xmax"]
    bh = bf["board"]["bbox_2d_mm"]["ymax"]
    bt = bf["board"]["thickness_mm"]
    # Simulate lceda-pro 0.5 mil/side kerf inset & +0.00005 mm mil-rounding thickness
    kerf = 0.0127
    plate: Any = Box(bw - 2 * kerf, bh - 2 * kerf, bt + 0.00005, align=(Align.MIN, Align.MIN, Align.MIN)).move(
        Location((kerf, kerf, 0.0))
    )
    for h in bf["mounting_holes"]:
        hx, hy = h["center_mm"]
        hr = h["diameter_mm"] / 2.0
        # Split each hole into two 180-deg cylindrical half-faces (matching lceda-pro STEP output)
        cut_a = Cylinder(hr, bt + 2.0) & Box(hr * 4, hr * 2, bt + 4.0, align=(Align.CENTER, Align.MIN, Align.CENTER))
        cut_b = Cylinder(hr, bt + 2.0) & Box(hr * 4, hr * 2, bt + 4.0, align=(Align.CENTER, Align.MAX, Align.CENTER))
        plate = plate - cut_a.move(Location((hx, hy, bt / 2.0))) - cut_b.move(Location((hx, hy, bt / 2.0)))

    parts: list[Any] = [plate]
    for c in bf["components"]:
        b3 = c["bbox_3d_mm"]
        dx, dy, dz = b3["xmax"] - b3["xmin"], b3["ymax"] - b3["ymin"], b3["zmax"] - b3["zmin"]
        ccx, ccy = (b3["xmin"] + b3["xmax"]) / 2.0, (b3["ymin"] + b3["ymax"]) / 2.0
        ccz = bt + 0.00005 + dz / 2.0
        parts.append(Box(dx, dy, dz).move(Location((ccx, ccy, ccz))))

    step_p = tmp_path / "lceda_like_pcba.step"
    export_step(Compound(children=parts), str(step_p))

    cad_dir = tmp_path / "cad_ext"
    build_enclosure_cad(bf, spec, cad_dir, board_features_path=bf_path, shell_spec_path=ss_path, pcba_step_path=step_p)
    rep = verify_build_artifacts(cad_dir / "run_manifest.json", bf_path, ss_path)
    assert rep["overall_status"] == "passed"
    assert rep["interference_check"]["passed"] is True
    assert rep["interference_check"]["total_interference_volume_mm3"] <= 1e-6
    assert rep["tripartite_consistency"]["passed"] is True
    pitch_f = next(f for f in rep["tripartite_consistency"]["fields"] if f["field"] == "mounting_hole_pitch")
    assert pitch_f["passed"] is True
    assert pitch_f["max_diff_mm"] <= 0.01


@pytest.mark.live_cli
def test_p93_live_lceda_format_validate_zero_errors() -> None:
    if os.environ.get("MECHEDA_RUN_LIVE_CLI") != "1":
        pytest.skip("Set MECHEDA_RUN_LIVE_CLI=1 to execute live desktop lceda-pro validation")
    try:
        doc = check_lceda_doctor()
        if not doc.get("available"):
            pytest.skip("lceda-pro CLI unavailable")
    except MechEDAError:
        pytest.skip("lceda-pro CLI unavailable in current environment")

    for case_dir in ("case1_compact_mcu", "case2_power_thermal", "case3_can_flange"):
        epcb2 = REPO_ROOT / "examples" / case_dir / "project" / "pcb" / "PCB1.epcb2"
        res = format_validate_file(epcb2, lenient=True)
        assert res["passed"] is True
        assert res["error_count"] == 0
