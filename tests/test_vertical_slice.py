"""End-to-end vertical slice integration tests (extract -> solve -> build-cad -> verify -> writeback)."""

from __future__ import annotations

import json
from pathlib import Path

from build123d import Box, Compound, Location, export_stl

from mecheda.cad.verifier import _analyze_stl_topology
from mecheda.cli import main as cli_main


def _create_sample_eprj3(tmp_path: Path, *, routed: bool = True, comp_height_mm: float = 3.5) -> Path:
    proj_dir = tmp_path / "mini_board"
    pcb_dir = proj_dir / "pcb"
    pcb_dir.mkdir(parents=True, exist_ok=True)

    eprj3_path = proj_dir / "mini_board.eprj3"
    eprj3_path.write_text(
        json.dumps({"format": "folder", "profile": {"pcbs": {"pcb_uuid_1": "PCB1"}}}),
        encoding="utf-8",
    )

    # 60 mm x 40 mm board in mil
    w_mil = 60.0 / 0.0254
    h_mil = 40.0 / 0.0254
    lines = [
        '{"type":"DOCHEAD","id":"PCB1","ticket":1}||{"docType":"PCB","uuid":"pcb_uuid_1"}|',
        '{"type":"D3_ATTRIBUTE","id":"d3","ticket":2}||{"substrateHeight":1.6}|',
        f'{{"type":"POLY","id":"outline1","ticket":3}}||{{"layerId":11,"width":10,"path":[0,0,"L",{w_mil:.2f},0,{w_mil:.2f},{h_mil:.2f},0,{h_mil:.2f},0,0]}}|',
    ]
    # 4 corner M3 mounting holes (3.2 mm = 125.98 mil) at 5 mm inset
    inset = 5.0 / 0.0254
    dia_mil = 3.2 / 0.0254
    for idx, (hx, hy) in enumerate(
        [
            (inset, inset),
            (w_mil - inset, inset),
            (w_mil - inset, h_mil - inset),
            (inset, h_mil - inset),
        ],
        start=1,
    ):
        lines.append(
            f'{{"type":"PAD","id":"mh{idx}","ticket":{10+idx}}}||{{"centerX":{hx:.2f},"centerY":{hy:.2f},"hole":{{"holeType":"ROUND","width":{dia_mil:.2f},"height":{dia_mil:.2f}}},"plated":false}}|'
        )

    # Center MCU U1 with explicit property height
    lines.append(
        f'{{"type":"COMPONENT","id":"c_u1","ticket":20}}||{{"layerId":1,"x":{w_mil/2:.2f},"y":{h_mil/2:.2f},"angle":0,"attrs":{{"Designator":"U1","Name":"STM32","Height":"{comp_height_mm}mm"}}}}|'
    )
    # West-edge USB-C connector J1 (at x=1.5mm, y=20.0mm) with explicit height 3.2 mm
    lines.append(
        f'{{"type":"COMPONENT","id":"c_j1","ticket":21}}||{{"layerId":1,"x":{1.5/0.0254:.2f},"y":{h_mil/2:.2f},"angle":0,"attrs":{{"Designator":"J1","Name":"TYPE-C-16P","Height":"3.2mm"}}}}|'
    )
    # Interior status LED1 & diode D1 (SMA package) — must NOT trigger false WARN_AMBIGUOUS_CONNECTOR
    lines.append(
        f'{{"type":"COMPONENT","id":"c_led1","ticket":22}}||{{"layerId":1,"x":{w_mil*0.4:.2f},"y":{h_mil*0.4:.2f},"angle":90,"attrs":{{"Designator":"LED1","Name":"LED_GREEN","Height":"1.0mm"}}}}|'
    )
    lines.append(
        f'{{"type":"COMPONENT","id":"c_d1","ticket":23}}||{{"layerId":1,"x":{w_mil*0.6:.2f},"y":{h_mil*0.6:.2f},"angle":180,"attrs":{{"Designator":"D1","Name":"SS34","FootprintName":"SMA_L4.3-W2.7","Height":"2.2mm"}}}}|'
    )
    if routed:
        lines.append(
            '{"type":"LINE","id":"t1","ticket":30}||{"layerId":1,"startX":500,"startY":500,"endX":1000,"endY":500}|'
        )

    (pcb_dir / "PCB1.epcb2").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return eprj3_path


