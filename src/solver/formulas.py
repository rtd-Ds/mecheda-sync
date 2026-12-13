"""Deterministic engineering formulas for MechEDA-Sync (Zero-Hallucination Core).

Single source of truth:
- docs/01_interfaces_and_rules.md (v1.4)
- docs/constraints_v1.json (v1.0.0)
"""

from __future__ import annotations

import math
from typing import Any

from mecheda.errors import ErrorCode, MechEDAError
from mecheda.solver.rules import load_constraints

FLOAT_ABS_TOL_MM = 1e-9


def _require_finite(name: str, value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError(f"Parameter '{name}' must be a finite number, got {value!r}.")
    return float(value)


def _require_positive(name: str, value: float) -> float:
    v = _require_finite(name, value)
    if v <= 0.0:
        raise ValueError(f"Parameter '{name}' must be > 0, got {v}.")
    return v


def _require_non_negative(name: str, value: float) -> float:
    v = _require_finite(name, value)
    if v < 0.0:
        raise ValueError(f"Parameter '{name}' must be >= 0, got {v}.")
    return v


def compute_cutout_tolerance_stackup(
    process: str,
    datum_mode: str = "screw_clearance_hole",
    *,
    G_safety_mm: float | None = None,
    delta_float_mm: float | None = None,
    delta_pin_mm: float | None = None,
    delta_pcb_outline_mm: float | None = None,
    delta_cutout_mm: float | None = None,
    delta_smt_mm: float | None = None,
    delta_conn_mm: float | None = None,
    compact_mode: bool = False,
    design_half_clearance_mm: float | None = None,
) -> dict[str, Any]:
    """Rule C01: Datum-aware cutout tolerance stackup (Worst-Case & RSS).

    Invariants enforced:
    - G_safety >= G_safety_min_mm (0.20 mm) is required to pass C01.
    - G_safety and delta_float (Mode A) are deterministic terms OUTSIDE sqrt() in RSS.
    - No double counting across mutually exclusive datum models.
    """
    constraints = load_constraints()
    profiles = constraints["process_profiles"]
    datum_models = constraints["tolerance_datum_models"]
    c01_rule = next(r for r in constraints["rules"] if r["rule_id"] == "C01")
    g_safety_min = float(c01_rule["thresholds"]["G_safety_min_mm"])

    if process not in profiles:
        raise ValueError(f"Unknown process profile: {process!r}")
    if datum_mode not in datum_models:
        raise ValueError(f"Unknown datum_mode: {datum_mode!r}")

    profile = profiles[process]
    model = datum_models[datum_mode]
    defaults = model["defaults_mm"]

    g_safety = _require_non_negative(
        "G_safety_mm",
        defaults["G_safety"] if G_safety_mm is None else G_safety_mm,
    )
    d_cutout = _require_non_negative(
        "delta_cutout_mm",
        profile["cutout_pos_tol_mm"] if delta_cutout_mm is None else delta_cutout_mm,
    )
    d_smt = _require_non_negative(
        "delta_smt_mm",
        defaults["delta_smt"] if delta_smt_mm is None else delta_smt_mm,
    )
    d_conn = _require_non_negative(
        "delta_conn_mm",
        defaults["delta_conn"] if delta_conn_mm is None else delta_conn_mm,
    )

    det_terms: dict[str, float] = {}
    rss_terms: dict[str, float] = {}

    if datum_mode == "screw_clearance_hole":
        d_float = _require_non_negative(
            "delta_float_mm",
            defaults["delta_float"] if delta_float_mm is None else delta_float_mm,
        )
        det_terms["delta_float"] = d_float
        rss_terms["delta_cutout"] = d_cutout
        rss_terms["delta_smt"] = d_smt
        rss_terms["delta_conn"] = d_conn
    elif datum_mode == "locating_pin":
        d_pin = _require_non_negative(
            "delta_pin_mm",
            defaults["delta_pin"] if delta_pin_mm is None else delta_pin_mm,
        )
        rss_terms["delta_cutout"] = d_cutout
        rss_terms["delta_pin"] = d_pin
        rss_terms["delta_smt"] = d_smt
        rss_terms["delta_conn"] = d_conn
    elif datum_mode == "board_edge_slot":
        d_outline = _require_non_negative(
            "delta_pcb_outline_mm",
            defaults["delta_pcb_outline"] if delta_pcb_outline_mm is None else delta_pcb_outline_mm,
        )
        rss_terms["delta_pcb_outline"] = d_outline
        rss_terms["delta_cutout"] = d_cutout
        rss_terms["delta_smt"] = d_smt
        rss_terms["delta_conn"] = d_conn

    det_sum = g_safety + sum(det_terms.values())
    g0_wc = det_sum + sum(rss_terms.values())
    g0_rss = det_sum + math.sqrt(sum(v * v for v in rss_terms.values()))

    selected_mode = "rss" if compact_mode else "worst_case"
    threshold_mm = g0_rss if compact_mode else g0_wc
    applied_mm = threshold_mm if design_half_clearance_mm is None else _require_non_negative(
        "design_half_clearance_mm", design_half_clearance_mm
    )
    g_safety_ok = g_safety + FLOAT_ABS_TOL_MM >= g_safety_min
    passed = g_safety_ok and (applied_mm + FLOAT_ABS_TOL_MM >= threshold_mm)

    return {
        "rule_id": "C01",
        "datum_mode": datum_mode,
        "process": process,
        "selected_mode": selected_mode,
        "G_safety_mm": round(g_safety, 6),
        "G_safety_min_mm": round(g_safety_min, 6),
        "deterministic_terms_mm": {k: round(v, 6) for k, v in det_terms.items()},
        "rss_terms_mm": {k: round(v, 6) for k, v in rss_terms.items()},
        "G0_wc_mm": round(g0_wc, 6),
        "G0_rss_mm": round(g0_rss, 6),
        "selected_half_clearance_mm": round(applied_mm, 6),
        "threshold_mm": round(threshold_mm, 6),
        "gap_mm": round(applied_mm - threshold_mm, 6),
        "verdict": "pass" if passed else "fail",
    }


def check_snap_fit_deflection(
    process: str,
    L_mm: float,
    t_root_mm: float,
    y_actual_mm: float,
    *,
    k_section: float = 0.67,
    eps_allow_pct: float | None = None,
) -> dict[str, Any]:
    """Rule A19: Cantilever snap-fit deflection & process-bound allowable strain.

    Formula: y_allow = k * (eps_allow_pct / 100.0) * (L_mm ** 2) / t_root_mm
    - Illegal inputs (L <= 0, t_root <= 0, y_actual < 0, non-finite, k not in {0.67, 1.09},
      eps_allow_pct outside process material range, or float overflow) raise
      MechEDAError(ERR_PROCESS_CONSTRAINT_BLOCKER).
    - Valid inputs with y_actual > y_allow + 1e-9 return verdict='fail' (not exception).
    """
    constraints = load_constraints()
    profiles = constraints["process_profiles"]
    if process not in profiles:
        raise MechEDAError(
            ErrorCode.ERR_PROCESS_CONSTRAINT_BLOCKER,
            f"Unknown process profile for A19: {process!r}",
        )

    try:
        L = _require_positive("L_mm", L_mm)
        t_root = _require_positive("t_root_mm", t_root_mm)
        y_actual = _require_non_negative("y_actual_mm", y_actual_mm)
        k = _require_positive("k_section", k_section)
    except ValueError as exc:
        raise MechEDAError(
            ErrorCode.ERR_PROCESS_CONSTRAINT_BLOCKER,
            f"Illegal A19 snap-fit geometry parameter: {exc}",
            details={
                "rule_id": "A19",
                "L_mm": L_mm,
                "t_root_mm": t_root_mm,
                "y_actual_mm": y_actual_mm,
                "k_section": k_section,
            },
        ) from exc

    if not (math.isclose(k, 0.67, abs_tol=1e-9) or math.isclose(k, 1.09, abs_tol=1e-9)):
        raise MechEDAError(
            ErrorCode.ERR_PROCESS_CONSTRAINT_BLOCKER,
            f"Illegal A19 section coefficient k_section={k}; only 0.67 (uniform) or 1.09 (tapered to t/2) allowed.",
            details={"rule_id": "A19", "k_section": k},
        )

    profile = profiles[process]
    if profile["snap_fit_allowable_strain_pct"] is None:
        return {
            "rule_id": "A19",
            "process": process,
            "severity": "blocker",
            "verdict": "fail",
            "y_actual_mm": round(y_actual, 6),
            "y_allow_mm": 0.0,
            "eps_allow_pct": 0.0,
            "margin_mm": round(-y_actual, 6),
            "warning": f"Process '{process}' forbids snap-fits; use fasteners instead.",
        }

    rule_def = next(r for r in constraints["rules"] if r["rule_id"] == "A19")
    proc_rule = rule_def["thresholds_by_process"][process]
    severity = rule_def.get("severity_by_process", {}).get(process, rule_def["severity"])

    eps_min, eps_max = proc_rule["eps_allow_range_pct"]
    if eps_allow_pct is None:
        eps_pct = float(proc_rule["eps_allow_pct"])
    else:
        try:
            eps_pct = _require_positive("eps_allow_pct", eps_allow_pct)
        except ValueError as exc:
            raise MechEDAError(
                ErrorCode.ERR_PROCESS_CONSTRAINT_BLOCKER,
                f"Illegal A19 eps_allow_pct: {exc}",
                details={"rule_id": "A19", "eps_allow_pct": eps_allow_pct},
            ) from exc
        if not (float(eps_min) - FLOAT_ABS_TOL_MM <= eps_pct <= float(eps_max) + FLOAT_ABS_TOL_MM):
            raise MechEDAError(
                ErrorCode.ERR_PROCESS_CONSTRAINT_BLOCKER,
                f"A19 eps_allow_pct={eps_pct}% outside process '{process}' material bounds [{eps_min}%, {eps_max}%].",
                details={"rule_id": "A19", "process": process, "eps_allow_pct": eps_pct, "allowed_range_pct": [eps_min, eps_max]},
            )

    try:
        y_allow = k * (eps_pct / 100.0) * (L * L) / t_root
    except OverflowError as exc:
        raise MechEDAError(
            ErrorCode.ERR_PROCESS_CONSTRAINT_BLOCKER,
            "A19 deflection computation overflowed floating-point range.",
            details={"rule_id": "A19", "L_mm": L, "t_root_mm": t_root},
        ) from exc

    if not math.isfinite(y_allow):
        raise MechEDAError(
            ErrorCode.ERR_PROCESS_CONSTRAINT_BLOCKER,
            f"A19 deflection result is non-finite ({y_allow!r}).",
            details={"rule_id": "A19", "L_mm": L, "t_root_mm": t_root},
        )

    margin = y_allow - y_actual
    passed = y_actual <= y_allow + FLOAT_ABS_TOL_MM

    warning_msg = None
    if proc_rule.get("emit_warning_if_used"):
        warning_msg = (
            f"Process '{process}' has brittle resin strain limit ({eps_pct}%); "
            "screw bosses are strongly recommended over snap-fits."
        )

    return {
        "rule_id": "A19",
        "process": process,
        "severity": severity,
        "verdict": "pass" if passed else "fail",
        "L_mm": round(L, 6),
        "t_root_mm": round(t_root, 6),
        "k_section": k,
        "eps_allow_pct": round(eps_pct, 6),
        "y_actual_mm": round(y_actual, 6),
        "y_allow_mm": round(y_allow, 6),
        "margin_mm": round(margin, 6),
        "warning": warning_msg,
    }


def compute_conduction_thermal_resistance(
    thickness_mm: float,
    area_mm2: float,
    k_w_per_mk: float,
) -> float:
    """Compute 1D conduction thermal resistance R_cond [K/W] with explicit mm -> m SI conversion."""
    t = _require_positive("thickness_mm", thickness_mm)
    area = _require_positive("area_mm2", area_mm2)
    k = _require_positive("k_w_per_mk", k_w_per_mk)
    return (1000.0 * t) / (k * area)


def compute_convection_thermal_resistance(
    area_mm2: float,
    h_w_per_m2k: float = 10.0,
) -> float:
    """Compute surface convection thermal resistance R_conv [K/W] with mm^2 -> m^2 conversion."""
    area = _require_positive("area_mm2", area_mm2)
    h = _require_positive("h_w_per_m2k", h_w_per_m2k)
    return 1e6 / (h * area)


def check_thermal_pad_compression(
    t_free_mm: float,
    t_compressed_mm: float,
) -> dict[str, Any]:
    """Rule D03: Thermal pad compression ratio using free thickness t_free as denominator."""
    t_free = _require_positive("t_free_mm", t_free_mm)
    t_comp = _require_finite("t_compressed_mm", t_compressed_mm)

    if t_comp <= 0.0:
        return {
            "rule_id": "D03",
            "severity": "blocker",
            "verdict": "fail",
            "t_free_mm": round(t_free, 6),
            "t_compressed_mm": round(t_comp, 6),
            "pad_compression_pct": 100.0,
            "evidence": f"Compressed thickness {t_comp:.3f} mm <= 0 (hard interference).",
        }

    pct = ((t_free - t_comp) / t_free) * 100.0
    passed = (15.0 - FLOAT_ABS_TOL_MM) <= pct <= (35.0 + FLOAT_ABS_TOL_MM)
    return {
        "rule_id": "D03",
        "severity": "warning",
        "verdict": "pass" if passed else "fail",
        "t_free_mm": round(t_free, 6),
        "t_compressed_mm": round(t_comp, 6),
        "pad_compression_pct": round(pct, 4),
        "evidence": f"Thermal pad compression = {pct:.2f}% (allowed 15.0%..35.0%).",
    }


def solve_thermal_network(
    process: str,
    sources: list[dict[str, Any]],
    *,
    ambient_temp_c: float = 25.0,
    shell_thickness_mm: float = 2.0,
    tim_k_w_mk: float = 3.0,
    tim_free_thickness_mm: float = 1.5,
    tim_compressed_thickness_mm: float = 1.125,
    h_conv_w_m2k: float = 10.0,
    effective_conv_area_mm2: float = 2500.0,
) -> dict[str, Any]:
    """Rules D01 & D02: Coupled lumped thermal resistance network with shared enclosure convection node.

    - Shared outer shell temperature: T_shell_outer = T_amb + P_total * R_conv
    - Per-source case temperature:    T_case_i = T_shell_outer + P_i * (R_tim_i + R_shell_i)
    - Per-source junction temp:       T_j_i = T_case_i + P_i * R_jc_i
    - D01 requires BOTH T_j_i <= T_j_max_i - 15.0 AND T_case_i <= T_op_max_i - 10.0.
    """
    constraints = load_constraints()
    profile = constraints["process_profiles"][process]
    k_shell = float(profile["thermal_conductivity_w_per_mk"])
    max_surface_c = float(profile["max_touch_surface_temp_c"])
    hdt_c = profile.get("hdt_temp_c")
    eff_max_surface_c = min(max_surface_c, float(hdt_c)) if hdt_c is not None else max_surface_c

    t_amb = _require_finite("ambient_temp_c", ambient_temp_c)
    t_shell = _require_positive("shell_thickness_mm", shell_thickness_mm)

    pad_check = check_thermal_pad_compression(tim_free_thickness_mm, tim_compressed_thickness_mm)
    r_conv = compute_convection_thermal_resistance(effective_conv_area_mm2, h_conv_w_m2k)

    total_power_w = sum(_require_non_negative("power_w", s.get("power_w", 0.0)) for s in sources)
    t_shell_outer_common = t_amb + total_power_w * r_conv

    solved_sources: list[dict[str, Any]] = []
    d01_pass = True
    d02_pass = (t_shell_outer_common <= eff_max_surface_c + FLOAT_ABS_TOL_MM) if sources else True

    for src in sources:
        designator = str(src["designator"])
        power_w = _require_non_negative("power_w", src.get("power_w", 0.0))
        r_jc = _require_non_negative("r_jc_k_w", src.get("r_jc_k_w", 5.0))
        t_j_max = _require_finite("t_j_max_c", src.get("t_j_max_c", 125.0))
        t_op_max = _require_finite("t_op_max_c", src.get("t_op_max_c", 85.0))
        area_mm2 = _require_positive("package_top_area_mm2", src.get("package_top_area_mm2", 100.0))
        p_rated = src.get("power_rated_w")
        if p_rated is not None:
            p_rated = _require_positive("power_rated_w", p_rated)

        r_tim = compute_conduction_thermal_resistance(tim_compressed_thickness_mm, area_mm2, tim_k_w_mk)
        r_shell = compute_conduction_thermal_resistance(t_shell, area_mm2 * 2.0, k_shell)
        r_total_local = r_jc + r_tim + r_shell + r_conv

        t_case = t_shell_outer_common + power_w * (r_tim + r_shell)
        t_junction = t_case + power_w * r_jc

        if t_junction > (t_j_max - 15.0) + FLOAT_ABS_TOL_MM:
            d01_pass = False
        if t_case > (t_op_max - 10.0) + FLOAT_ABS_TOL_MM:
            d01_pass = False

        solved_sources.append(
            {
                "designator": designator,
                "power_w": round(power_w, 4),
                "power_rated_w": round(p_rated, 4) if p_rated is not None else None,
                "r_cond_tim_k_per_w": round(r_tim, 4),
                "r_cond_shell_k_per_w": round(r_shell, 4),
                "r_conv_k_per_w": round(r_conv, 4),
                "r_total_k_per_w": round(r_total_local, 4),
                "t_junction_est_c": round(t_junction, 2),
                "t_case_est_c": round(t_case, 2),
                "t_shell_outer_est_c": round(t_shell_outer_common, 2),
                "t_j_max_c": round(t_j_max, 2),
                "t_op_max_c": round(t_op_max, 2),
                "pad_compression_pct": pad_check["pad_compression_pct"],
            }
        )

    return {
        "enabled": bool(solved_sources),
        "ambient_temp_c": round(t_amb, 2),
        "total_power_w": round(total_power_w, 4),
        "max_shell_surface_temp_c": round(t_shell_outer_common, 2) if solved_sources else None,
        "sources": solved_sources,
        "d01_verdict": ("pass" if d01_pass else "fail") if solved_sources else "na",
        "d02_verdict": ("pass" if d02_pass else "fail") if solved_sources else "na",
        "d02_threshold_c": eff_max_surface_c,
        "hdt_temp_c": float(hdt_c) if hdt_c is not None else None,
        "d03_pad_check": pad_check,
    }


def check_thermal_derating(
    t_j_est_c: float,
    t_j_max_c: float,
    power_actual_w: float,
    power_rated_w: float,
) -> dict[str, Any]:
    """Rule E02: Separate temperature margin (C) and power derating (%)."""
    t_est = _require_finite("t_j_est_c", t_j_est_c)
    t_max = _require_finite("t_j_max_c", t_j_max_c)
    p_act = _require_non_negative("power_actual_w", power_actual_w)
    p_rat = _require_positive("power_rated_w", power_rated_w)

    temp_margin_c = t_max - t_est
    power_derating_pct = (p_act / p_rat) * 100.0
    passed = (temp_margin_c + FLOAT_ABS_TOL_MM >= 15.0) and (power_derating_pct <= 80.0 + FLOAT_ABS_TOL_MM)
    return {
        "rule_id": "E02",
        "temp_margin_c": round(temp_margin_c, 3),
        "power_derating_pct": round(power_derating_pct, 3),
        "verdict": "pass" if passed else "fail",
    }


def check_trace_ampacity_ipc2152(
    width_mm: float,
    copper_oz: float,
    current_actual_a: float,
    *,
    delta_t_c: float = 10.0,
    is_external: bool = True,
    safety_factor: float = 1.15,
) -> dict[str, Any]:
    """Rule E06: Conservative IPC-2221/IPC-2152 baseline ampacity check (mm & A only).

    Uses the conservative IPC-2221 still-air empirical power law (k=0.048 external / 0.024 internal,
    which bounds IPC-2152 conservative still-air traces without adjacent copper planes).
    """
    w_mm = _require_positive("width_mm", width_mm)
    oz = _require_positive("copper_oz", copper_oz)
    i_act = _require_non_negative("current_actual_a", current_actual_a)
    dt = _require_positive("delta_t_c", delta_t_c)
    sf = _require_positive("safety_factor", safety_factor)

    thickness_mm = oz * 0.0348
    area_mm2 = w_mm * thickness_mm
    area_mil2 = area_mm2 / (0.0254 * 0.0254)
    k_coeff = 0.048 if is_external else 0.024
    i_max_a = k_coeff * (dt ** 0.44) * (area_mil2 ** 0.725)
    required_a = i_act * sf
    passed = i_max_a + FLOAT_ABS_TOL_MM >= required_a
    return {
        "rule_id": "E06",
        "model": "ipc2221_conservative_baseline_for_ipc2152",
        "width_mm": round(w_mm, 4),
        "copper_oz": round(oz, 3),
        "is_external": is_external,
        "i_max_a": round(i_max_a, 4),
        "i_required_a": round(required_a, 4),
        "margin_a": round(i_max_a - required_a, 4),
        "verdict": "pass" if passed else "fail",
    }


def audit_unit_consistency(payload: dict[str, Any]) -> dict[str, Any]:
    """Rule E07: Verify serialized payload uses standard mm units and no mil keys or unit='mil'."""
    units = payload.get("units", {})
    length_ok = (units.get("length") == "mm") if units else True
    offending_keys: list[str] = []

    def _walk(obj: Any, prefix: str = "") -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                key_path = f"{prefix}.{k}" if prefix else k
                kl = k.lower()
                if kl.endswith("_mil") or kl.endswith("_mils") or kl == "mil":
                    offending_keys.append(key_path)
                if kl == "unit" and isinstance(v, str) and v.lower() in {"mil", "mils", "10mil"}:
                    offending_keys.append(f"{key_path}={v}")
                _walk(v, key_path)
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                _walk(item, f"{prefix}[{idx}]")

    _walk(payload)
    passed = length_ok and len(offending_keys) == 0
    return {
        "rule_id": "E07",
        "verdict": "pass" if passed else "fail",
        "length_unit": units.get("length") if units else None,
        "offending_keys": offending_keys,
    }
