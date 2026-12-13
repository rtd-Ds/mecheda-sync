"""Parametric enclosure solver translating board_features.json -> shell_spec.json."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from mecheda import __version__
from mecheda.errors import ErrorCode, MechEDAError, WarningCode
from mecheda.solver.formulas import compute_cutout_tolerance_stackup, solve_thermal_network
from mecheda.solver.rules import (
    load_constraints,
    sha256_json,
    validate_against_schema,
    validate_case_override_dict,
)

# Personal SolidWorks preferences from docs/04_sw_preferences.md
WALL_BY_PROCESS_STANDARD = {
    "3d_print_resin": 2.0,
    "3d_print_nylon": 1.8,
    "cnc_alu": 1.5,
    "injection_mold": 2.0,
}
WALL_BY_PROCESS_COMPACT = {
    "3d_print_resin": 1.6,
    "3d_print_nylon": 1.5,
    "cnc_alu": 1.2,
    "injection_mold": 1.5,
}
OUTER_FILLET_BY_PROCESS = {
    "3d_print_resin": 2.5,
    "3d_print_nylon": 2.0,
    "cnc_alu": 2.0,
    "injection_mold": 2.5,
}

SCREW_BOSS_TABLE: dict[str, dict[str, float]] = {
    "M2": {
        "delta_float_mm": 0.100,
        "lower_id_mm": 2.20,
        "cbore_dia_mm": 4.20,
        "upper_id_plastic_mm": 1.75,
        "upper_id_cnc_mm": 1.60,
        "upper_od_mm": 4.20,
        "lower_od_mm": 4.60,
    },
    "M2.5": {
        "delta_float_mm": 0.100,
        "lower_id_mm": 2.75,
        "cbore_dia_mm": 5.20,
        "upper_id_plastic_mm": 2.15,
        "upper_id_cnc_mm": 2.05,
        "upper_od_mm": 5.00,
        "lower_od_mm": 5.40,
    },
    "M3": {
        "delta_float_mm": 0.125,
        "lower_id_mm": 3.25,
        "cbore_dia_mm": 6.20,
        "upper_id_plastic_mm": 2.60,
        "upper_id_cnc_mm": 2.50,
        "upper_od_mm": 6.00,
        "lower_od_mm": 6.20,
    },
}


def _select_screw_spec(hole_dia_mm: float, explicit_spec: str | None) -> str:
    if explicit_spec in SCREW_BOSS_TABLE:
        return explicit_spec
    if hole_dia_mm <= 2.4:
        return "M2"
    if hole_dia_mm <= 2.9:
        return "M2.5"
    return "M3"


def _dist_point_to_bbox2d(px: float, py: float, b2: dict[str, float]) -> float:
    dx = max(float(b2["xmin"]) - px, 0.0, px - float(b2["xmax"]))
    dy = max(float(b2["ymin"]) - py, 0.0, py - float(b2["ymax"]))
    return math.hypot(dx, dy)


def _compute_standard_outer_volume(
    span_w: float,
    span_l: float,
    board_t: float,
    max_top_z: float,
    max_bot_z: float,
    has_tht: bool,
    process: str,
    datum_mode: str,
) -> float:
    t_std = WALL_BY_PROCESS_STANDARD[process]
    xy_std = 0.20 if datum_mode == "board_edge_slot" else 0.45
    top_std = 0.90
    tht_std = 1.20 if has_tht else 0.0
    bot_std = max(0.90, tht_std) if max_bot_z > 0.0 else max(1.50, tht_std)
    ow = span_w + 2.0 * xy_std + 2.0 * t_std
    ol = span_l + 2.0 * xy_std + 2.0 * t_std
    oh = board_t + max_top_z + top_std + max_bot_z + bot_std + 2.0 * t_std
    return ow * ol * oh


def solve_enclosure(
    board_features: dict[str, Any],
    *,
    process: str = "3d_print_resin",
    goal: str = "standard",
    override: dict[str, Any] | None = None,
    source_board_sha256: str | None = None,
) -> dict[str, Any]:
    """Deterministically solve enclosure geometry, lip, bosses, cutouts, flange, and thermal spec."""
    validate_against_schema(board_features, "board_features.schema.json")
    constraints = load_constraints()

    if process not in constraints["process_profiles"]:
        raise MechEDAError(
            ErrorCode.ERR_PROCESS_CONSTRAINT_BLOCKER,
            f"Unsupported process profile: {process!r}",
            details={"process": process, "allowed": sorted(constraints["process_profiles"].keys())},
        )
    if goal not in {"standard", "compact", "thermal_coupled", "flange_mount"}:
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            f"Unsupported goal preset: {goal!r}",
        )

    applied_overrides = validate_case_override_dict(override) if override else {}
    profile = constraints["process_profiles"][process]
    warnings: list[dict[str, Any]] = []

    board = board_features["board"]
    bbox = board["bbox_2d_mm"]
    board_w = float(bbox["xmax"]) - float(bbox["xmin"])
    board_h = float(bbox["ymax"]) - float(bbox["ymin"])
    board_t = float(board["thickness_mm"])
    cx = (float(bbox["xmin"]) + float(bbox["xmax"])) / 2.0
    cy = (float(bbox["ymin"]) + float(bbox["ymax"])) / 2.0

    geometry_mode = board_features["source"].get("geometry_mode", "exact")
    compact_mode = goal == "compact"

    holes = board_features.get("mounting_holes", [])
    screw_holes = [h for h in holes if h.get("role") in {"screw_mounting", "unknown"}]
    pin_holes = [h for h in holes if h.get("role") in {"locating_pin_primary", "locating_pin_secondary"}]

    datum_mode = applied_overrides.get("datum_mode")
    if datum_mode is None:
        if pin_holes:
            datum_mode = "locating_pin"
        elif screw_holes:
            datum_mode = "screw_clearance_hole"
        else:
            datum_mode = "board_edge_slot"

    if geometry_mode == "envelope_box" and datum_mode == "board_edge_slot":
        raise MechEDAError(
            ErrorCode.ERR_UNSUPPORTED_BOARD_GEOMETRY,
            "board_edge_slot datum mode is forbidden when geometry_mode='envelope_box'.",
            details={"geometry_mode": geometry_mode, "datum_mode": datum_mode},
        )

    components = board_features.get("components", [])
    conn_overrides = {c["designator"]: c for c in applied_overrides.get("connectors", [])}

    active_cutout_des: set[str] = set()
    for conn in board_features.get("connectors", []):
        des = conn["designator"]
        ov = conn_overrides.get(des)
        if ov and ov.get("action") == "ignore":
            continue
        active_cutout_des.add(des)

    has_estimated_height = any(c.get("height_source") == "estimated" for c in components)
    has_tht = any(c.get("mounting_type") in {"tht", "hybrid"} for c in components)

    max_top_z = 0.0
    max_bot_z = 0.0
    env_half_x = board_w / 2.0
    env_half_y = board_h / 2.0
    for c in components:
        h_mm = float(c.get("height_mm", 0.0))
        if c.get("side") == "top":
            max_top_z = max(max_top_z, h_mm)
        else:
            max_bot_z = max(max_bot_z, h_mm)
        if c["designator"] not in active_cutout_des:
            b2 = c["bbox_2d_mm"]
            env_half_x = max(env_half_x, abs(float(b2["xmin"]) - cx), abs(float(b2["xmax"]) - cx))
            env_half_y = max(env_half_y, abs(float(b2["ymin"]) - cy), abs(float(b2["ymax"]) - cy))

    span_w = 2.0 * env_half_x
    span_l = 2.0 * env_half_y

    if datum_mode == "board_edge_slot":
        pcb_xy = 0.20
    else:
        pcb_xy = 0.30 if compact_mode else 0.45

    top_z = 0.50 if compact_mode else 0.90
    if has_estimated_height and top_z < 0.80:
        top_z = 0.80
        warnings.append(
            {
                "code": WarningCode.WARN_HEIGHT_FALLBACK_ESTIMATED.value,
                "severity": "warning",
                "message": "Raised top Z clearance to 0.80 mm because estimated component heights are present.",
                "details": {"enforced_top_z_mm": 0.80},
            }
        )

    tht_reserve = (0.80 if compact_mode else 1.20) if has_tht else 0.0
    if max_bot_z > 0.0:
        bot_z = max(0.50 if compact_mode else 0.90, tht_reserve)
    else:
        bot_z = max(1.00 if compact_mode else 1.50, tht_reserve)

    t_wall = WALL_BY_PROCESS_COMPACT[process] if compact_mode else WALL_BY_PROCESS_STANDARD[process]
    t_wall_min = float(profile["wall_thickness_min_mm"])
    if t_wall < t_wall_min:
        raise MechEDAError(
            ErrorCode.ERR_PROCESS_CONSTRAINT_BLOCKER,
            f"Wall thickness {t_wall} mm < process minimum {t_wall_min} mm.",
            details={"rule_id": "A02", "t_wall": t_wall, "min_mm": t_wall_min},
        )

    std_vol = _compute_standard_outer_volume(
        span_w, span_l, board_t, max_top_z, max_bot_z, has_tht, process, datum_mode
    )
    if compact_mode:
        def _vol(tw: float, bz: float) -> float:
            return (span_w + 2.0 * pcb_xy + 2.0 * tw) * (span_l + 2.0 * pcb_xy + 2.0 * tw) * (
                board_t + max_top_z + top_z + max_bot_z + bz + 2.0 * tw
            )

        cur_vol = _vol(t_wall, bot_z)
        if (std_vol - cur_vol) / std_vol < 0.20 - 1e-9:
            bot_z_floor = max(0.50, tht_reserve)
            floor_vol = _vol(t_wall_min, bot_z_floor)
            max_red_pct = ((std_vol - floor_vol) / std_vol) * 100.0
            if max_red_pct < 20.0 - 1e-6:
                wall_rule = "A01" if process == "injection_mold" else "A02"
                raise MechEDAError(
                    ErrorCode.ERR_NO_FEASIBLE_SOLUTION,
                    (
                        f"Compact -20% volume target is infeasible without violating {wall_rule}/C04/C05 "
                        f"(max achievable reduction = {max_red_pct:.2f}% < 20.0%)."
                    ),
                    details={
                        "goal": "compact",
                        "target_reduction_pct": 20.0,
                        "max_achievable_reduction_pct": round(max_red_pct, 2),
                        "standard_outer_volume_mm3": round(std_vol, 2),
                        "min_feasible_outer_volume_mm3": round(floor_vol, 2),
                        "conflicting_rule_ids": [wall_rule, "C04", "C05"],
                    },
                )
            t_wall = t_wall_min
            bot_z = bot_z_floor

    lip_height = 1.2
    lip_clearance = float(profile["mating_clearance_min_mm"])
    lip_axial_gap = 0.25
    lip_chamfer = 0.30
    min_feature = float(profile["min_feature_mm"])

    raw_outer_lip = round(t_wall * 0.5, 4)
    raw_inner_lip = round(t_wall - raw_outer_lip - lip_clearance, 4)
    local_rim_thickened = False
    rim_wall = t_wall
    if min(raw_outer_lip, raw_inner_lip) < min_feature - 1e-9:
        local_rim_thickened = True
        rim_wall = round(2.0 * min_feature + lip_clearance + 0.10, 4)
        outer_lip = round((rim_wall - lip_clearance) / 2.0, 4)
        inner_lip = round(rim_wall - outer_lip - lip_clearance, 4)
    else:
        outer_lip = raw_outer_lip
        inner_lip = raw_inner_lip

    inner_w = span_w + 2.0 * pcb_xy
    inner_l = span_l + 2.0 * pcb_xy
    outer_w = inner_w + 2.0 * t_wall
    outer_l = inner_l + 2.0 * t_wall

    inner_z_min = -(max_bot_z + bot_z)
    inner_z_max = board_t + max_top_z + top_z
    outer_z_min = inner_z_min - t_wall
    outer_z_max = inner_z_max + t_wall
    outer_h = outer_z_max - outer_z_min
    parting_z = board_t
    outer_volume = outer_w * outer_l * outer_h

    screw_bosses: list[dict[str, Any]] = []
    max_delta_float = 0.125
    if screw_holes:
        max_delta_float = 0.0
    rib_t = round(0.6 * t_wall, 3) if process == "injection_mold" else 1.0
    for h in screw_holes:
        spec = _select_screw_spec(float(h["diameter_mm"]), h.get("screw_spec"))
        row = SCREW_BOSS_TABLE[spec]
        max_delta_float = max(max_delta_float, row["delta_float_mm"])
        upper_id = row["upper_id_cnc_mm"] if process == "cnc_alu" else row["upper_id_plastic_mm"]
        hx_bf, hy_bf = float(h["center_mm"][0]), float(h["center_mm"][1])
        hx = hx_bf - cx
        hy = hy_bf - cy
        min_comp_dist = min(
            (_dist_point_to_bbox2d(hx_bf, hy_bf, c["bbox_2d_mm"]) for c in components if c.get("side") == "top"),
            default=999.0,
        )
        rib_cnt = 4 if min_comp_dist >= (row["upper_od_mm"] / 2.0 + 2.0) else 0
        screw_bosses.append(
            {
                "hole_id": str(h["id"]),
                "center_cad_mm": [round(hx, 4), round(hy, 4)],
                "pcb_hole_dia_mm": round(float(h["diameter_mm"]), 4),
                "screw_spec": spec,
                "delta_float_mm": row["delta_float_mm"],
                "lower_id_mm": row["lower_id_mm"],
                "lower_od_mm": row["lower_od_mm"],
                "cbore_dia_mm": row["cbore_dia_mm"],
                "upper_id_mm": upper_id,
                "upper_od_mm": row["upper_od_mm"],
                "rib_count": rib_cnt,
                "rib_thickness_mm": rib_t,
            }
        )

    if datum_mode == "board_edge_slot" and not screw_bosses:
        fastening_policy = "board_edge_slot_only"
    elif process == "cnc_alu":
        fastening_policy = "tapped_metal_boss"
    else:
        fastening_policy = "self_tapping_screw_boss"

    stackup = compute_cutout_tolerance_stackup(
        process=process,
        datum_mode=datum_mode,
        delta_float_mm=max_delta_float if datum_mode == "screw_clearance_hole" else None,
        compact_mode=compact_mode,
    )

    th_override = applied_overrides.get("thermal", {})
    heat_sources: list[dict[str, Any]] = []
    if th_override.get("power_sources"):
        for ps in th_override["power_sources"]:
            item = dict(ps)
            if "t_j_max_c" not in item and "max_junction_temp_c" in th_override:
                item["t_j_max_c"] = th_override["max_junction_temp_c"]
            heat_sources.append(item)
    else:
        for comp in components:
            if comp.get("is_heat_source") and comp.get("thermal"):
                th = comp["thermal"]
                heat_sources.append(
                    {
                        "designator": comp["designator"],
                        "power_w": th.get("power_w", 0.0),
                        "r_jc_k_w": th.get("r_th_jc_k_per_w") or 5.0,
                        "t_j_max_c": th.get("t_j_max_c") or 125.0,
                        "t_op_max_c": th.get("t_op_max_c") or 85.0,
                        "package_top_area_mm2": th.get("package_top_area_mm2") or 100.0,
                    }
                )

    thermal_solution = None
    if goal == "thermal_coupled" or heat_sources:
        tim_free = float(th_override.get("tim_free_thickness_mm", 1.5))
        tim_compressed = round(tim_free * 0.75, 4)

        pedestals: list[dict[str, Any]] = []
        if process == "cnc_alu" and heat_sources:
            cooling_mode = "conduction_pedestal"
            comp_by_des = {c["designator"]: c for c in components}
            raw_peds: list[dict[str, Any]] = []
            max_ped_bot_z = inner_z_max
            for hs in heat_sources:
                des = str(hs["designator"])
                comp = comp_by_des.get(des)
                if not comp or comp.get("side", "top") != "top":
                    warnings.append(
                        {
                            "code": "WARN_PEDESTAL_TARGET_NOT_ON_TOP",
                            "severity": "warning",
                            "message": (
                                f"Heat source '{des}' not found among top-side PCB components; "
                                "skipped upper-shell thermal pedestal instead of fabricating coordinates."
                            ),
                            "details": {"designator": des},
                        }
                    )
                    continue
                b2 = comp["bbox_2d_mm"]
                px = (float(b2["xmin"]) + float(b2["xmax"])) / 2.0 - cx
                py = (float(b2["ymin"]) + float(b2["ymax"])) / 2.0 - cy
                pw = max(3.0, float(b2["xmax"]) - float(b2["xmin"]))
                pl = max(3.0, float(b2["ymax"]) - float(b2["ymin"]))
                comp_top_z = board_t + float(comp.get("height_mm", 0.0))
                bot_z_ped = comp_top_z + tim_compressed
                max_ped_bot_z = max(max_ped_bot_z, bot_z_ped)
                raw_peds.append(
                    {
                        "designator": des,
                        "center_cad_mm": [round(px, 4), round(py, 4)],
                        "width_mm": round(pw, 4),
                        "length_mm": round(pl, 4),
                        "bottom_z_mm": round(bot_z_ped, 4),
                        "comp_top_z_mm": round(comp_top_z, 4),
                        "tim_compressed_mm": tim_compressed,
                    }
                )
            if max_ped_bot_z > inner_z_max + 1e-9:
                inner_z_max = max_ped_bot_z
                top_z = round(inner_z_max - board_t - max_top_z, 4)
                outer_z_max = inner_z_max + t_wall
                outer_h = outer_z_max - outer_z_min
                outer_volume = outer_w * outer_l * outer_h
            for rp in raw_peds:
                rp["protrusion_height_mm"] = round(max(0.0, inner_z_max - float(rp["bottom_z_mm"])), 4)
                pedestals.append(rp)
            vent_count = 0
            if t_wall >= 1.5 - 1e-9 and inner_w >= 24.0:
                fin_groove_count = max(4, min(10, int(inner_w // 8.0)))
                fin_groove_depth_mm = 0.5
            else:
                fin_groove_count = 0
                fin_groove_depth_mm = 0.0
        elif goal == "thermal_coupled":
            cooling_mode = "convection_vents"
            vent_count = 4
            fin_groove_count = 0
            fin_groove_depth_mm = 0.0
        else:
            cooling_mode = "passive"
            vent_count = 0
            fin_groove_count = 0
            fin_groove_depth_mm = 0.0

        fin_area_mm2 = (
            2.0 * fin_groove_count * max(0.0, inner_l - 12.0) * fin_groove_depth_mm
            if fin_groove_count > 0 and fin_groove_depth_mm > 0.0
            else 0.0
        )
        effective_conv_area_mm2 = round(
            outer_w * outer_l + 2.0 * (outer_w + outer_l) * outer_h + fin_area_mm2, 2
        )

        th_res = solve_thermal_network(
            process=process,
            sources=heat_sources,
            ambient_temp_c=float(th_override.get("ambient_temp_c", 25.0)),
            shell_thickness_mm=t_wall,
            tim_k_w_mk=float(th_override.get("tim_conductivity_w_mk", 3.0)),
            tim_free_thickness_mm=tim_free,
            tim_compressed_thickness_mm=tim_compressed,
            effective_conv_area_mm2=effective_conv_area_mm2,
        )
        thermal_solution = {
            "enabled": th_res["enabled"] or (goal == "thermal_coupled"),
            "cooling_mode": cooling_mode,
            "effective_conv_area_mm2": effective_conv_area_mm2,
            "ambient_temp_c": th_res["ambient_temp_c"],
            "total_power_w": th_res["total_power_w"],
            "max_shell_surface_temp_c": (
                th_res["max_shell_surface_temp_c"]
                if th_res["max_shell_surface_temp_c"] is not None
                else th_res["ambient_temp_c"]
            ),
            "d01_verdict": th_res["d01_verdict"],
            "d02_verdict": th_res["d02_verdict"],
            "vent_slot_width_mm": 2.0 if vent_count > 0 else None,
            "vent_rib_width_mm": 2.0 if vent_count > 0 else None,
            "vent_slot_count": vent_count,
            "fin_groove_count": fin_groove_count,
            "fin_groove_depth_mm": fin_groove_depth_mm,
            "pedestals": pedestals,
            "sources": th_res["sources"],
        }
        if th_res["d01_verdict"] == "fail" or th_res["d02_verdict"] == "fail":
            warnings.append(
                {
                    "code": "WARN_THERMAL_LIMIT_EXCEEDED",
                    "severity": "warning",
                    "message": (
                        f"Thermal network check failed (D01={th_res['d01_verdict']}, D02={th_res['d02_verdict']}, "
                        f"T_shell_outer={th_res['max_shell_surface_temp_c']}C)."
                    ),
                    "details": {
                        "d01_verdict": th_res["d01_verdict"],
                        "d02_verdict": th_res["d02_verdict"],
                        "max_shell_surface_temp_c": th_res["max_shell_surface_temp_c"],
                    },
                }
            )

    top_bottom_edge_finish = (
        {"style": "chamfer", "size_mm": 0.5}
        if process == "cnc_alu"
        else {"style": "fillet", "size_mm": 0.8}
    )

    outer_fillet = OUTER_FILLET_BY_PROCESS[process]
    if process == "cnc_alu":
        # Rule A18: ensure internal pocket fillet r_inner >= 1.0 mm and depth / (2 * r_inner) <= 4.0
        max_pocket_depth = max(inner_z_max - parting_z, parting_z - inner_z_min, 0.0)
        req_r_inner = max(1.0, max_pocket_depth / 8.0)
        req_r_outer = math.ceil((t_wall + req_r_inner) * 2.0) / 2.0
        outer_fillet = max(outer_fillet, req_r_outer)

    end_fin_sz = float(top_bottom_edge_finish["size_mm"]) if top_bottom_edge_finish["style"] != "none" else 0.0
    z_recess_margin = max(1.0, end_fin_sz + 0.35)
    u_recess_margin = max(1.2, outer_fillet * 0.85)

    cutouts: list[dict[str, Any]] = []
    for conn in board_features.get("connectors", []):
        des = conn["designator"]
        ov = conn_overrides.get(des)
        if ov and ov.get("action") == "ignore":
            continue
        face = ov["access_face"] if (ov and ov.get("action") == "cutout") else conn["access_face"]
        prof = conn["cutout_profile_mm"]
        nom_w = float(prof["width_mm"])
        nom_h = float(prof["height_mm"])
        conn_tol = float(conn.get("conn_half_width_tol_mm", 0.10))
        c_stack = compute_cutout_tolerance_stackup(
            process=process,
            datum_mode=datum_mode,
            delta_float_mm=max_delta_float if datum_mode == "screw_clearance_hole" else None,
            delta_conn_mm=conn_tol,
            compact_mode=compact_mode,
        )
        half_clr = c_stack["selected_half_clearance_mm"]

        u_raw, z_raw = float(prof["center_on_face_mm"][0]), float(prof["center_on_face_mm"][1])
        u_cad = (u_raw - cy) if face in {"east", "west"} else (u_raw - cx)
        cutout_w = round(nom_w + 2.0 * half_clr, 4)
        cutout_h = round(nom_h + 2.0 * half_clr, 4)

        protrusion = float(conn.get("protrusion_past_board_edge_mm", 0.0))
        recess = t_wall + pcb_xy - protrusion
        overmold_cfg = conn.get("plug_overmold_clearance_mm")
        reach_depth = (
            float(overmold_cfg["reach_depth_mm"])
            if isinstance(overmold_cfg, dict) and overmold_cfg.get("reach_depth_mm") is not None
            else None
        )
        overmold_recess_mm = None
        if face in {"north", "south", "east", "west"} and (
            (protrusion <= 0.0 and t_wall >= 1.6 - 1e-9)
            or (reach_depth is not None and recess > reach_depth + 1e-9)
        ):
            rem_wall = max(1.0, min_feature)
            pocket_depth = round(max(0.0, t_wall - rem_wall), 4)
            if pocket_depth >= 0.30:
                u_span = outer_l if face in {"east", "west"} else outer_w
                u_wall_lo = -u_span / 2.0 + u_recess_margin
                u_wall_hi = u_span / 2.0 - u_recess_margin
                z_wall_lo = outer_z_min + z_recess_margin
                z_wall_hi = outer_z_max - z_recess_margin

                u_lo = max(u_wall_lo, u_cad - cutout_w / 2.0 - 2.0)
                u_hi = min(u_wall_hi, u_cad + cutout_w / 2.0 + 2.0)
                z_lo = max(z_wall_lo, z_raw - cutout_h / 2.0 - 2.0)
                z_hi = min(z_wall_hi, z_raw + cutout_h / 2.0 + 2.0)

                if (
                    u_lo <= u_cad - cutout_w / 2.0 + 1e-6
                    and u_hi >= u_cad + cutout_w / 2.0 - 1e-6
                    and z_lo <= z_raw - cutout_h / 2.0 + 1e-6
                    and z_hi >= z_raw + cutout_h / 2.0 - 1e-6
                    and ((u_hi - u_lo) > cutout_w + 0.20 or (z_hi - z_lo) > cutout_h + 0.20)
                ):
                    overmold_recess_mm = {
                        "enabled": True,
                        "width_mm": round(u_hi - u_lo, 4),
                        "height_mm": round(z_hi - z_lo, 4),
                        "depth_mm": pocket_depth,
                        "corner_radius_mm": 1.0,
                        "center_on_face_cad_mm": [
                            round((u_lo + u_hi) / 2.0, 4),
                            round((z_lo + z_hi) / 2.0, 4),
                        ],
                    }

        cutouts.append(
            {
                "designator": des,
                "connector_type": conn["connector_type"],
                "access_face": face,
                "shape": prof["shape"],
                "nominal_width_mm": round(nom_w, 4),
                "nominal_height_mm": round(nom_h, 4),
                "cutout_width_mm": cutout_w,
                "cutout_height_mm": cutout_h,
                "corner_radius_mm": round(float(prof.get("corner_radius_mm", 0.5)), 4),
                "center_on_face_cad_mm": [round(u_cad, 4), round(z_raw, 4)],
                "entry_chamfer_mm": 0.40,
                "half_clearance_wc_mm": c_stack["G0_wc_mm"],
                "half_clearance_rss_mm": c_stack["G0_rss_mm"],
                "applied_half_clearance_mm": half_clr,
                "overmold_recess_mm": overmold_recess_mm,
            }
        )

    flange_mount = None
    if goal == "flange_mount":
        flange_mount = {
            "enabled": True,
            "ear_width_mm": 10.0,
            "ear_length_mm": min(16.0, max(10.0, outer_l * 0.35)),
            "ear_thickness_mm": max(t_wall, 2.5),
            "hole_diameter_mm": 3.4,
        }

    board_edge_slots = None
    if datum_mode == "board_edge_slot" and not screw_bosses:
        board_edge_slots = {
            "enabled": True,
            "ledge_width_mm": 0.8,
            "lower_support_height_mm": 1.0,
            "upper_clamp_height_mm": 1.0,
            "clamp_z_gap_mm": 0.05,
        }

    spec: dict[str, Any] = {
        "schema_version": "1.0.0",
        "units": {
            "length": "mm",
            "angle": "deg",
            "temperature": "C",
            "thermal_resistance": "K/W",
            "power": "W",
            "current": "A",
        },
        "provenance": {
            "source_board_sha256": source_board_sha256 or sha256_json(board_features),
            "source_eprj3_sha256": board_features["source"].get("eprj3_sha256"),
            "constraints_version": constraints["schema_version"],
            "solver_version": __version__,
            "preference_profile": "sw_personal_v1",
            "geometry_mode": geometry_mode,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        },
        "process": process,
        "goal": goal,
        "datum_mode": datum_mode,
        "cad_origin_policy": {
            "xy_origin": "pcb_bbox_center",
            "z_origin": "pcb_bottom_face_z0",
            "pcb_center_shift_mm": [round(-cx, 4), round(-cy, 4)],
        },
        "enclosure": {
            "board_width_mm": round(board_w, 4),
            "board_height_mm": round(board_h, 4),
            "board_thickness_mm": round(board_t, 4),
            "max_top_comp_z_mm": round(max_top_z, 4),
            "max_bottom_comp_z_mm": round(max_bot_z, 4),
            "wall_thickness_mm": round(t_wall, 4),
            "top_wall_thickness_mm": round(t_wall, 4),
            "bottom_wall_thickness_mm": round(t_wall, 4),
            "outer_fillet_radius_mm": outer_fillet,
            "inner_width_mm": round(inner_w, 4),
            "inner_length_mm": round(inner_l, 4),
            "outer_width_mm": round(outer_w, 4),
            "outer_length_mm": round(outer_l, 4),
            "inner_z_min_mm": round(inner_z_min, 4),
            "inner_z_max_mm": round(inner_z_max, 4),
            "outer_z_min_mm": round(outer_z_min, 4),
            "outer_z_max_mm": round(outer_z_max, 4),
            "outer_height_mm": round(outer_h, 4),
            "parting_plane_z_mm": round(parting_z, 4),
            "outer_volume_mm3": round(outer_volume, 2),
            "top_bottom_edge_finish": top_bottom_edge_finish,
        },
        "split_lip": {
            "style": "stepped_inner_lip",
            "lower_male_upper_female": True,
            "lip_height_mm": lip_height,
            "lip_clearance_mm": lip_clearance,
            "lip_axial_tip_gap_mm": lip_axial_gap,
            "lip_lead_chamfer_mm": lip_chamfer,
            "outer_lip_thickness_mm": outer_lip,
            "inner_lip_thickness_mm": inner_lip,
            "local_rim_thickened": local_rim_thickened,
            "rim_wall_thickness_mm": rim_wall,
        },
        "clearances_mm": {
            "pcb_xy_mm": pcb_xy,
            "top_z_mm": top_z,
            "bottom_z_mm": bot_z,
            "tht_bottom_reserve_mm": tht_reserve,
        },
        "fastening": {
            "policy": fastening_policy,
            "screw_bosses": screw_bosses,
            "snap_fits": [],
        },
        "tolerance_stackup": {
            "datum_mode": stackup["datum_mode"],
            "process": stackup["process"],
            "selected_mode": stackup["selected_mode"],
            "G_safety_mm": stackup["G_safety_mm"],
            "deterministic_terms_mm": stackup["deterministic_terms_mm"],
            "rss_terms_mm": stackup["rss_terms_mm"],
            "G0_wc_mm": stackup["G0_wc_mm"],
            "G0_rss_mm": stackup["G0_rss_mm"],
            "selected_half_clearance_mm": stackup["selected_half_clearance_mm"],
            "threshold_mm": stackup["threshold_mm"],
            "gap_mm": stackup["gap_mm"],
            "verdict": stackup["verdict"],
        },
        "cutouts": cutouts,
        "thermal_solution": thermal_solution,
        "flange_mount": flange_mount,
        "board_edge_slots": board_edge_slots,
        "applied_overrides": applied_overrides,
        "solver_warnings": warnings,
    }

    validate_against_schema(spec, "shell_spec.schema.json")
    return spec
