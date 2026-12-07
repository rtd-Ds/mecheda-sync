"""End-to-end vertical slice integration tests (extract -> solve -> build-cad -> verify -> writeback)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mecheda.cli import main as cli_main
from mecheda.errors import ErrorCode


def _create_sample_eprj3(tmp_path: Path, *, routed: bool = True) -> Path:
    proj_dir = tmp_path / "mini_board"
    pcb_dir = proj_dir / "pcb"
    pcb_dir.mkdir(parents=True)

    eprj3_path = proj_dir / "mini_board.eprj3"
    eprj3_path.write_text(
        json.dumps({"format": "folder", "profile": {"pcbs": {"pcb_uuid_1": "PCB1"}}}),
        encoding="utf-8",
    )

    # 60 mm x 40 mm board in mil: 2362.2047 x 1574.8031 mil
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
            f'{{"type":"PAD","id":"mh{idx}","ticket":{10+idx}}}||{{"x":{hx:.2f},"y":{hy:.2f},"hole":["ROUND",{dia_mil:.2f}],"plated":0}}|'
        )

    # Center MCU U1 with explicit property height 3.5 mm
    lines.append(
        f'{{"type":"COMPONENT","id":"c_u1","ticket":20}}||{{"layerId":1,"x":{w_mil/2:.2f},"y":{h_mil/2:.2f},"rotation":0,"attrs":{{"Designator":"U1","Name":"STM32","Height":"3.5mm"}}}}|'
    )
    # West-edge USB-C connector J1 (at x=2.0mm, y=20.0mm) with explicit height 3.2 mm
    lines.append(
        f'{{"type":"COMPONENT","id":"c_j1","ticket":21}}||{{"layerId":1,"x":{2.0/0.0254:.2f},"y":{h_mil/2:.2f},"rotation":0,"attrs":{{"Designator":"J1","Name":"TYPE-C-16P","Height":"3.2mm"}}}}|'
    )
    if routed:
        lines.append(
            '{"type":"TRACK","id":"t1","ticket":30}||{"layerId":1,"startX":500,"startY":500,"endX":1000,"endY":500}|'
        )

    (pcb_dir / "PCB1.epcb2").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return eprj3_path


def test_full_vertical_slice_offline_and_level2_guard(tmp_path: Path) -> None:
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
    assert report["interference_check"]["passed"] is True
    assert report["interference_check"]["total_interference_volume_mm3"] <= 1e-6
    assert report["tripartite_consistency"]["passed"] is True
    assert (cad_dir / "upper_shell.stl").exists()
    assert (cad_dir / "lower_shell.stl").exists()
    assert (cad_dir / "assembly_check.step").exists()

    # Level 2 on routed PCB without --allow-ripup MUST fail with ERR_ROUTED_BOARD_UNSAFE_MOVE (exit 12)
    rc_l2 = cli_main(["writeback", str(proj), str(ss_path), "--level", "2", "--skip-cli-verify", "--json"])
    assert rc_l2 == 12

    # Level 1 writeback succeeds and creates .bak backups
    rc_l1 = cli_main(["writeback", str(proj), str(ss_path), "--level", "1", "--skip-cli-verify", "--json"])
    assert rc_l1 == 0
    assert proj.with_suffix(".eprj3.bak").exists()
    assert (proj.parent / "pcb" / "PCB1.epcb2.bak").exists()
    assert "MECHEDA_L1_ENVELOPE" in (proj.parent / "pcb" / "PCB1.epcb2").read_text(encoding="utf-8")
