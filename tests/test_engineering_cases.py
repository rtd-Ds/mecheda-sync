"""Reproducible golden regression tests for the three P7 engineering cases."""

from __future__ import annotations

from pathlib import Path

from mecheda.runner import run_engineering_case

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_case1_compact_mcu_achieves_20pct_reduction_and_zero_interference(tmp_path: Path) -> None:
    summary = run_engineering_case(
        REPO_ROOT / "examples" / "case1_compact_mcu" / "case.yaml",
        tmp_path / "case1",
        skip_cli_verify=True,
    )
    assert summary["overall_status"] == "passed"
    assert summary["interference_volume_mm3"] <= 1e-6
    assert summary["e09_max_diff_mm"] <= 0.01
    assert summary["rules_summary"]["failed"] == 0
    assert summary["baseline_volume_delta_pct"] is not None
    assert summary["baseline_volume_delta_pct"] <= -20.0
    assert (tmp_path / "case1" / "report.md").exists()
    assert (tmp_path / "case1" / "cad" / "upper_shell.stl").exists()
    assert (tmp_path / "case1" / "cad" / "lower_shell.stl").exists()
    assert (tmp_path / "case1" / "cad" / "assembly_check.step").exists()


def test_case2_power_thermal_cnc_alu_coupled_network_passes(tmp_path: Path) -> None:
    summary = run_engineering_case(
        REPO_ROOT / "examples" / "case2_power_thermal" / "case.yaml",
        tmp_path / "case2",
        skip_cli_verify=True,
    )
    assert summary["overall_status"] == "passed"
    assert summary["process"] == "cnc_alu"
    assert summary["goal"] == "thermal_coupled"
    assert summary["interference_volume_mm3"] <= 1e-6
    assert summary["e09_max_diff_mm"] <= 0.01
    assert summary["rules_summary"]["failed"] == 0
    assert summary["thermal_case_temp_c"] is not None
    assert summary["thermal_case_temp_c"] <= 55.0
    assert summary["thermal_max_tj_c"] is not None
    assert summary["thermal_max_tj_c"] <= 110.0
    assert (tmp_path / "case2" / "cad" / "upper_shell.step").exists()
    assert (tmp_path / "case2" / "cad" / "lower_shell.step").exists()


def test_case3_can_flange_nylon_and_level2_writeback_passes(tmp_path: Path) -> None:
    summary = run_engineering_case(
        REPO_ROOT / "examples" / "case3_can_flange" / "case.yaml",
        tmp_path / "case3",
        skip_cli_verify=True,
    )
    assert summary["overall_status"] == "passed"
    assert summary["process"] == "3d_print_nylon"
    assert summary["goal"] == "flange_mount"
    assert summary["interference_volume_mm3"] <= 1e-6
    assert summary["e09_max_diff_mm"] <= 0.01
    assert summary["rules_summary"]["failed"] == 0
    assert summary["writeback_status"] in {"committed", "committed_unverified"}
    assert (tmp_path / "case3" / "project_work" / "can_flange.eprj3.bak").exists()
    assert (tmp_path / "case3" / "project_work" / "pcb" / "PCB1.epcb2.bak").exists()
