"""Pure-Python deterministic SVG vector engineering drawing & Pareto/tolerance chart generator.

Zero third-party plotting library dependencies: emits clean, self-contained XML SVG 1.1 files
directly from board_features.json, shell_spec.json, rule_check_report.json, and pareto_report.json:
1. `enclosure_orthographic_section.svg`: Dimensioned XY top view + Z-axis Section A-A clearly
   illustrating wall thickness, stepped lip + external rim collar, screw bosses + 45 deg ribs,
   connector 45 deg flare/recess, and (for cnc_alu) thermal pedestals compressing blue TIM pads.
2. `tolerance_and_pareto.svg`: C01 Worst-Case vs RSS tolerance stackup waterfall (highlighting
   deterministic G_safety & delta_float outside RSS radical) + multi-process Pareto scatter plot.
"""

from __future__ import annotations

import math
from html import escape
from pathlib import Path
from typing import Any

FONT_FAMILY = "'Segoe UI', 'Microsoft YaHei', 'PingFang SC', 'Noto Sans CJK SC', Arial, sans-serif"
MONO_FONT = "'Cascadia Mono', 'Consolas', 'Courier New', monospace"


def _esc(text: Any) -> str:
    return escape(str(text), quote=True)


def _fmt(val: float, digits: int = 2) -> str:
    return f"{val:.{digits}f}"


def _dim_h(
    x1: float,
    x2: float,
    y: float,
    y_ref1: float,
    y_ref2: float,
    label: str,
    *,
    color: str = "#0f172a",
    above: bool = True,
) -> list[str]:
    """Emit ISO-style horizontal dimension line with extension lines and arrowheads."""
    if x2 < x1:
        x1, x2 = x2, x1
        y_ref1, y_ref2 = y_ref2, y_ref1
    ext_pad = -5.0 if above else 5.0
    txt_y = y - 5.0 if above else y + 13.0
    mx = (x1 + x2) / 2.0
    return [
        f'<line x1="{x1:.1f}" y1="{y_ref1:.1f}" x2="{x1:.1f}" y2="{y + ext_pad:.1f}" stroke="{color}" stroke-width="0.7" stroke-opacity="0.55"/>',
        f'<line x1="{x2:.1f}" y1="{y_ref2:.1f}" x2="{x2:.1f}" y2="{y + ext_pad:.1f}" stroke="{color}" stroke-width="0.7" stroke-opacity="0.55"/>',
        f'<line x1="{x1:.1f}" y1="{y:.1f}" x2="{x2:.1f}" y2="{y:.1f}" stroke="{color}" stroke-width="1.0" marker-start="url(#arrStart)" marker-end="url(#arrEnd)"/>',
        f'<rect x="{mx - len(label) * 3.4 - 4:.1f}" y="{txt_y - 10:.1f}" width="{len(label) * 6.8 + 8:.1f}" height="13" rx="2" fill="#f8fafc" fill-opacity="0.9"/>',
        f'<text x="{mx:.1f}" y="{txt_y:.1f}" text-anchor="middle" font-family="{MONO_FONT}" font-size="10.5" font-weight="600" fill="{color}">{_esc(label)}</text>',
    ]


def _dim_v(
    y1: float,
    y2: float,
    x: float,
    x_ref1: float,
    x_ref2: float,
    label: str,
    *,
    color: str = "#0f172a",
    left: bool = True,
) -> list[str]:
    """Emit ISO-style vertical dimension line with extension lines and rotated/side text."""
    if y2 < y1:
        y1, y2 = y2, y1
        x_ref1, x_ref2 = x_ref2, x_ref1
    ext_pad = -5.0 if left else 5.0
    my = (y1 + y2) / 2.0
    if left:
        txt = (
            f'<text x="{x - 7:.1f}" y="{my:.1f}" text-anchor="middle" '
            f'transform="rotate(-90 {x - 7:.1f} {my:.1f})" '
            f'font-family="{MONO_FONT}" font-size="10.5" font-weight="600" fill="{color}">{_esc(label)}</text>'
        )
    else:
        txt = (
            f'<text x="{x + 6:.1f}" y="{my + 3.5:.1f}" text-anchor="start" '
            f'font-family="{MONO_FONT}" font-size="10.0" font-weight="600" fill="{color}">{_esc(label)}</text>'
        )
    return [
        f'<line x1="{x_ref1:.1f}" y1="{y1:.1f}" x2="{x + ext_pad:.1f}" y2="{y1:.1f}" stroke="{color}" stroke-width="0.7" stroke-opacity="0.55"/>',
        f'<line x1="{x_ref2:.1f}" y1="{y2:.1f}" x2="{x + ext_pad:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="0.7" stroke-opacity="0.55"/>',
        f'<line x1="{x:.1f}" y1="{y1:.1f}" x2="{x:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="1.0" marker-start="url(#arrStart)" marker-end="url(#arrEnd)"/>',
        txt,
    ]


