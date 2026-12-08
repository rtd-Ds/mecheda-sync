"""Golden unit tests for deterministic solver formulas and rule contracts."""

from __future__ import annotations

import math

import pytest

from mecheda.errors import ErrorCode, MechEDAError
from mecheda.solver.formulas import (
    audit_unit_consistency,
    check_snap_fit_deflection,
    check_thermal_derating,
    check_thermal_pad_compression,
    check_trace_ampacity_ipc2152,
    compute_conduction_thermal_resistance,
    compute_cutout_tolerance_stackup,
    solve_thermal_network,
)
from mecheda.solver.rules import validate_case_override_dict


def test_c01_golden_screw_clearance_hole_delta_float_outside_rss() -> None:
    # Default M3 + 3d_print_resin: G_safety=0.20, delta_float=0.125, delta_cutout=0.20, smt=0.10, conn=0.10
    res = compute_cutout_tolerance_stackup("3d_print_resin", "screw_clearance_hole")
    assert math.isclose(res["G0_wc_mm"], 0.725, abs_tol=1e-6)
    expected_rss = 0.20 + 0.125 + math.sqrt(0.20**2 + 0.10**2 + 0.10**2)
    assert math.isclose(res["G0_rss_mm"], expected_rss, abs_tol=1e-6)
    assert "delta_float" in res["deterministic_terms_mm"]
    assert "delta_float" not in res["rss_terms_mm"]

    # Golden benchmark with G_safety=0.40 (WC=0.925, RSS=0.770)
    res_hi = compute_cutout_tolerance_stackup(
        "3d_print_resin",
        "screw_clearance_hole",
        G_safety_mm=0.40,
    )
    assert math.isclose(res_hi["G0_wc_mm"], 0.925, abs_tol=1e-6)
    assert math.isclose(res_hi["G0_rss_mm"], 0.769949, abs_tol=1e-3)


def test_c01_locating_pin_and_board_edge_slot_mutually_exclusive() -> None:
    pin = compute_cutout_tolerance_stackup("3d_print_resin", "locating_pin")
    assert "delta_float" not in pin["deterministic_terms_mm"]
    assert "delta_pin" in pin["rss_terms_mm"]
    assert math.isclose(pin["G0_wc_mm"], 0.20 + 0.20 + 0.08 + 0.10 + 0.10, abs_tol=1e-6)

    slot = compute_cutout_tolerance_stackup("3d_print_nylon", "board_edge_slot")
    assert "delta_float" not in slot["deterministic_terms_mm"]
    assert "delta_pin" not in slot["rss_terms_mm"]
    assert "delta_pcb_outline" in slot["rss_terms_mm"]
    assert math.isclose(slot["G0_wc_mm"], 0.20 + 0.15 + 0.30 + 0.10 + 0.10, abs_tol=1e-6)


def test_a19_golden_resin_snap_fit_deflection_and_boundary() -> None:
    # Golden value: resin eps=1.0%, L=10, t_root=2.0, k=0.67 => y_allow = 0.335 mm
    res_pass = check_snap_fit_deflection("3d_print_resin", L_mm=10.0, t_root_mm=2.0, y_actual_mm=0.335)
    assert math.isclose(res_pass["y_allow_mm"], 0.335, abs_tol=1e-6)
    assert res_pass["verdict"] == "pass"
    assert res_pass["severity"] == "blocker"
    assert res_pass["warning"] is not None

    # Exceeding y_allow returns verdict='fail' (not exception)
    res_fail = check_snap_fit_deflection("3d_print_resin", L_mm=10.0, t_root_mm=2.0, y_actual_mm=0.350)
    assert res_fail["verdict"] == "fail"
    assert res_fail["margin_mm"] < 0.0

    # CNC aluminum forbids snap-fits
    res_cnc = check_snap_fit_deflection("cnc_alu", L_mm=10.0, t_root_mm=2.0, y_actual_mm=0.1)
    assert res_cnc["verdict"] == "fail"
    assert res_cnc["severity"] == "blocker"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"L_mm": 0.0, "t_root_mm": 2.0, "y_actual_mm": 0.2},
        {"L_mm": 10.0, "t_root_mm": -1.0, "y_actual_mm": 0.2},
        {"L_mm": 10.0, "t_root_mm": 2.0, "y_actual_mm": -0.01},
        {"L_mm": float("nan"), "t_root_mm": 2.0, "y_actual_mm": 0.2},
        {"L_mm": 10.0, "t_root_mm": 2.0, "y_actual_mm": 0.2, "k_section": 0.50},
    ],
)
def test_a19_illegal_inputs_raise_blocker_error(kwargs: dict[str, float]) -> None:
    with pytest.raises(MechEDAError) as exc_info:
        check_snap_fit_deflection("3d_print_resin", **kwargs)
    assert exc_info.value.code == ErrorCode.ERR_PROCESS_CONSTRAINT_BLOCKER


