"""Automated error & warning interception corpus tests (14 cases covering all 8 ERR_* + 2 WARN_*)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from mecheda.cli import main as cli_main
from mecheda.eda.lceda_cli import check_lceda_doctor
from mecheda.errors import ErrorCode, MechEDAError
from mecheda.solver.formulas import check_snap_fit_deflection

REPO_ROOT = Path(__file__).resolve().parent.parent
CORPUS_PATH = REPO_ROOT / "tests" / "corpus" / "illegal.json"
CORPUS = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
BASELINE_EPRJ3 = REPO_ROOT / CORPUS["baseline_case"]


def _copy_baseline(tmp_path: Path, name: str) -> tuple[Path, Path]:
    dest_dir = tmp_path / name
    shutil.copytree(BASELINE_EPRJ3.parent, dest_dir)
    eprj3 = dest_dir / BASELINE_EPRJ3.name
    epcb2 = dest_dir / "pcb" / "PCB1.epcb2"
    return eprj3, epcb2


def _append_epcb2_record(epcb2: Path, record_line: str) -> None:
    raw = epcb2.read_text(encoding="utf-8").rstrip("\r\n")
    if not raw.endswith("|"):
        raw += "|"
    epcb2.write_text(raw + "\n" + record_line.rstrip("|\r\n"), encoding="utf-8", newline="\n")


@pytest.mark.parametrize("case", CORPUS["cases"], ids=[c["id"] for c in CORPUS["cases"]])
def test_interception_corpus(
    case: dict[str, Any],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mutation = case["mutation"]
    expected_code = case["expected_code"]
    expected_exit = case["expected_exit_code"]

    if mutation == "delete_outline":
        eprj3, epcb2 = _copy_baseline(tmp_path, mutation)
        lines = [ln for ln in epcb2.read_text(encoding="utf-8").splitlines() if '"layerId":11' not in ln]
        epcb2.write_text("\n".join(lines) + "\n", encoding="utf-8")
        rc = cli_main(["extract", str(eprj3), "--out", str(tmp_path / "bf.json"), "--json"])
        err = json.loads(capsys.readouterr().err)
        assert rc == expected_exit
        assert err["code"] == expected_code
        return

    if mutation == "corrupt_epcb2_line":
        eprj3, epcb2 = _copy_baseline(tmp_path, mutation)
        epcb2.write_text(epcb2.read_text(encoding="utf-8") + '{"type":"COMPONENT"||BROKEN_JSON\n', encoding="utf-8")
        rc = cli_main(["extract", str(eprj3), "--out", str(tmp_path / "bf.json"), "--json"])
        err = json.loads(capsys.readouterr().err)
        assert rc == expected_exit
        assert err["code"] == expected_code
        return

    if mutation == "fpc_substrate":
        eprj3, epcb2 = _copy_baseline(tmp_path, mutation)
        _append_epcb2_record(
            epcb2,
            '{"type":"LAYER_PHYS","id":"[\\"LAYER_PHYS\\",361]","ticket":9999}||{"material":"Polyimide_FPC","thickness":5}',
        )
        rc = cli_main(["extract", str(eprj3), "--out", str(tmp_path / "bf.json"), "--json"])
        err = json.loads(capsys.readouterr().err)
        assert rc == expected_exit
        assert err["code"] == expected_code
        return

    if mutation == "angled_polygon_outline":
        eprj3, epcb2 = _copy_baseline(tmp_path, mutation)
        lines = [ln for ln in epcb2.read_text(encoding="utf-8").splitlines() if '"polyType":"BOARD_OUTLINE"' not in ln]
        epcb2.write_text("\n".join(lines), encoding="utf-8", newline="\n")
        # 5-sided pentagon with angled edges appended to PCB main document
        _append_epcb2_record(
            epcb2,
            '{"type":"POLY","id":"outline_angled","ticket":9999}||{"layerId":11,"width":10,"path":[0,0,"L",1500,0,2000,700,1000,1400,0,1000,0,0],"polyType":"BOARD_OUTLINE"}',
        )
        rc = cli_main(["extract", str(eprj3), "--out", str(tmp_path / "bf.json"), "--json"])
        err = json.loads(capsys.readouterr().err)
        assert rc == expected_exit
        assert err["code"] == expected_code
        return

    if mutation == "multi_board_panel":
        eprj3, epcb2 = _copy_baseline(tmp_path, mutation)
        (epcb2.parent / "PCB2.epcb2").write_text(epcb2.read_text(encoding="utf-8"), encoding="utf-8")
        rc = cli_main(["extract", str(eprj3), "--out", str(tmp_path / "bf.json"), "--json"])
        err = json.loads(capsys.readouterr().err)
        assert rc == expected_exit
        assert err["code"] == expected_code
        return

    if mutation == "routed_level2_without_ripup":
        eprj3, _ = _copy_baseline(tmp_path, mutation)
        bf = tmp_path / "bf.json"
        ss = tmp_path / "ss.json"
        assert cli_main(["extract", str(eprj3), "--out", str(bf)]) == 0
        assert cli_main(["solve", str(bf), "--out", str(ss)]) == 0
        capsys.readouterr()
        rc = cli_main(
            [
                "writeback",
                str(eprj3),
                str(ss),
                "--level",
                "2",
                "--moves",
                '[{"designator":"J1","dx_mm":1.0,"dy_mm":0.0}]',
                "--skip-cli-verify",
                "--json",
            ]
        )
        err = json.loads(capsys.readouterr().err)
        assert rc == expected_exit
        assert err["code"] == expected_code
        return

    if mutation == "resin_snapfit_out_of_bounds":
        with pytest.raises(MechEDAError) as exc_info:
            check_snap_fit_deflection(
                process="3d_print_resin",
                L_mm=10.0,
                t_root_mm=1.5,
                y_actual_mm=1.0,
                eps_allow_pct=4.0,
            )
        assert exc_info.value.code == ErrorCode(expected_code)
        assert exc_info.value.exit_code == expected_exit
        return

    if mutation == "invalid_lceda_cli_path":
        monkeypatch.setattr("mecheda.eda.lceda_cli.find_lceda_executable", lambda: None)
        with pytest.raises(MechEDAError) as exc_info:
            check_lceda_doctor()
        assert exc_info.value.code == ErrorCode(expected_code)
        assert exc_info.value.exit_code == expected_exit
        assert exc_info.value.retryable is True
        return

    if mutation == "unknown_override_key":
        eprj3, _ = _copy_baseline(tmp_path, mutation)
        ov = tmp_path / "bad_override.yaml"
        ov.write_text('schema_version: "1.0"\nmade_up_param: 42\n', encoding="utf-8")
        rc = cli_main(["extract", str(eprj3), "--override", str(ov), "--out", str(tmp_path / "bf.json"), "--json"])
        err = json.loads(capsys.readouterr().err)
        assert rc == expected_exit
        assert err["code"] == expected_code
        return

    if mutation == "tamper_shell_spec_after_cad":
        eprj3, _ = _copy_baseline(tmp_path, mutation)
        bf = tmp_path / "bf.json"
        ss = tmp_path / "ss.json"
        cad = tmp_path / "cad"
        rep = tmp_path / "rep.json"
        assert cli_main(["extract", str(eprj3), "--out", str(bf)]) == 0
        assert cli_main(["solve", str(bf), "--out", str(ss)]) == 0
        assert cli_main(["build-cad", str(bf), str(ss), "--out-dir", str(cad)]) == 0
        data = json.loads(ss.read_text(encoding="utf-8"))
        data["clearances_mm"]["top_z_mm"] = 1.99
        ss.write_text(json.dumps(data), encoding="utf-8")
        capsys.readouterr()
        rc = cli_main(["verify", str(cad / "run_manifest.json"), str(bf), str(ss), "--out", str(rep), "--json"])
        err = json.loads(capsys.readouterr().err)
        assert rc == expected_exit
        assert err["code"] == expected_code
        return

    if mutation == "tall_component_compact_infeasible":
        eprj3, epcb2 = _copy_baseline(tmp_path, mutation)
        txt = (
            epcb2.read_text(encoding="utf-8")
            .replace('"Height":"1.60mm"', '"Height":"60.0mm"')
            .replace('"Height - Seated (Max)":"1.60mm"', '"Height - Seated (Max)":"60.0mm"')
        )
        epcb2.write_text(txt, encoding="utf-8")
        bf = tmp_path / "bf.json"
        ss = tmp_path / "ss.json"
        assert cli_main(["extract", str(eprj3), "--out", str(bf)]) == 0
        capsys.readouterr()
        rc = cli_main(["solve", str(bf), "--goal", "compact", "--out", str(ss), "--json"])
        err = json.loads(capsys.readouterr().err)
        assert rc == expected_exit
        assert err["code"] == expected_code
        return

    if mutation == "cad_export_path_is_file":
        eprj3, _ = _copy_baseline(tmp_path, mutation)
        bf = tmp_path / "bf.json"
        ss = tmp_path / "ss.json"
        blocking_file = tmp_path / "not_a_dir"
        blocking_file.write_text("occupied", encoding="utf-8")
        assert cli_main(["extract", str(eprj3), "--out", str(bf)]) == 0
        assert cli_main(["solve", str(bf), "--out", str(ss)]) == 0
        capsys.readouterr()
        rc = cli_main(["build-cad", str(bf), str(ss), "--out-dir", str(blocking_file), "--json"])
        err = json.loads(capsys.readouterr().err)
        assert rc == expected_exit
        assert err["code"] == expected_code
        return

    if mutation == "missing_component_height":
        eprj3, epcb2 = _copy_baseline(tmp_path, mutation)
        txt = (
            epcb2.read_text(encoding="utf-8")
            .replace('"Height":"1.60mm",', "")
            .replace('"Height - Seated (Max)":"1.60mm",', "")
            .replace("-H1.60", "")
        )
        epcb2.write_text(txt, encoding="utf-8")
        bf = tmp_path / "bf.json"
        ss = tmp_path / "ss.json"
        cad = tmp_path / "cad"
        rep = tmp_path / "rep.json"
        assert cli_main(["extract", str(eprj3), "--out", str(bf)]) == 0
        bf_data = json.loads(bf.read_text(encoding="utf-8"))
        assert any(w["code"] == expected_code for w in bf_data["extraction_warnings"])
        assert cli_main(["solve", str(bf), "--out", str(ss)]) == 0
        assert cli_main(["build-cad", str(bf), str(ss), "--out-dir", str(cad)]) == 0
        assert cli_main(["verify", str(cad / "run_manifest.json"), str(bf), str(ss), "--out", str(rep)]) == 0
        rep_data = json.loads(rep.read_text(encoding="utf-8"))
        assert rep_data["overall_status"] == "passed_with_warnings"
        return

    if mutation == "interior_connector_ambiguous":
        eprj3, epcb2 = _copy_baseline(tmp_path, mutation)
        # Add an interior header J9 far from all 4 board edges
        interior = '{"type":"COMPONENT","id":"c_j9","ticket":9999}||{"layerId":1,"x":1023.62,"y":500.00,"angle":0,"attrs":{"Designator":"J9","Name":"HDR-2X5-P2.54","FootprintName":"HDR-TH_10P-P2.54","Height":"8.5mm"}}'
        _append_epcb2_record(epcb2, interior)
        bf = tmp_path / "bf.json"
        rc = cli_main(["extract", str(eprj3), "--out", str(bf)])
        assert rc == expected_exit
        bf_data = json.loads(bf.read_text(encoding="utf-8"))
        assert any(w["code"] == expected_code for w in bf_data["extraction_warnings"])
        return

    pytest.fail(f"Unhandled corpus mutation: {mutation}")