def render_orthographic_section_svg(
    board_features: dict[str, Any],
    shell_spec: dict[str, Any],
    report: dict[str, Any] | None = None,
    *,
    case_id: str | None = None,
    title: str | None = None,
) -> str:
    """Render dimensioned Top Orthographic + Z-Axis Section A-A engineering drawing as SVG XML."""
    W_SVG, H_SVG = 1280, 660
    enc = shell_spec["enclosure"]
    lip = shell_spec["split_lip"]
    fast = shell_spec.get("fastening") or {}
    th = shell_spec.get("thermal_solution") or {}
    flange = shell_spec.get("flange_mount")
    shift_x, shift_y = shell_spec["cad_origin_policy"]["pcb_center_shift_mm"]

    process = str(shell_spec["process"])
    goal = str(shell_spec["goal"])
    outer_w = float(enc["outer_width_mm"])
    outer_l = float(enc["outer_length_mm"])
    inner_w = float(enc["inner_width_mm"])
    inner_l = float(enc["inner_length_mm"])
    bw = float(enc["board_width_mm"])
    bh = float(enc["board_height_mm"])
    bt = float(enc["board_thickness_mm"])
    t_wall = float(enc["wall_thickness_mm"])
    r_outer = float(enc["outer_fillet_radius_mm"])
    r_inner = max(0.5, r_outer - t_wall)
    outer_z_min = float(enc["outer_z_min_mm"])
    outer_z_max = float(enc["outer_z_max_mm"])
    inner_z_min = float(enc["inner_z_min_mm"])
    inner_z_max = float(enc["inner_z_max_mm"])
    outer_h = float(enc["outer_height_mm"])
    parting_z = float(enc["parting_plane_z_mm"])

    lip_h = float(lip["lip_height_mm"])
    lip_clr = float(lip["lip_clearance_mm"])
    lip_tip_gap = float(lip["lip_axial_tip_gap_mm"])
    inner_lip_t = float(lip["inner_lip_thickness_mm"])
    local_rim = bool(lip.get("local_rim_thickened", False))
    rim_wall = float(lip.get("rim_wall_thickness_mm", t_wall))
    delta_out = max(0.0, rim_wall - t_wall) if local_rim else 0.0

    flange_on = isinstance(flange, dict) and bool(flange.get("enabled"))
    ear_w = float(flange.get("ear_width_mm", 0.0)) if flange_on else 0.0
    ear_l = float(flange.get("ear_length_mm", 0.0)) if flange_on else 0.0
    ear_t = float(flange.get("ear_thickness_mm", 0.0)) if flange_on else 0.0
    ear_hole_d = float(flange.get("hole_diameter_mm", 0.0)) if flange_on else 0.0

    pedestals = list(th.get("pedestals") or [])
    cooling_mode = str(th.get("cooling_mode") or "passive")
    fin_cnt = int(th.get("fin_groove_count") or 0)
    fin_depth = float(th.get("fin_groove_depth_mm") or 0.0)
    vent_cnt = int(th.get("vent_slot_count") or 0)

    c03_str = "0.000000 mm³"
    e09_str = "0.0000 mm"
    if isinstance(report, dict):
        ic = report.get("interference_check") or {}
        tri = report.get("tripartite_consistency") or {}
        if "total_interference_volume_mm3" in ic:
            c03_str = f"{float(ic['total_interference_volume_mm3']):.6f} mm³"
        if "max_abs_diff_mm" in tri:
            e09_str = f"{float(tri['max_abs_diff_mm']):.4f} mm"

    # Choose section plane Y (pass through thermal pedestals if present, else Y = 0)
    if pedestals:
        y_sec_cad = sum(float(p["center_cad_mm"][1]) for p in pedestals) / len(pedestals)
    else:
        y_sec_cad = 0.0

    # Process-specific shell styling
    if process == "cnc_alu":
        upper_fill, upper_stroke = "#dbeafe", "#1e3a8a"
        lower_fill, lower_stroke = "#e2e8f0", "#334155"
        proc_label = "CNC 6061 铝合金"
    elif process == "3d_print_nylon":
        upper_fill, upper_stroke = "#e0e7ff", "#3730a3"
        lower_fill, lower_stroke = "#f1f5f9", "#475569"
        proc_label = "SLS 尼龙 PA12-HP"
    elif process == "3d_print_resin":
        upper_fill, upper_stroke = "#ecfeff", "#155e75"
        lower_fill, lower_stroke = "#f1f5f9", "#334155"
        proc_label = "SLA 光敏树脂 9000R"
    else:
        upper_fill, upper_stroke = "#f3e8ff", "#581c87"
        lower_fill, lower_stroke = "#f1f5f9", "#334155"
        proc_label = "注塑 ABS/PC"

    svg: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W_SVG} {H_SVG}" width="{W_SVG}" height="{H_SVG}">',
        "<defs>",
        '  <marker id="arrStart" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="6" markerHeight="6" orient="auto">',
        '    <path d="M 9 2 L 1 5 L 9 8 z" fill="#0f172a"/>',
        "  </marker>",
        '  <marker id="arrEnd" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto">',
        '    <path d="M 1 2 L 9 5 L 1 8 z" fill="#0f172a"/>',
        "  </marker>",
        '  <marker id="arrBlue" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto">',
        '    <path d="M 1 2 L 9 5 L 1 8 z" fill="#1d4ed8"/>',
        "  </marker>",
        '  <marker id="arrRed" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto">',
        '    <path d="M 1 2 L 9 5 L 1 8 z" fill="#dc2626"/>',
        "  </marker>",
        '  <pattern id="hatchUpper" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">',
        f'    <rect width="8" height="8" fill="{upper_fill}"/>',
        f'    <line x1="0" y1="0" x2="0" y2="8" stroke="{upper_stroke}" stroke-width="0.7" stroke-opacity="0.32"/>',
        "  </pattern>",
        '  <pattern id="hatchLower" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">',
        f'    <rect width="8" height="8" fill="{lower_fill}"/>',
        f'    <line x1="0" y1="0" x2="0" y2="8" stroke="{lower_stroke}" stroke-width="0.7" stroke-opacity="0.32"/>',
        "  </pattern>",
        '  <pattern id="hatchTim" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(30)">',
        '    <rect width="5" height="5" fill="#60a5fa"/>',
        '    <line x1="0" y1="0" x2="0" y2="5" stroke="#1d4ed8" stroke-width="0.9" stroke-opacity="0.5"/>',
        "  </pattern>",
        "</defs>",
        # Background & outer frame
        f'<rect x="0" y="0" width="{W_SVG}" height="{H_SVG}" fill="#f8fafc"/>',
        f'<rect x="10" y="10" width="{W_SVG - 20}" height="{H_SVG - 20}" rx="8" fill="#ffffff" stroke="#cbd5e1" stroke-width="1.2"/>',
        # Header bar
        f'<rect x="10" y="10" width="{W_SVG - 20}" height="52" rx="8" fill="#0f172a"/>',
        f'<rect x="10" y="42" width="{W_SVG - 20}" height="20" fill="#0f172a"/>',
        f'<text x="26" y="34" font-family="{FONT_FAMILY}" font-size="16" font-weight="700" fill="#f8fafc">'
        f'MechEDA-Sync 工程制图 · 俯视图（XY）与 Z 向剖面（Section A-A）</text>',
        f'<text x="26" y="53" font-family="{MONO_FONT}" font-size="11" fill="#94a3b8">'
        f'{_esc(case_id or board_features["source"]["project_name"])} | {_esc(proc_label)} ({_esc(process)}/{_esc(goal)}) | '
        f'外廓 {outer_w:.2f}×{outer_l:.2f}×{outer_h:.2f} mm | C03={_esc(c03_str)} | E09={_esc(e09_str)}</text>',
        f'<text x="{W_SVG - 26}" y="42" text-anchor="end" font-family="{MONO_FONT}" font-size="11" fill="#38bdf8">UNIT: mm | 3RD ANGLE</text>',
    ]

    # =========================================================================
    # PANEL 1 (LEFT): TOP ORTHOGRAPHIC VIEW (XY)
    # =========================================================================
    p1_x0, p1_y0, p1_w, p1_h = 24.0, 74.0, 598.0, 514.0
    svg.extend(
        [
            f'<rect x="{p1_x0}" y="{p1_y0}" width="{p1_w}" height="{p1_h}" rx="6" fill="#f8fafc" stroke="#e2e8f0" stroke-width="1"/>',
            f'<text x="{p1_x0 + 14}" y="{p1_y0 + 22}" font-family="{FONT_FAMILY}" font-size="13" font-weight="700" fill="#0f172a">俯视图 · Top Plan View (XY)</text>',
            f'<text x="{p1_x0 + p1_w - 14}" y="{p1_y0 + 22}" text-anchor="end" font-family="{MONO_FONT}" font-size="10.5" fill="#64748b">PCB {bw:.1f}×{bh:.1f} mm | t={t_wall:.2f} mm</text>',
        ]
    )

    total_span_x = outer_w + 2.0 * max(delta_out, ear_w)
    total_span_y = outer_l + 2.0 * delta_out
    s_top = min((p1_w - 140.0) / total_span_x, (p1_h - 145.0) / total_span_y)
    cx1 = p1_x0 + p1_w / 2.0 + 14.0
    cy1 = p1_y0 + p1_h / 2.0 + 14.0

    def tx(x_cad: float) -> float:
        return cx1 + x_cad * s_top

    def ty(y_cad: float) -> float:
        return cy1 - y_cad * s_top  # SVG Y grows downward

    # 1a. External flanges
    if flange_on:
        for sign in (-1.0, 1.0):
            ex0 = sign * (outer_w / 2.0) if sign > 0 else -(outer_w / 2.0 + ear_w)
            svg.append(
                f'<rect x="{tx(ex0):.1f}" y="{ty(ear_l / 2.0):.1f}" width="{ear_w * s_top:.1f}" '
                f'height="{ear_l * s_top:.1f}" rx="{min(4.0, 2.0 * s_top):.1f}" '
                f'fill="{lower_fill}" stroke="{lower_stroke}" stroke-width="1.3"/>'
            )
            hx = sign * (outer_w / 2.0 + ear_w / 2.0)
            svg.append(
                f'<circle cx="{tx(hx):.1f}" cy="{ty(0.0):.1f}" r="{(ear_hole_d / 2.0) * s_top:.1f}" '
                f'fill="#ffffff" stroke="#0f172a" stroke-width="1.0"/>'
            )

    # 1b. External rim collar (if thickened)
    if delta_out > 1e-4:
        cw_col = outer_w + 2.0 * delta_out
        cl_col = outer_l + 2.0 * delta_out
        svg.append(
            f'<rect x="{tx(-cw_col / 2.0):.1f}" y="{ty(cl_col / 2.0):.1f}" '
            f'width="{cw_col * s_top:.1f}" height="{cl_col * s_top:.1f}" '
            f'rx="{(r_outer + delta_out) * s_top:.1f}" fill="#f1f5f9" stroke="#64748b" stroke-width="1.0" stroke-dasharray="4,2"/>'
        )

    # 1c. Outer shell & inner cavity
    svg.append(
        f'<rect x="{tx(-outer_w / 2.0):.1f}" y="{ty(outer_l / 2.0):.1f}" '
        f'width="{outer_w * s_top:.1f}" height="{outer_l * s_top:.1f}" '
        f'rx="{r_outer * s_top:.1f}" fill="{upper_fill}" stroke="{upper_stroke}" stroke-width="1.6"/>'
    )
    svg.append(
        f'<rect x="{tx(-inner_w / 2.0):.1f}" y="{ty(inner_l / 2.0):.1f}" '
        f'width="{inner_w * s_top:.1f}" height="{inner_l * s_top:.1f}" '
        f'rx="{r_inner * s_top:.1f}" fill="#ffffff" stroke="#64748b" stroke-width="0.9" stroke-dasharray="3,2"/>'
    )

    # 1d. PCB board rectangle
    svg.append(
        f'<rect x="{tx(-bw / 2.0):.1f}" y="{ty(bh / 2.0):.1f}" '
        f'width="{bw * s_top:.1f}" height="{bh * s_top:.1f}" '
        f'fill="#dcfce7" fill-opacity="0.88" stroke="#15803d" stroke-width="1.3"/>'
    )

    # 1e. Screw bosses, keepout rings & 45-deg ribs
    for boss in fast.get("screw_bosses") or []:
        bx, by = float(boss["center_cad_mm"][0]), float(boss["center_cad_mm"][1])
        u_od = float(boss["upper_od_mm"])
        u_id = float(boss["upper_id_mm"])
        r_ko = u_od / 2.0 + 0.80
        px, py = tx(bx), ty(by)
        svg.append(
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{r_ko * s_top:.1f}" fill="#fef3c7" fill-opacity="0.45" '
            f'stroke="#d97706" stroke-width="0.9" stroke-dasharray="3,2"/>'
        )
        # 4 stiffening rib ticks
        if int(boss.get("rib_count", 0)) >= 4:
            rib_r = (u_od / 2.0 + 1.6) * s_top
            for dxr, dyr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                svg.append(
                    f'<line x1="{px + dxr * (u_od / 2.0) * s_top:.1f}" y1="{py + dyr * (u_od / 2.0) * s_top:.1f}" '
                    f'x2="{px + dxr * rib_r:.1f}" y2="{py + dyr * rib_r:.1f}" stroke="#475569" stroke-width="1.6"/>'
                )
        svg.append(
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{(u_od / 2.0) * s_top:.1f}" fill="#cbd5e1" stroke="#334155" stroke-width="1.0"/>'
        )
        svg.append(
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{(u_id / 2.0) * s_top:.1f}" fill="#ffffff" stroke="#0f172a" stroke-width="0.9"/>'
        )

    # 1f. Components + thermal pedestal footprints
    ped_des_set = {str(p["designator"]) for p in pedestals}
    heat_des_set = {str(s["designator"]) for s in (th.get("sources") or [])}
    for comp in board_features.get("components") or []:
        b2 = comp["bbox_2d_mm"]
        x0_c = float(b2["xmin"]) + shift_x
        x1_c = float(b2["xmax"]) + shift_x
        y0_c = float(b2["ymin"]) + shift_y
        y1_c = float(b2["ymax"]) + shift_y
        des = str(comp["designator"])
        is_conn = bool(comp.get("is_connector"))
        is_heat = des in ped_des_set or des in heat_des_set
        if is_heat:
            c_fill, c_stroke = "#ffedd5", "#ea580c"
        elif is_conn:
            c_fill, c_stroke = "#ccfbf1", "#0f766e"
        else:
            c_fill, c_stroke = "#e2e8f0", "#475569"
        rw = max(4.0, (x1_c - x0_c) * s_top)
        rh = max(4.0, (y1_c - y0_c) * s_top)
        rx_pos = tx(x0_c)
        ry_pos = ty(y1_c)
        svg.append(
            f'<rect x="{rx_pos:.1f}" y="{ry_pos:.1f}" width="{rw:.1f}" height="{rh:.1f}" rx="1.5" '
            f'fill="{c_fill}" stroke="{c_stroke}" stroke-width="1.1"/>'
        )
        svg.append(
            f'<text x="{rx_pos + rw / 2.0:.1f}" y="{ry_pos + rh / 2.0 + 3.2:.1f}" text-anchor="middle" '
            f'font-family="{MONO_FONT}" font-size="8.8" font-weight="700" fill="#0f172a">{_esc(des)}</text>'
        )

    # Highlight thermal pedestal / TIM pad footprints in blue dashed outline
    for ped in pedestals:
        px_c, py_c = float(ped["center_cad_mm"][0]), float(ped["center_cad_mm"][1])
        pw, pl = float(ped["width_mm"]), float(ped["length_mm"])
        svg.append(
            f'<rect x="{tx(px_c - pw / 2.0):.1f}" y="{ty(py_c + pl / 2.0):.1f}" '
            f'width="{pw * s_top:.1f}" height="{pl * s_top:.1f}" rx="2" '
            f'fill="#3b82f6" fill-opacity="0.22" stroke="#1d4ed8" stroke-width="1.3" stroke-dasharray="3,2"/>'
        )

    # 1g. Cutout wall openings on top plan view
    for cut in shell_spec.get("cutouts") or []:
        face = cut["access_face"]
        u_c = float(cut["center_on_face_cad_mm"][0])
        cw_c = float(cut["cutout_width_mm"])
        if face in ("west", "east"):
            x_w = -outer_w / 2.0 - delta_out if face == "west" else inner_w / 2.0
            span_t = (t_wall + delta_out) * s_top
            svg.append(
                f'<rect x="{tx(x_w):.1f}" y="{ty(u_c + cw_c / 2.0):.1f}" width="{span_t:.1f}" '
                f'height="{cw_c * s_top:.1f}" fill="#fef2f2" stroke="#dc2626" stroke-width="1.0"/>'
            )
        elif face in ("north", "south"):
            y_w = outer_l / 2.0 + delta_out if face == "north" else -inner_l / 2.0
            span_t = (t_wall + delta_out) * s_top
            svg.append(
                f'<rect x="{tx(u_c - cw_c / 2.0):.1f}" y="{ty(y_w):.1f}" width="{cw_c * s_top:.1f}" '
                f'height="{span_t:.1f}" fill="#fef2f2" stroke="#dc2626" stroke-width="1.0"/>'
            )

    # 1h. Section line A — A
    y_sec_px = ty(y_sec_cad)
    x_sec_l = tx(-total_span_x / 2.0) - 24.0
    x_sec_r = tx(total_span_x / 2.0) + 24.0
    svg.extend(
        [
            f'<line x1="{x_sec_l:.1f}" y1="{y_sec_px:.1f}" x2="{x_sec_r:.1f}" y2="{y_sec_px:.1f}" '
            f'stroke="#dc2626" stroke-width="1.3" stroke-dasharray="10,4,2,4"/>',
            f'<line x1="{x_sec_l + 4:.1f}" y1="{y_sec_px:.1f}" x2="{x_sec_l + 4:.1f}" y2="{y_sec_px - 16:.1f}" stroke="#dc2626" stroke-width="1.6" marker-end="url(#arrRed)"/>',
            f'<line x1="{x_sec_r - 4:.1f}" y1="{y_sec_px:.1f}" x2="{x_sec_r - 4:.1f}" y2="{y_sec_px - 16:.1f}" stroke="#dc2626" stroke-width="1.6" marker-end="url(#arrRed)"/>',
            f'<text x="{x_sec_l + 4:.1f}" y="{y_sec_px - 20:.1f}" text-anchor="middle" font-family="{MONO_FONT}" font-size="11.5" font-weight="700" fill="#dc2626">A</text>',
            f'<text x="{x_sec_r - 4:.1f}" y="{y_sec_px - 20:.1f}" text-anchor="middle" font-family="{MONO_FONT}" font-size="11.5" font-weight="700" fill="#dc2626">A</text>',
        ]
    )

    # 1i. Top view dimensions
    svg.extend(
        _dim_h(
            tx(-outer_w / 2.0),
            tx(outer_w / 2.0),
            ty(outer_l / 2.0) - 34.0,
            ty(outer_l / 2.0),
            ty(outer_l / 2.0),
            f"W_out = {outer_w:.2f}",
            above=True,
        )
    )
    svg.extend(
        _dim_h(
            tx(-bw / 2.0),
            tx(bw / 2.0),
            ty(-outer_l / 2.0) + 32.0,
            ty(-bh / 2.0),
            ty(-bh / 2.0),
            f"W_pcb = {bw:.2f}",
            color="#15803d",
            above=False,
        )
    )
    svg.extend(
        _dim_v(
            ty(outer_l / 2.0),
            ty(-outer_l / 2.0),
            tx(-total_span_x / 2.0) - 34.0,
            tx(-outer_w / 2.0),
            tx(-outer_w / 2.0),
            f"L_out = {outer_l:.2f}",
            left=True,
        )
    )

    # =========================================================================
    # PANEL 2 (RIGHT): Z-AXIS SECTION A-A (X-Z PLANE)
    # =========================================================================
    p2_x0, p2_y0, p2_w, p2_h = 638.0, 74.0, 618.0, 514.0
    sx_sec = (p2_w - 155.0) / total_span_x
    # Magnify Z slightly (up to 3.2x) so micro-features (stepped lip, TIM pad, PCB 1.6mm) are crystal clear
    target_z_px = 235.0
    sz_sec = min(target_z_px / max(outer_h, 6.0), sx_sec * 3.2)
    z_mag = sz_sec / sx_sec

    svg.extend(
        [
            f'<rect x="{p2_x0}" y="{p2_y0}" width="{p2_w}" height="{p2_h}" rx="6" fill="#f8fafc" stroke="#e2e8f0" stroke-width="1"/>',
            f'<text x="{p2_x0 + 14}" y="{p2_y0 + 22}" font-family="{FONT_FAMILY}" font-size="13" font-weight="700" fill="#0f172a">Z 向中心剖面 · Section A-A (X-Z)</text>',
            f'<text x="{p2_x0 + p2_w - 14}" y="{p2_y0 + 22}" text-anchor="end" font-family="{MONO_FONT}" font-size="10.5" fill="#64748b">H_out={outer_h:.2f} mm | Z放大 {z_mag:.1f}×</text>',
        ]
    )

    cx2 = p2_x0 + (p2_w - 75.0) / 2.0 + 10.0
    z_mid = (outer_z_min + outer_z_max) / 2.0
    cy2 = p2_y0 + p2_h / 2.0 + 12.0

    def sx(x_cad: float) -> float:
        return cx2 + x_cad * sx_sec

    def sz(z_cad: float) -> float:
        return cy2 - (z_cad - z_mid) * sz_sec  # Z grows upward

    def _poly_pts(pts: list[tuple[float, float]]) -> str:
        return " ".join(f"{sx(x):.1f},{sz(z):.1f}" for x, z in pts)

    # 2a. Upper shell left & right walls + roof + female lip groove + optional rim collar
    col_x = outer_w / 2.0 + delta_out
    z_col_top = min(outer_z_max - 0.9, parting_z + lip_h + 1.2)
    z_col_bot = max(outer_z_min + 0.9, parting_z - 2.2)
    fem_x = inner_w / 2.0 + inner_lip_t + lip_clr
    edge_fin = enc.get("top_bottom_edge_finish") or {}
    ch_sz = min(float(edge_fin.get("size_mm", 0.0)), 0.8) if edge_fin.get("style", "none") != "none" else 0.0

    upper_pts: list[tuple[float, float]] = [
        (-outer_w / 2.0 + ch_sz, outer_z_max),
        (outer_w / 2.0 - ch_sz, outer_z_max),
        (outer_w / 2.0, outer_z_max - ch_sz),
    ]
    if delta_out > 1e-4:
        upper_pts.extend([(outer_w / 2.0, z_col_top), (col_x, z_col_top - min(delta_out, 0.5)), (col_x, parting_z)])
    else:
        upper_pts.append((outer_w / 2.0, parting_z))
    upper_pts.extend(
        [
            (fem_x, parting_z),
            (fem_x, parting_z + lip_h),
            (inner_w / 2.0, parting_z + lip_h),
            (inner_w / 2.0, inner_z_max),
            (-inner_w / 2.0, inner_z_max),
            (-inner_w / 2.0, parting_z + lip_h),
            (-fem_x, parting_z + lip_h),
            (-fem_x, parting_z),
        ]
    )
    if delta_out > 1e-4:
        upper_pts.extend([(-col_x, parting_z), (-col_x, z_col_top - min(delta_out, 0.5)), (-outer_w / 2.0, z_col_top)])
    else:
        upper_pts.append((-outer_w / 2.0, parting_z))
    upper_pts.append((-outer_w / 2.0, outer_z_max - ch_sz))

    svg.append(
        f'<polygon points="{_poly_pts(upper_pts)}" fill="url(#hatchUpper)" stroke="{upper_stroke}" stroke-width="1.6" stroke-linejoin="round"/>'
    )

    # 2b. Outer roof blind fin grooves (cnc_alu) OR through vent slots (plastic thermal_coupled)
    if cooling_mode == "conduction_pedestal" and fin_cnt > 0 and fin_depth >= 0.2:
        g_w, g_pitch = 2.0, 4.0
        max_fit = max(0, int((inner_w - 6.0) // g_pitch))
        eff_cnt = min(fin_cnt, max_fit)
        start_x = -0.5 * (eff_cnt - 1) * g_pitch
        for idx in range(eff_cnt):
            gx = start_x + idx * g_pitch
            svg.append(
                f'<rect x="{sx(gx - g_w / 2.0):.1f}" y="{sz(outer_z_max) - 0.5:.1f}" '
                f'width="{g_w * sx_sec:.1f}" height="{fin_depth * sz_sec + 0.5:.1f}" '
                f'fill="#f8fafc" stroke="{upper_stroke}" stroke-width="0.9"/>'
            )
    elif vent_cnt > 0:
        v_w = float(th.get("vent_slot_width_mm") or 2.0)
        v_rib = float(th.get("vent_rib_width_mm") or 2.0)
        pitch = v_w + v_rib
        start_x = -0.5 * (vent_cnt - 1) * pitch
        for idx in range(vent_cnt):
            vx = start_x + idx * pitch
            svg.append(
                f'<rect x="{sx(vx - v_w / 2.0):.1f}" y="{sz(outer_z_max) - 0.5:.1f}" '
                f'width="{v_w * sx_sec:.1f}" height="{t_wall * sz_sec + 1.0:.1f}" '
                f'fill="#f8fafc" stroke="{upper_stroke}" stroke-width="0.8"/>'
            )

    # 2c. Downward thermal pedestals (integral with upper shell) + compressed blue TIM pads!
    for ped in pedestals:
        px_c = float(ped["center_cad_mm"][0])
        pw = float(ped["width_mm"])
        bot_z = float(ped["bottom_z_mm"])
        comp_top = float(ped["comp_top_z_mm"])
        # Integral metallic pedestal protruding downward from inner_z_max to bot_z
        svg.append(
            f'<rect x="{sx(px_c - pw / 2.0):.1f}" y="{sz(inner_z_max) - 0.5:.1f}" '
            f'width="{pw * sx_sec:.1f}" height="{(inner_z_max - bot_z) * sz_sec + 0.5:.1f}" '
            f'fill="url(#hatchUpper)" stroke="{upper_stroke}" stroke-width="1.5"/>'
        )
        # Cover internal seam line at inner_z_max so pedestal reads as unified machined CNC body
        svg.append(
            f'<line x1="{sx(px_c - pw / 2.0) + 1.0:.1f}" y1="{sz(inner_z_max):.1f}" '
            f'x2="{sx(px_c + pw / 2.0) - 1.0:.1f}" y2="{sz(inner_z_max):.1f}" stroke="{upper_fill}" stroke-width="2.2"/>'
        )
        # Compressed blue TIM thermal pad directly between comp_top and pedestal bottom_z
        if bot_z > comp_top + 0.05:
            svg.append(
                f'<rect x="{sx(px_c - pw / 2.0) + 1.0:.1f}" y="{sz(bot_z):.1f}" '
                f'width="{max(4.0, pw * sx_sec - 2.0):.1f}" height="{(bot_z - comp_top) * sz_sec:.1f}" '
                f'fill="url(#hatchTim)" stroke="#1d4ed8" stroke-width="1.4"/>'
            )

    # 2d. Lower shell cross-section + male stepped lip + optional external rim collar + flanges
    male_h = max(0.4, lip_h - lip_tip_gap)
    male_x = inner_w / 2.0 + inner_lip_t
    lead = min(float(lip.get("lip_lead_chamfer_mm", 0.30)), inner_lip_t * 0.35, male_h * 0.40)

    lower_pts: list[tuple[float, float]] = [
        (-outer_w / 2.0 + ch_sz, outer_z_min),
        (outer_w / 2.0 - ch_sz, outer_z_min),
        (outer_w / 2.0, outer_z_min + ch_sz),
    ]
    if delta_out > 1e-4:
        lower_pts.extend([(outer_w / 2.0, z_col_bot), (col_x, z_col_bot + min(delta_out, 0.5)), (col_x, parting_z)])
    else:
        lower_pts.append((outer_w / 2.0, parting_z))
    lower_pts.extend(
        [
            (male_x, parting_z),
            (male_x, parting_z + male_h - lead),
            (male_x - lead, parting_z + male_h),
            (inner_w / 2.0, parting_z + male_h),
            (inner_w / 2.0, inner_z_min),
            (-inner_w / 2.0, inner_z_min),
            (-inner_w / 2.0, parting_z + male_h),
            (-male_x + lead, parting_z + male_h),
            (-male_x, parting_z + male_h - lead),
            (-male_x, parting_z),
        ]
    )
    if delta_out > 1e-4:
        lower_pts.extend([(-col_x, parting_z), (-col_x, z_col_bot + min(delta_out, 0.5)), (-outer_w / 2.0, z_col_bot)])
    else:
        lower_pts.append((-outer_w / 2.0, parting_z))
    lower_pts.append((-outer_w / 2.0, outer_z_min + ch_sz))

    svg.append(
        f'<polygon points="{_poly_pts(lower_pts)}" fill="url(#hatchLower)" stroke="{lower_stroke}" stroke-width="1.6" stroke-linejoin="round"/>'
    )

    if flange_on:
        for sign in (-1.0, 1.0):
            ex0 = outer_w / 2.0 if sign > 0 else -(outer_w / 2.0 + ear_w)
            svg.append(
                f'<rect x="{sx(ex0):.1f}" y="{sz(outer_z_min + ear_t):.1f}" width="{ear_w * sx_sec:.1f}" '
                f'height="{ear_t * sz_sec:.1f}" fill="url(#hatchLower)" stroke="{lower_stroke}" stroke-width="1.4"/>'
            )
            hx = sign * (outer_w / 2.0 + ear_w / 2.0)
            svg.append(
                f'<rect x="{sx(hx - ear_hole_d / 2.0):.1f}" y="{sz(outer_z_min + ear_t):.1f}" '
                f'width="{ear_hole_d * sx_sec:.1f}" height="{ear_t * sz_sec:.1f}" fill="#f8fafc" stroke="#0f172a" stroke-width="0.9"/>'
            )

    # 2e. Projected screw bosses + 45-deg stiffening ribs (two representative X columns)
    seen_bx: list[float] = []
    for boss in fast.get("screw_bosses") or []:
        bx = float(boss["center_cad_mm"][0])
        if any(abs(bx - ox) < 1.0 for ox in seen_bx):
            continue
        seen_bx.append(bx)
        u_od = float(boss["upper_od_mm"])
        u_id = float(boss["upper_id_mm"])
        l_od = float(boss["lower_od_mm"])
        l_id = float(boss["lower_id_mm"])
        # Upper boss & pilot bore (subtle projected background layer)
        svg.append(
            f'<rect x="{sx(bx - u_od / 2.0):.1f}" y="{sz(inner_z_max):.1f}" width="{u_od * sx_sec:.1f}" '
            f'height="{(inner_z_max - bt) * sz_sec:.1f}" fill="{upper_fill}" fill-opacity="0.55" '
            f'stroke="{upper_stroke}" stroke-width="1.0" stroke-dasharray="3,2"/>'
        )
        svg.append(
            f'<rect x="{sx(bx - u_id / 2.0):.1f}" y="{sz(inner_z_max - 0.5):.1f}" width="{u_id * sx_sec:.1f}" '
            f'height="{max(0.5, inner_z_max - bt - 0.5) * sz_sec:.1f}" fill="#ffffff" fill-opacity="0.85" '
            f'stroke="#64748b" stroke-width="0.8" stroke-dasharray="2,2"/>'
        )
        # 45-deg triangular stiffening ribs flanking upper boss
        rib_leg = min(2.0, max(0.8, (inner_z_max - bt) * 0.45))
        for rsign in (-1.0, 1.0):
            x_base = bx + rsign * (u_od / 2.0)
            x_tip = bx + rsign * (u_od / 2.0 + rib_leg)
            rib_pts = [(x_base, inner_z_max), (x_tip, inner_z_max), (x_base, inner_z_max - rib_leg)]
            svg.append(
                f'<polygon points="{_poly_pts(rib_pts)}" fill="{upper_fill}" fill-opacity="0.65" '
                f'stroke="{upper_stroke}" stroke-width="0.9"/>'
            )
        # Lower standoff, through clearance bore & bottom counterbore
        cbore_d = float(boss.get("cbore_dia_mm", l_id + 1.8))
        cbore_dep = max(0.0, t_wall - 1.2)
        if inner_z_min < 0.0:
            svg.append(
                f'<rect x="{sx(bx - l_od / 2.0):.1f}" y="{sz(0.0):.1f}" width="{l_od * sx_sec:.1f}" '
                f'height="{(0.0 - inner_z_min) * sz_sec:.1f}" fill="{lower_fill}" fill-opacity="0.65" '
                f'stroke="{lower_stroke}" stroke-width="1.0" stroke-dasharray="3,2"/>'
            )
        svg.append(
            f'<rect x="{sx(bx - l_id / 2.0):.1f}" y="{sz(0.0):.1f}" width="{l_id * sx_sec:.1f}" '
            f'height="{(0.0 - outer_z_min) * sz_sec:.1f}" fill="#ffffff" fill-opacity="0.82" '
            f'stroke="#64748b" stroke-width="0.75" stroke-dasharray="2,2"/>'
        )
        if cbore_dep >= 0.4:
            svg.append(
                f'<rect x="{sx(bx - cbore_d / 2.0):.1f}" y="{sz(outer_z_min + cbore_dep):.1f}" '
                f'width="{cbore_d * sx_sec:.1f}" height="{cbore_dep * sz_sec:.1f}" '
                f'fill="#ffffff" fill-opacity="0.90" stroke="#475569" stroke-width="0.8" stroke-dasharray="2,1.5"/>'
            )
        svg.append(
            f'<line x1="{sx(bx):.1f}" y1="{sz(outer_z_max) - 4:.1f}" x2="{sx(bx):.1f}" y2="{sz(outer_z_min) + 4:.1f}" '
            f'stroke="#64748b" stroke-width="0.7" stroke-dasharray="6,3,1.5,3"/>'
        )

    # 2f. PCB substrate (Z in [0, bt])
    svg.append(
        f'<rect x="{sx(-bw / 2.0):.1f}" y="{sz(bt):.1f}" width="{bw * sx_sec:.1f}" '
        f'height="{bt * sz_sec:.1f}" fill="#22c55e" stroke="#14532d" stroke-width="1.3"/>'
    )

    # 2g. Components projected onto X-Z section (prioritize heat sources & side connectors)
    comps_sorted = sorted(
        board_features.get("components") or [],
        key=lambda c: (
            2 if (c["designator"] in ped_des_set or c["designator"] in heat_des_set) else (1 if c.get("is_connector") else 0),
            float(c["height_mm"]),
        ),
    )
    for comp in comps_sorted:
        b3 = comp["bbox_3d_mm"]
        x0_c = float(b3["xmin"]) + shift_x
        x1_c = float(b3["xmax"]) + shift_x
        z0_c = float(b3["zmin"])
        z1_c = float(b3["zmax"])
        des = str(comp["designator"])
        is_heat = des in ped_des_set or des in heat_des_set
        is_conn = bool(comp.get("is_connector"))
        # Include components near section plane Y, or any heat source / west-east connector
        yc_mid = (float(b3["ymin"]) + float(b3["ymax"])) / 2.0 + shift_y
        if not is_heat and not is_conn and abs(yc_mid - y_sec_cad) > 12.0:
            continue
        if is_heat:
            cf, cs = "#fb923c", "#9a3412"
        elif is_conn:
            cf, cs = "#5eead4", "#0f766e"
        else:
            cf, cs = "#cbd5e1", "#475569"
        w_px = max(4.0, (x1_c - x0_c) * sx_sec)
        h_px = max(3.0, (z1_c - z0_c) * sz_sec)
        svg.append(
            f'<rect x="{sx(x0_c):.1f}" y="{sz(z1_c):.1f}" width="{w_px:.1f}" height="{h_px:.1f}" '
            f'rx="1.2" fill="{cf}" stroke="{cs}" stroke-width="1.1"/>'
        )
        if w_px >= 16.0 or is_heat or is_conn:
            svg.append(
                f'<text x="{sx((x0_c + x1_c) / 2.0):.1f}" y="{sz((z0_c + z1_c) / 2.0) + 3.2:.1f}" '
                f'text-anchor="middle" font-family="{MONO_FONT}" font-size="8.8" font-weight="700" fill="#0f172a">{_esc(des)}</text>'
            )

    # 2h. Side wall cutouts on west/east faces (anchored cleanly to main outer wall profile, never floating)
    for cut in shell_spec.get("cutouts") or []:
        face = cut["access_face"]
        if face not in ("west", "east"):
            continue
        zc = float(cut["center_on_face_cad_mm"][1])
        ch_c = float(cut["cutout_height_mm"])
        flare = float(cut.get("entry_chamfer_mm", 0.40))
        z_lo = max(outer_z_min + ch_sz + 0.2, zc - ch_c / 2.0)
        z_hi = min(outer_z_max - ch_sz - 0.2, zc + ch_c / 2.0)
        z_lo_fl = max(outer_z_min + ch_sz, z_lo - flare)
        z_hi_fl = min(outer_z_max - ch_sz, z_hi + flare)
        if face == "west":
            x_in, x_out = -inner_w / 2.0, -outer_w / 2.0
            flare_pts = [
                (x_in, z_lo),
                (x_out + flare, z_lo),
                (x_out, z_lo_fl),
                (x_out, z_hi_fl),
                (x_out + flare, z_hi),
                (x_in, z_hi),
            ]
        else:
            x_in, x_out = inner_w / 2.0, outer_w / 2.0
            flare_pts = [
                (x_in, z_lo),
                (x_out - flare, z_lo),
                (x_out, z_lo_fl),
                (x_out, z_hi_fl),
                (x_out - flare, z_hi),
                (x_in, z_hi),
            ]
        svg.append(
            f'<polygon points="{_poly_pts(flare_pts)}" fill="#f8fafc" stroke="#dc2626" stroke-width="1.1"/>'
        )
        recess = cut.get("overmold_recess_mm")
        if isinstance(recess, dict) and recess.get("enabled"):
            r_dep = min(float(recess["depth_mm"]), max(0.3, t_wall - 0.6))
            r_h = float(recess["height_mm"])
            r_zc = float((recess.get("center_on_face_cad_mm") or [0.0, zc])[1])
            rz_lo = max(outer_z_min + ch_sz + 0.3, r_zc - r_h / 2.0)
            rz_hi = min(outer_z_max - ch_sz - 0.3, r_zc + r_h / 2.0)
            if rz_hi > rz_lo + 0.5:
                rx0 = -outer_w / 2.0 if face == "west" else (outer_w / 2.0 - r_dep)
                svg.append(
                    f'<rect x="{sx(rx0):.1f}" y="{sz(rz_hi):.1f}" '
                    f'width="{r_dep * sx_sec:.1f}" height="{(rz_hi - rz_lo) * sz_sec:.1f}" '
                    f'fill="#fef2f2" fill-opacity="0.72" stroke="#dc2626" stroke-width="0.9" stroke-dasharray="2,1.5"/>'
                )

    # 2i. Smart engineering callouts on Section A-A
    # Top callout: thermal pedestals & fins OR vent slots OR compact clearance
    if cooling_mode == "conduction_pedestal" and pedestals:
        p0 = pedestals[0]
        p0x = float(p0["center_cad_mm"][0])
        p0_bot = float(p0["bottom_z_mm"])
        p0_top = float(p0["comp_top_z_mm"])
        tim_t = float(p0["tim_compressed_mm"])
        # Leader 1: Pedestal + blind fin grooves
        svg.extend(
            [
                f'<line x1="{sx(p0x):.1f}" y1="{sz(outer_z_max) - 34:.1f}" x2="{sx(p0x):.1f}" y2="{sz((inner_z_max + p0_bot) / 2.0):.1f}" stroke="#1e3a8a" stroke-width="1.0" marker-end="url(#arrBlue)"/>',
                f'<text x="{sx(p0x):.1f}" y="{sz(outer_z_max) - 40:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.5" font-weight="700" fill="#1e3a8a">'
                f'CNC 导热凸台 + 外顶盲槽鳍片 ({fin_cnt}×{fin_depth:.1f}mm)</text>',
                # Leader 2: Compressed blue TIM pad
                f'<line x1="{sx(p0x + 18.0):.1f}" y1="{sz(outer_z_min) + 56:.1f}" x2="{sx(p0x):.1f}" y2="{sz((p0_bot + p0_top) / 2.0):.1f}" stroke="#1d4ed8" stroke-width="1.1" marker-end="url(#arrBlue)"/>',
                f'<rect x="{sx(p0x + 18.0) - 96:.1f}" y="{sz(outer_z_min) + 58:.1f}" width="212" height="20" rx="4" fill="#eff6ff" stroke="#3b82f6" stroke-width="1.0"/>',
                f'<text x="{sx(p0x + 18.0) + 10:.1f}" y="{sz(outer_z_min) + 72:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.5" font-weight="700" fill="#1d4ed8">'
                f'蓝色导热垫 TIM 压紧 {tim_t:.2f} mm (25%)</text>',
            ]
        )
    else:
        top_clr = float(shell_spec["clearances_mm"]["top_z_mm"])
        svg.append(
            f'<text x="{cx2:.1f}" y="{sz(outer_z_max) - 24:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.5" font-weight="600" fill="#334155">'
            f'顶部安全净距 Z_top = {top_clr:.2f} mm | 主壁厚 t = {t_wall:.2f} mm</text>'
        )

    # Stepped lip callout on left rim
    lip_lbl = (
        f"阶梯止口 h={lip_h:.1f} / 隙{lip_clr:.2f}mm"
        + (f" (+外腰线 {rim_wall:.1f}mm)" if local_rim else "")
    )
    svg.extend(
        [
            f'<line x1="{p2_x0 + 115:.1f}" y1="{sz(outer_z_min) + 34:.1f}" x2="{sx(-male_x):.1f}" y2="{sz(parting_z + male_h / 2.0):.1f}" stroke="#0f172a" stroke-width="0.9" marker-end="url(#arrEnd)"/>',
            f'<text x="{p2_x0 + 16:.1f}" y="{sz(outer_z_min) + 46:.1f}" font-family="{FONT_FAMILY}" font-size="10.0" font-weight="600" fill="#0f172a">{_esc(lip_lbl)}</text>',
        ]
    )

    # Boss + 45 deg rib callout on top-right
    if seen_bx:
        bx_ref = max(seen_bx)
        svg.extend(
            [
                f'<line x1="{sx(bx_ref) - 10:.1f}" y1="{sz(outer_z_max) - 18:.1f}" x2="{sx(bx_ref):.1f}" y2="{sz(inner_z_max - 1.0):.1f}" stroke="#475569" stroke-width="0.9" marker-end="url(#arrEnd)"/>',
                f'<text x="{sx(bx_ref) - 14:.1f}" y="{sz(outer_z_max) - 20:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="9.8" font-weight="600" fill="#475569">螺丝柱 + 45°斜肋</text>',
            ]
        )

    # 2j. Vertical Z dimensions on right margin of Section A-A
    dim_x_right = sx(total_span_x / 2.0) + 18.0
    svg.extend(
        _dim_v(
            sz(outer_z_max),
            sz(outer_z_min),
            dim_x_right + 36.0,
            sx(outer_w / 2.0),
            sx(outer_w / 2.0),
            f"H={outer_h:.2f}",
            left=False,
        )
    )
    svg.extend(
        _dim_v(
            sz(bt),
            sz(0.0),
            dim_x_right,
            sx(bw / 2.0),
            sx(bw / 2.0),
            f"PCB {bt:.1f}",
            color="#15803d",
            left=False,
        )
    )

    # =========================================================================
    # LEGEND FOOTER BAR
    # =========================================================================
    ly = 606.0
    svg.append(f'<rect x="24" y="{ly - 10}" width="{W_SVG - 48}" height="38" rx="6" fill="#f1f5f9" stroke="#e2e8f0" stroke-width="1"/>')
    legend_items = [
        ("url(#hatchUpper)", upper_stroke, "上壳 Upper Shell"),
        ("url(#hatchLower)", lower_stroke, "下壳 Lower Shell"),
        ("#22c55e", "#14532d", "PCB 基材 FR4"),
        ("#fb923c", "#9a3412", "核心热源器件"),
        ("url(#hatchTim)", "#1d4ed8", "压缩导热垫 TIM (25%)"),
        ("#5eead4", "#0f766e", "贴边连接器 / 45°开孔"),
        ("#fef3c7", "#d97706", "螺丝柱防压碎禁布环"),
    ]
    lx = 40.0
    for fill_c, strk_c, lbl in legend_items:
        svg.append(f'<rect x="{lx:.1f}" y="{ly:.1f}" width="16" height="12" rx="2" fill="{fill_c}" stroke="{strk_c}" stroke-width="1.1"/>')
        svg.append(f'<text x="{lx + 22:.1f}" y="{ly + 10:.1f}" font-family="{FONT_FAMILY}" font-size="11" fill="#1e293b">{_esc(lbl)}</text>')
        lbl_px = sum((11.4 if ord(ch) > 127 else 6.4) for ch in lbl)
        lx += 22.0 + lbl_px + 20.0

    svg.append("</svg>")
    return "\n".join(svg)


def render_tolerance_and_pareto_svg(
    shell_spec: dict[str, Any],
    pareto_report: dict[str, Any],
    *,
    case_id: str | None = None,
) -> str:
    """Render C01 WC/RSS tolerance stackup waterfall + multi-process Pareto frontier scatter SVG."""
    W_SVG, H_SVG = 1280, 560
    ts = shell_spec["tolerance_stackup"]
    datum_mode = str(ts["datum_mode"])
    g_safe = float(ts["G_safety_mm"])
    det_terms: dict[str, float] = {k: float(v) for k, v in (ts.get("deterministic_terms_mm") or {}).items()}
    rss_terms: dict[str, float] = {k: float(v) for k, v in (ts.get("rss_terms_mm") or {}).items()}
    g0_wc = float(ts["G0_wc_mm"])
    g0_rss = float(ts["G0_rss_mm"])
    g0_sel = float(ts["selected_half_clearance_mm"])
    sel_mode = str(ts["selected_mode"])
    target_cand_id = f"{shell_spec['process']}__{shell_spec['goal']}"

    p_sum = pareto_report.get("summary") or {}
    cands = list(pareto_report.get("candidates") or [])

    svg: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W_SVG} {H_SVG}" width="{W_SVG}" height="{H_SVG}">',
        f'<rect x="0" y="0" width="{W_SVG}" height="{H_SVG}" fill="#f8fafc"/>',
        f'<rect x="10" y="10" width="{W_SVG - 20}" height="{H_SVG - 20}" rx="8" fill="#ffffff" stroke="#cbd5e1" stroke-width="1.2"/>',
        # Header
        f'<rect x="10" y="10" width="{W_SVG - 20}" height="52" rx="8" fill="#0f172a"/>',
        f'<rect x="10" y="42" width="{W_SVG - 20}" height="20" fill="#0f172a"/>',
        f'<text x="26" y="34" font-family="{FONT_FAMILY}" font-size="16" font-weight="700" fill="#f8fafc">'
        f'MechEDA-Sync 量化求解看板 · C01 公差堆叠瀑布图 &amp; 4 维 Pareto 多工艺前沿</text>',
        f'<text x="26" y="53" font-family="{MONO_FONT}" font-size="11" fill="#94a3b8">'
        f'{_esc(case_id or target_cand_id)} | datum={_esc(datum_mode)} | WC={g0_wc:.3f}mm / RSS={g0_rss:.3f}mm | '
        f'候选 {p_sum.get("total_candidates", len(cands))} 项 (可行 {p_sum.get("feasible_count", 0)} / 否决 {p_sum.get("vetoed_count", 0)})</text>',
    ]

    # =========================================================================
    # PANEL 1 (LEFT): C01 TOLERANCE STACKUP WATERFALL (WC vs RSS)
    # =========================================================================
    p1_x0, p1_y0, p1_w, p1_h = 24.0, 74.0, 588.0, 462.0
    svg.extend(
        [
            f'<rect x="{p1_x0}" y="{p1_y0}" width="{p1_w}" height="{p1_h}" rx="6" fill="#f8fafc" stroke="#e2e8f0" stroke-width="1"/>',
            f'<text x="{p1_x0 + 16}" y="{p1_y0 + 24}" font-family="{FONT_FAMILY}" font-size="13.5" font-weight="700" fill="#0f172a">C01 分基准公差堆叠瀑布（Worst-Case vs RSS）</text>',
            f'<rect x="{p1_x0 + 16}" y="{p1_y0 + 36}" width="{p1_w - 32}" height="44" rx="5" fill="#eff6ff" stroke="#bfdbfe" stroke-width="1"/>',
            f'<text x="{p1_x0 + 26}" y="{p1_y0 + 54}" font-family="{MONO_FONT}" font-size="10.5" fill="#1e3a8a">G0_wc  = G_safety + Δ_float + Σ|Δ_i|    = {g0_wc:.3f} mm</text>',
            f'<text x="{p1_x0 + 26}" y="{p1_y0 + 71}" font-family="{MONO_FONT}" font-size="10.5" fill="#1e3a8a">G0_rss = G_safety + Δ_float + √(ΣΔ_i²) = {g0_rss:.3f} mm  (Δ_float 永不入根号)</text>',
        ]
    )

    bar_x0 = p1_x0 + 96.0
    bar_max_w = p1_w - 175.0
    max_tol = max(g0_wc, g0_rss, g0_sel, 0.5) * 1.15
    rss_colors = ["#6366f1", "#3b82f6", "#8b5cf6", "#06b6d4", "#ec4899"]

    # Grid lines for tolerance axis
    grid_y_top = p1_y0 + 96.0
    grid_y_bot = p1_y0 + 228.0
    for step_idx in range(6):
        v = (max_tol / 5.0) * step_idx
        gx = bar_x0 + (v / max_tol) * bar_max_w
        svg.append(f'<line x1="{gx:.1f}" y1="{grid_y_top:.1f}" x2="{gx:.1f}" y2="{grid_y_bot:.1f}" stroke="#e2e8f0" stroke-width="1"/>')
        svg.append(f'<text x="{gx:.1f}" y="{grid_y_bot + 14:.1f}" text-anchor="middle" font-family="{MONO_FONT}" font-size="9.5" fill="#64748b">{v:.2f}</text>')
    svg.append(f'<text x="{bar_x0 + bar_max_w / 2.0:.1f}" y="{grid_y_bot + 29:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10" fill="#475569">单边公差半间隙 (mm)</text>')

    def _draw_stack_bar(y_top: float, row_label: str, segments: list[tuple[str, float, str]], total_val: float, is_selected: bool) -> None:
        h_bar = 36.0
        svg.append(
            f'<text x="{bar_x0 - 10:.1f}" y="{y_top + 22:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" '
            f'font-size="11.5" font-weight="700" fill="#0f172a">{_esc(row_label)}</text>'
        )
        cur_x = bar_x0
        for seg_lbl, seg_v, seg_col in segments:
            if seg_v <= 1e-6:
                continue
            sw = (seg_v / max_tol) * bar_max_w
            svg.append(
                f'<rect x="{cur_x:.1f}" y="{y_top:.1f}" width="{sw:.1f}" height="{h_bar:.1f}" '
                f'fill="{seg_col}" stroke="#ffffff" stroke-width="1.2" rx="2"/>'
            )
            if sw >= 34.0:
                svg.append(
                    f'<text x="{cur_x + sw / 2.0:.1f}" y="{y_top + 22:.1f}" text-anchor="middle" '
                    f'font-family="{MONO_FONT}" font-size="9.5" font-weight="700" fill="#ffffff">{seg_v:.3f}</text>'
                )
            cur_x += sw
        badge = " ★采用" if is_selected else ""
        svg.append(
            f'<text x="{cur_x + 7:.1f}" y="{y_top + 22:.1f}" font-family="{MONO_FONT}" font-size="11" '
            f'font-weight="700" fill="{"#047857" if is_selected else "#334155"}">{total_val:.3f}mm{badge}</text>'
        )

    det_sum = sum(det_terms.values())
    rss_root = math.sqrt(sum(v * v for v in rss_terms.values()))
    wc_segs: list[tuple[str, float, str]] = [("G_safety", g_safe, "#10b981")]
    if det_sum > 0:
        wc_segs.append(("delta_float", det_sum, "#f59e0b"))
    for idx, (rk, rv) in enumerate(rss_terms.items()):
        wc_segs.append((rk, rv, rss_colors[idx % len(rss_colors)]))

    rss_segs: list[tuple[str, float, str]] = [("G_safety", g_safe, "#10b981")]
    if det_sum > 0:
        rss_segs.append(("delta_float", det_sum, "#f59e0b"))
    rss_segs.append(("sqrt(ΣΔ²)", rss_root, "#0d9488"))

    _draw_stack_bar(p1_y0 + 112.0, "Worst-Case", wc_segs, g0_wc, sel_mode == "worst_case")
    _draw_stack_bar(p1_y0 + 174.0, "RSS 统计", rss_segs, g0_rss, sel_mode == "rss")

    # Bracket annotating deterministic outside-radical region
    det_end_x = bar_x0 + ((g_safe + det_sum) / max_tol) * bar_max_w
    svg.extend(
        [
            f'<line x1="{bar_x0:.1f}" y1="{p1_y0 + 104:.1f}" x2="{det_end_x:.1f}" y2="{p1_y0 + 104:.1f}" stroke="#d97706" stroke-width="1.4"/>',
            f'<text x="{(bar_x0 + det_end_x) / 2.0:.1f}" y="{p1_y0 + 100:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="9.2" font-weight="700" fill="#b45309">确定项 (根号外)</text>',
        ]
    )

    # Itemized breakdown table inside Panel 1
    tbl_y = p1_y0 + 276.0
    svg.append(f'<rect x="{p1_x0 + 16}" y="{tbl_y}" width="{p1_w - 32}" height="24" rx="4" fill="#e2e8f0"/>')
    svg.append(f'<text x="{p1_x0 + 28}" y="{tbl_y + 16}" font-family="{FONT_FAMILY}" font-size="10.5" font-weight="700" fill="#0f172a">公差组成项</text>')
    svg.append(f'<text x="{p1_x0 + 250}" y="{tbl_y + 16}" font-family="{FONT_FAMILY}" font-size="10.5" font-weight="700" fill="#0f172a">属性归类</text>')
    svg.append(f'<text x="{p1_x0 + 445}" y="{tbl_y + 16}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="10.5" font-weight="700" fill="#0f172a">数值 (mm)</text>')
    svg.append(f'<text x="{p1_x0 + 540}" y="{tbl_y + 16}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="10.5" font-weight="700" fill="#0f172a">占 WC 比例</text>')

    table_rows: list[tuple[str, str, float, str]] = [
        ("G_safety (最小安全余量)", "确定项 · 根号外", g_safe, "#10b981"),
    ]
    for dk, dv in det_terms.items():
        table_rows.append((f"{dk} (螺钉间隙单边浮动)", "确定项 · 根号外", dv, "#f59e0b"))
    for idx, (rk, rv) in enumerate(rss_terms.items()):
        table_rows.append((rk, "随机独立项 · 入 RSS", rv, rss_colors[idx % len(rss_colors)]))

    ry = tbl_y + 24.0
    for idx, (r_name, r_cat, r_val, r_col) in enumerate(table_rows[:6]):
        bg = "#ffffff" if idx % 2 == 0 else "#f8fafc"
        pct = (r_val / g0_wc * 100.0) if g0_wc > 0 else 0.0
        svg.extend(
            [
                f'<rect x="{p1_x0 + 16}" y="{ry:.1f}" width="{p1_w - 32}" height="24" fill="{bg}" stroke="#e2e8f0" stroke-width="0.6"/>',
                f'<rect x="{p1_x0 + 24}" y="{ry + 7:.1f}" width="10" height="10" rx="2" fill="{r_col}"/>',
                f'<text x="{p1_x0 + 40}" y="{ry + 16:.1f}" font-family="{MONO_FONT}" font-size="10.0" fill="#0f172a">{_esc(r_name)}</text>',
                f'<text x="{p1_x0 + 250}" y="{ry + 16:.1f}" font-family="{FONT_FAMILY}" font-size="10.0" fill="#475569">{_esc(r_cat)}</text>',
                f'<text x="{p1_x0 + 445}" y="{ry + 16:.1f}" text-anchor="end" font-family="{MONO_FONT}" font-size="10.0" font-weight="600" fill="#0f172a">{r_val:.4f}</text>',
                f'<text x="{p1_x0 + 540}" y="{ry + 16:.1f}" text-anchor="end" font-family="{MONO_FONT}" font-size="10.0" fill="#475569">{pct:.1f}%</text>',
            ]
        )
        ry += 24.0

    # =========================================================================
    # PANEL 2 (RIGHT): MULTI-PROCESS PARETO FRONTIER SCATTER PLOT
    # =========================================================================
    p2_x0, p2_y0, p2_w, p2_h = 628.0, 74.0, 628.0, 462.0
    svg.append(f'<rect x="{p2_x0}" y="{p2_y0}" width="{p2_w}" height="{p2_h}" rx="6" fill="#f8fafc" stroke="#e2e8f0" stroke-width="1"/>')

    plottable = [c for c in cands if isinstance(c.get("objectives"), dict)]
    null_vetoed = [c for c in cands if not isinstance(c.get("objectives"), dict)]

    # Guarantee the active case solution is always present for ★ marker rendering
    if not any(c.get("candidate_id") == target_cand_id for c in plottable):
        th_spec = shell_spec.get("thermal_solution") or {}
        srcs_spec = th_spec.get("sources") or []
        amb_c = float(th_spec.get("ambient_temp_c", 25.0))
        tj_spec = max((float(s["t_junction_est_c"]) for s in srcs_spec), default=amb_c)
        plottable.append(
            {
                "candidate_id": target_cand_id,
                "process": shell_spec["process"],
                "goal": shell_spec["goal"],
                "feasible": True,
                "on_pareto_front": True,
                "veto_rule_ids": [],
                "objectives": {
                    "outer_volume_mm3": float(shell_spec["enclosure"]["outer_volume_mm3"]),
                    "max_t_junction_c": tj_spec,
                    "G0_selected_mm": g0_sel,
                    "relative_cost_index": 1.0,
                },
            }
        )

    # Decide Y axis: max_t_junction_c if thermal varies (> 1C), else G0_selected_mm
    tj_vals = [float(c["objectives"]["max_t_junction_c"]) for c in plottable]
    use_thermal_y = bool(tj_vals) and (max(tj_vals) - min(tj_vals) > 1.0)
    y_key = "max_t_junction_c" if use_thermal_y else "G0_selected_mm"
    y_title = "最高预测结温 Max T_j (°C)" if use_thermal_y else "单边公差半间隙 G0 (mm)"
    panel2_title = (
        "多工艺候选 Pareto 散点图（体积 vs 最高结温 T_j）"
        if use_thermal_y
        else "多工艺候选 Pareto 散点图（体积 vs 公差精度 G0）"
    )
    svg.append(
        f'<text x="{p2_x0 + 16}" y="{p2_y0 + 24}" font-family="{FONT_FAMILY}" font-size="13.5" font-weight="700" fill="#0f172a">{_esc(panel2_title)}</text>'
    )

    px0, py0, pw_plot, ph_plot = p2_x0 + 70.0, p2_y0 + 46.0, p2_w - 102.0, 325.0
    svg.append(f'<rect x="{px0:.1f}" y="{py0:.1f}" width="{pw_plot:.1f}" height="{ph_plot:.1f}" fill="#ffffff" stroke="#cbd5e1" stroke-width="1"/>')

    if plottable:
        xs_cm3 = [float(c["objectives"]["outer_volume_mm3"]) / 1000.0 for c in plottable]
        ys_raw = [float(c["objectives"][y_key]) for c in plottable]

        xmin, xmax = min(xs_cm3), max(xs_cm3)
        xpad = max((xmax - xmin) * 0.18, 2.5)
        xmin_p, xmax_p = max(0.0, xmin - xpad), xmax + xpad

        ymin, ymax = min(ys_raw), max(ys_raw)
        if use_thermal_y:
            ymin_p = max(0.0, min(ymin, 60.0) - 15.0)
            ymax_p = max(ymax, 135.0) + 25.0
        else:
            ypad = max((ymax - ymin) * 0.25, 0.08)
            ymin_p, ymax_p = max(0.0, ymin - ypad), ymax + ypad

        def mx(v_cm3: float) -> float:
            return px0 + ((v_cm3 - xmin_p) / max(xmax_p - xmin_p, 1e-6)) * pw_plot

        def my(v_y: float) -> float:
            return py0 + ph_plot - ((v_y - ymin_p) / max(ymax_p - ymin_p, 1e-6)) * ph_plot

        # Gridlines
        for i in range(5):
            xv = xmin_p + (xmax_p - xmin_p) * i / 4.0
            xp = mx(xv)
            svg.append(f'<line x1="{xp:.1f}" y1="{py0:.1f}" x2="{xp:.1f}" y2="{py0 + ph_plot:.1f}" stroke="#f1f5f9" stroke-width="1"/>')
            svg.append(f'<text x="{xp:.1f}" y="{py0 + ph_plot + 15:.1f}" text-anchor="middle" font-family="{MONO_FONT}" font-size="9.5" fill="#64748b">{xv:.1f}</text>')
            yv = ymin_p + (ymax_p - ymin_p) * i / 4.0
            yp = my(yv)
            svg.append(f'<line x1="{px0:.1f}" y1="{yp:.1f}" x2="{px0 + pw_plot:.1f}" y2="{yp:.1f}" stroke="#f1f5f9" stroke-width="1"/>')
            y_lbl = f"{yv:.0f}" if use_thermal_y else f"{yv:.2f}"
            svg.append(f'<text x="{px0 - 8:.1f}" y="{yp + 3.5:.1f}" text-anchor="end" font-family="{MONO_FONT}" font-size="9.5" fill="#64748b">{y_lbl}</text>')

        svg.append(f'<text x="{px0 + pw_plot / 2.0:.1f}" y="{py0 + ph_plot + 32:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.5" fill="#475569">外壳外包络体积 (cm³)  ← 越小越优</text>')
        svg.append(
            f'<text x="{p2_x0 + 18:.1f}" y="{py0 + ph_plot / 2.0:.1f}" text-anchor="middle" '
            f'transform="rotate(-90 {p2_x0 + 18:.1f} {py0 + ph_plot / 2.0:.1f})" '
            f'font-family="{FONT_FAMILY}" font-size="10.5" fill="#475569">{_esc(y_title)}  ← 越低越优</text>'
        )

        # Thermal danger line at 125 C when thermal mode
        if use_thermal_y and ymin_p < 125.0 < ymax_p:
            y_lim = my(125.0)
            svg.append(
                f'<rect x="{px0:.1f}" y="{py0:.1f}" width="{pw_plot:.1f}" height="{max(0.0, y_lim - py0):.1f}" fill="#fee2e2" fill-opacity="0.32"/>'
            )
            svg.append(
                f'<line x1="{px0:.1f}" y1="{y_lim:.1f}" x2="{px0 + pw_plot:.1f}" y2="{y_lim:.1f}" stroke="#ef4444" stroke-width="1.2" stroke-dasharray="5,3"/>'
            )
            svg.append(
                f'<text x="{px0 + pw_plot - 6:.1f}" y="{y_lim - 5:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="9.5" font-weight="700" fill="#dc2626">D01 结温红线 (125°C) 以上判否决</text>'
            )

        # True 2D non-dominated Pareto curve in the plotted (Volume, y_key) projection:
        # strictly decreasing Y as X increases (avoids misleading sawtooth from hidden 4D cost axis
        # and avoids zero-length or duplicate-vertex polylines).
        feas_2d_sorted = sorted(
            [c for c in plottable if c.get("feasible")],
            key=lambda c: (float(c["objectives"]["outer_volume_mm3"]), float(c["objectives"][y_key])),
        )
        front_2d_coords: list[tuple[float, float]] = []
        best_y_so_far = float("inf")
        for c in feas_2d_sorted:
            vx = float(c["objectives"]["outer_volume_mm3"]) / 1000.0
            vy = float(c["objectives"][y_key])
            if vy < best_y_so_far - 1e-4:
                if not front_2d_coords or math.hypot(mx(vx) - front_2d_coords[-1][0], my(vy) - front_2d_coords[-1][1]) >= 3.0:
                    front_2d_coords.append((mx(vx), my(vy)))
                best_y_so_far = vy
        if len(front_2d_coords) >= 2:
            poly_s = " ".join(f"{px_v:.1f},{py_v:.1f}" for px_v, py_v in front_2d_coords)
            svg.append(f'<polyline points="{poly_s}" fill="none" stroke="#10b981" stroke-width="2.0" stroke-dasharray="5,3"/>')

        # Deduplicate overlapping coordinates into groups for crisp labels
        coord_groups: dict[tuple[int, int], list[dict[str, Any]]] = {}
        for c in plottable:
            vx = float(c["objectives"]["outer_volume_mm3"]) / 1000.0
            vy = float(c["objectives"][y_key])
            key = (round(mx(vx) / 6.0), round(my(vy) / 6.0))
            coord_groups.setdefault(key, []).append(c)

        placed_labels: list[tuple[float, float]] = []
        proc_short = {
            "3d_print_resin": "resin",
            "3d_print_nylon": "nylon",
            "cnc_alu": "cnc_alu",
            "injection_mold": "mold",
        }
        goal_short = {
            "standard": "std",
            "compact": "cmp",
            "thermal_coupled": "thm",
            "flange_mount": "flg",
        }

        for grp in coord_groups.values():
            # Pick highest-priority representative in overlapping group
            grp_sorted = sorted(
                grp,
                key=lambda c: (
                    2 if c["candidate_id"] == target_cand_id else (1 if c.get("on_pareto_front") else 0),
                    1 if c.get("feasible") else 0,
                ),
                reverse=True,
            )
            rep = grp_sorted[0]
            vx = float(rep["objectives"]["outer_volume_mm3"]) / 1000.0
            vy = float(rep["objectives"][y_key])
            px_pt, py_pt = mx(vx), my(vy)
            is_target = any(c["candidate_id"] == target_cand_id for c in grp)
            is_pareto = any(c.get("on_pareto_front") for c in grp)
            is_feas = any(c.get("feasible") for c in grp)

            if not is_feas:
                # Red X marker for vetoed candidate
                r = 5.5
                svg.append(
                    f'<line x1="{px_pt - r:.1f}" y1="{py_pt - r:.1f}" x2="{px_pt + r:.1f}" y2="{py_pt + r:.1f}" stroke="#dc2626" stroke-width="2.2"/>'
                )
                svg.append(
                    f'<line x1="{px_pt + r:.1f}" y1="{py_pt - r:.1f}" x2="{px_pt - r:.1f}" y2="{py_pt + r:.1f}" stroke="#dc2626" stroke-width="2.2"/>'
                )
                veto_tag = ",".join((rep.get("veto_rule_ids") or [])[:2])
                p_nm = proc_short.get(rep["process"], rep["process"])
                g_nm = goal_short.get(rep["goal"], rep["goal"])
                lbl = f"{p_nm}/{g_nm}" + (f" ({len(grp)})" if len(grp) > 1 else "") + (f" [{veto_tag}]" if veto_tag else "")
                lbl_col = "#b91c1c"
            elif is_target:
                # Gold/emerald star for selected case solution
                star_pts = []
                for k in range(10):
                    ang = math.radians(-90 + k * 36)
                    rad = 10.5 if k % 2 == 0 else 4.8
                    star_pts.append(f"{px_pt + rad * math.cos(ang):.1f},{py_pt + rad * math.sin(ang):.1f}")
                svg.append(
                    f'<polygon points="{" ".join(star_pts)}" fill="#f59e0b" stroke="#065f46" stroke-width="1.5"/>'
                )
                p_nm = proc_short.get(shell_spec["process"], shell_spec["process"])
                g_nm = goal_short.get(shell_spec["goal"], shell_spec["goal"])
                metric_s = f"{vy:.1f}°C" if use_thermal_y else f"G0={vy:.3f}"
                lbl = f"★ {p_nm}/{g_nm} ({vx:.1f}cm³, {metric_s})"
                lbl_col = "#065f46"
            elif is_pareto:
                svg.append(
                    f'<circle cx="{px_pt:.1f}" cy="{py_pt:.1f}" r="6.0" fill="#10b981" stroke="#064e3b" stroke-width="1.4"/>'
                )
                p_nm = proc_short.get(rep["process"], rep["process"])
                g_nm = goal_short.get(rep["goal"], rep["goal"])
                cost_v = float((rep.get("objectives") or {}).get("relative_cost_index", 1.0))
                lbl = f"{p_nm}/{g_nm}" + (f" (×{len(grp)})" if len(grp) > 1 else "") + f" [成本{cost_v:.1f}x]"
                lbl_col = "#047857"
            else:
                svg.append(
                    f'<circle cx="{px_pt:.1f}" cy="{py_pt:.1f}" r="4.8" fill="#64748b" stroke="#334155" stroke-width="1.1"/>'
                )
                p_nm = proc_short.get(rep["process"], rep["process"])
                g_nm = goal_short.get(rep["goal"], rep["goal"])
                lbl = f"{p_nm}/{g_nm}"
                lbl_col = "#475569"

            # Nudge label to prevent collision & keep inside plot frame
            anchor = "end" if px_pt > px0 + pw_plot * 0.62 else "start"
            lx_lbl = px_pt - 10.0 if anchor == "end" else px_pt + 10.0
            ly_lbl = py_pt - 8.0 if py_pt > py0 + 28.0 else py_pt + 16.0
            for prev_x, prev_y in placed_labels:
                if abs(lx_lbl - prev_x) < 110.0 and abs(ly_lbl - prev_y) < 14.0:
                    ly_lbl += 15.0 if ly_lbl < py0 + ph_plot - 25.0 else -15.0
            placed_labels.append((lx_lbl, ly_lbl))
            svg.append(
                f'<text x="{lx_lbl:.1f}" y="{ly_lbl:.1f}" text-anchor="{anchor}" '
                f'font-family="{MONO_FONT}" font-size="9.5" font-weight="{"700" if is_target else "600"}" fill="{lbl_col}">{_esc(lbl)}</text>'
            )

    # Bottom legend inside Panel 2
    leg_y = p2_y0 + 422.0
    svg.extend(
        [
            f'<rect x="{p2_x0 + 16}" y="{leg_y}" width="{p2_w - 32}" height="28" rx="4" fill="#f1f5f9" stroke="#e2e8f0" stroke-width="0.9"/>',
            f'<text x="{p2_x0 + 26}" y="{leg_y + 18}" font-family="{FONT_FAMILY}" font-size="10.2" fill="#0f172a">'
            f'<tspan fill="#d97706" font-weight="700">★ 选定方案</tspan>   '
            f'<tspan fill="#10b981" font-weight="700">● Pareto 前沿</tspan>   '
            f'<tspan fill="#dc2626" font-weight="700">× 确定性规则否决</tspan>'
            + (f'   <tspan fill="#64748b">| 另 {len(null_vetoed)} 项几何不可行已拦截</tspan>' if null_vetoed else "")
            + "</text>",
        ]
    )

    svg.append("</svg>")
    return "\n".join(svg)


def generate_case_svg_drawings(
    board_features: dict[str, Any],
    shell_spec: dict[str, Any],
    pareto_report: dict[str, Any],
    assets_dir: Path,
    *,
    report: dict[str, Any] | None = None,
    case_id: str | None = None,
    title: str | None = None,
) -> dict[str, Path]:
    """Generate and atomically write both case engineering SVG drawings into `assets_dir`."""
    assets_dir.mkdir(parents=True, exist_ok=True)
    ortho_path = assets_dir / "enclosure_orthographic_section.svg"
    pareto_path = assets_dir / "tolerance_and_pareto.svg"

    ortho_svg = render_orthographic_section_svg(
        board_features, shell_spec, report, case_id=case_id, title=title
    )
    pareto_svg = render_tolerance_and_pareto_svg(
        shell_spec, pareto_report, case_id=case_id
    )

    for p, content in ((ortho_path, ortho_svg), (pareto_path, pareto_svg)):
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(content, encoding="utf-8", newline="\n")
        tmp.replace(p)

    return {
        "enclosure_orthographic_section.svg": ortho_path,
        "tolerance_and_pareto.svg": pareto_path,
    }