def test_d01_d02_d03_thermal_si_unit_conversion_and_pad_compression() -> None:
    # 2.0 mm thick resin (k=0.20 W/mK) over 100 mm^2 => (1000*2)/(0.20*100) = 100.0 K/W
    r_cond = compute_conduction_thermal_resistance(2.0, 100.0, 0.20)
    assert math.isclose(r_cond, 100.0, abs_tol=1e-9)

    pad_ok = check_thermal_pad_compression(t_free_mm=1.5, t_compressed_mm=1.125)
    assert pad_ok["verdict"] == "pass"
    assert math.isclose(pad_ok["pad_compression_pct"], 25.0, abs_tol=1e-6)

    pad_low = check_thermal_pad_compression(t_free_mm=1.5, t_compressed_mm=1.40)
    assert pad_low["verdict"] == "fail"

    pad_crush = check_thermal_pad_compression(t_free_mm=1.5, t_compressed_mm=0.0)
    assert pad_crush["verdict"] == "fail"
    assert pad_crush["severity"] == "blocker"

    net = solve_thermal_network(
        "cnc_alu",
        [{"designator": "Q1", "power_w": 2.0, "r_jc_k_w": 2.5, "t_j_max_c": 150.0, "t_op_max_c": 105.0, "package_top_area_mm2": 100.0}],
        ambient_temp_c=25.0,
        shell_thickness_mm=1.5,
        effective_conv_area_mm2=10000.0,
    )
    assert net["d01_verdict"] == "pass"
    assert net["d02_verdict"] == "pass"
    assert net["sources"][0]["t_junction_est_c"] > 25.0


def test_e02_e06_e07_and_override_whitelist() -> None:
    e02 = check_thermal_derating(t_j_est_c=85.0, t_j_max_c=125.0, power_actual_w=1.5, power_rated_w=2.0)
    assert e02["verdict"] == "pass"
    assert math.isclose(e02["temp_margin_c"], 40.0, abs_tol=1e-6)
    assert math.isclose(e02["power_derating_pct"], 75.0, abs_tol=1e-6)

    e06 = check_trace_ampacity_ipc2152(width_mm=2.0, copper_oz=1.0, current_actual_a=2.0, is_external=True)
    assert e06["verdict"] == "pass"
    assert e06["i_max_a"] > 2.3

    e07_ok = audit_unit_consistency({"units": {"length": "mm"}, "board": {"thickness_mm": 1.6}})
    assert e07_ok["verdict"] == "pass"
    e07_bad = audit_unit_consistency({"units": {"length": "mm"}, "bad_mil": 100})
    assert e07_bad["verdict"] == "fail"

    with pytest.raises(MechEDAError) as exc_info:
        validate_case_override_dict({"schema_version": "1.0", "unknown_field": 123})
    assert exc_info.value.code == ErrorCode.ERR_SCHEMA_VALIDATION_FAILED