def test_full_vertical_slice_29_rules_and_tamper_guards(tmp_path: Path) -> None:
    proj = _create_sample_eprj3(tmp_path, routed=True)
    out = tmp_path / "run"
    bf_path = out / "board_features.json"
    ss_path = out / "shell_spec.json"
    cad_dir = out / "cad"
    rep_path = out / "rule_check_report.json"

    assert cli_main(["extract", str(proj), "--out", str(bf_path), "--json"]) == 0
    assert cli_main(["solve", str(bf_path), "--process", "3d_print_resin", "--out", str(ss_path), "--json"]) == 0
    assert cli_main(["build-cad", str(bf_path), str(ss_path), "--out-dir", str(cad_dir), "--json"]) == 0
    assert (
        cli_main(
            [
                "verify",
                str(cad_dir / "run_manifest.json"),
                str(bf_path),
                str(ss_path),
                "--out",
                str(rep_path),
                "--json",
            ]
        )
        == 0
    )

    report = json.loads(rep_path.read_text(encoding="utf-8"))
    assert report["overall_status"] == "passed"
    assert report["summary"]["total_rules"] == 29
    assert report["summary"]["failed"] == 0
    assert report["interference_check"]["passed"] is True
    assert report["interference_check"]["total_interference_volume_mm3"] <= 1e-6
    assert report["tripartite_consistency"]["passed"] is True

    # STL topological watertightness + single connected component check
    for stl_name in ("upper_shell.stl", "lower_shell.stl"):
        topo = _analyze_stl_topology(cad_dir / stl_name)
        assert topo["connected_solids"] == 1
        assert topo["is_watertight"] is True

    # Level 2 on routed PCB without --allow-ripup -> ERR_ROUTED_BOARD_UNSAFE_MOVE (exit 12)
    assert cli_main(["writeback", str(proj), str(ss_path), "--level", "2", "--skip-cli-verify", "--json"]) == 12

    # Level 1 writeback succeeds and creates .bak backups
    assert cli_main(["writeback", str(proj), str(ss_path), "--level", "1", "--skip-cli-verify", "--json"]) == 0
    assert proj.with_suffix(".eprj3.bak").exists()
    assert (proj.parent / "pcb" / "PCB1.epcb2.bak").exists()

    # Tampering with shell_spec.json breaks SHA-256 lineage in verify -> exit 15
    tampered = json.loads(ss_path.read_text(encoding="utf-8"))
    tampered["clearances_mm"]["top_z_mm"] = 1.25
    ss_path.write_text(json.dumps(tampered), encoding="utf-8")
    rc_tamper = cli_main(
        [
            "verify",
            str(cad_dir / "run_manifest.json"),
            str(bf_path),
            str(ss_path),
            "--out",
            str(rep_path),
            "--json",
        ]
    )
    assert rc_tamper == 15


def test_stl_topology_catches_multi_solid_stl(tmp_path: Path) -> None:
    two_boxes = Compound(children=[Box(5, 5, 5), Box(5, 5, 5).move(Location((20, 0, 0)))])
    bad_stl = tmp_path / "two_solids.stl"
    export_stl(two_boxes, str(bad_stl))
    topo = _analyze_stl_topology(bad_stl)
    assert topo["connected_solids"] == 2
    assert topo["is_watertight"] is True


def test_compact_20pct_feasible_vs_infeasible(tmp_path: Path) -> None:
    # Thin 2.0mm component height -> compact easily achieves >= 20% volume reduction
    p_thin = _create_sample_eprj3(tmp_path / "thin", routed=False, comp_height_mm=2.0)
    bf_thin = tmp_path / "thin_bf.json"
    ss_std = tmp_path / "thin_std.json"
    ss_cmp = tmp_path / "thin_cmp.json"
    assert cli_main(["extract", str(p_thin), "--out", str(bf_thin)]) == 0
    assert cli_main(["solve", str(bf_thin), "--goal", "standard", "--out", str(ss_std)]) == 0
    assert cli_main(["solve", str(bf_thin), "--goal", "compact", "--out", str(ss_cmp)]) == 0
    v_std = json.loads(ss_std.read_text(encoding="utf-8"))["enclosure"]["outer_volume_mm3"]
    v_cmp = json.loads(ss_cmp.read_text(encoding="utf-8"))["enclosure"]["outer_volume_mm3"]
    assert (v_std - v_cmp) / v_std >= 0.20

    # Giant 60.0mm tall fixed component -> -20% conflicts with A02/C04 -> ERR_NO_FEASIBLE_SOLUTION (exit 16)
    p_tall = _create_sample_eprj3(tmp_path / "tall", routed=False, comp_height_mm=60.0)
    bf_tall = tmp_path / "tall_bf.json"
    ss_tall = tmp_path / "tall_cmp.json"
    assert cli_main(["extract", str(p_tall), "--out", str(bf_tall)]) == 0
    assert cli_main(["solve", str(bf_tall), "--goal", "compact", "--out", str(ss_tall), "--json"]) == 16
