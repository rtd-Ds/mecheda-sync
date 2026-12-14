"""Parametric build123d enclosure generator and atomic process-aware CAD exporter.

Coordinate system (docs/04_sw_preferences.md):
- XY origin: PCB 2D bounding box center (0, 0)
- Z origin: PCB bottom face Z = 0 (PCB occupies [0, board_thickness])
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import build123d as bd
from build123d import (
    Align,
    Axis,
    Box,
    Circle,
    Color,
    Compound,
    Cylinder,
    Face,
    Location,
    Part,
    Polygon as BdPolygon,
    Rectangle,
    RectangleRounded,
    Solid,
    chamfer,
    export_step,
    export_stl,
    extrude,
    fillet,
    import_step,
    loft,
)

from mecheda import __version__
from mecheda.errors import ErrorCode, MechEDAError
from mecheda.solver.rules import load_constraints, sha256_file, validate_against_schema


def _strip_step_overriding_styles(step_path: Path) -> None:
    """Remove redundant OVER_RIDING_STYLED_ITEM refs that cause SolidWorks to drop AP214 colors."""
    txt = step_path.read_text(encoding="utf-8", errors="ignore")
    ov_ids = set(re.findall(r"(#\d+)\s*=\s*OVER_RIDING_STYLED_ITEM\s*\(", txt))
    if not ov_ids:
        return

    def _clean_mdgpr(match: re.Match[str]) -> str:
        prefix, items_str, suffix = match.group(1), match.group(2), match.group(3)
        items = [tok.strip() for tok in items_str.split(",") if tok.strip()]
        kept = [tok for tok in items if tok not in ov_ids]
        if not kept:
            return match.group(0)
        return f"{prefix}{','.join(kept)}{suffix}"

    cleaned = re.sub(
        r"(MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION\s*\(\s*''\s*,\s*\()([^)]*)(\))",
        _clean_mdgpr,
        txt,
    )
    if cleaned != txt:
        step_path.write_text(cleaned, encoding="utf-8")


def _rounded_box(width: float, length: float, height: float, radius: float, z_min: float) -> Solid:
    """Create a centered box along X/Y spanning [z_min, z_min + height] with vertical edge fillets."""
    b = Box(width, length, height, align=(Align.CENTER, Align.CENTER, Align.MIN)).move(
        Location((0.0, 0.0, z_min))
    )
    r = min(radius, width * 0.25, length * 0.25)
    if r > 0.05:
        v_edges = b.edges().filter_by(Axis.Z)
        b = fillet(v_edges, radius=r)
    return b


def _rounded_rect_face_at_z(width: float, length: float, radius: float, z: float) -> Face:
    """Create a centered horizontal rounded-rectangle (or rectangle) Face at plane Z."""
    r = min(radius, width * 0.25, length * 0.25)
    if r > 0.05:
        f = RectangleRounded(width, length, r).face()
    else:
        f = Rectangle(width, length).face()
    return f.move(Location((0.0, 0.0, z)))


def _loft_rounded_frustum(
    w1: float,
    l1: float,
    r1: float,
    z1: float,
    w2: float,
    l2: float,
    r2: float,
    z2: float,
) -> Solid:
    """Constructive ruled loft between two centered rounded-rectangle sections."""
    use_round = (min(r1, w1 * 0.25, l1 * 0.25) > 0.05) and (min(r2, w2 * 0.25, l2 * 0.25) > 0.05)
    if use_round:
        f1 = _rounded_rect_face_at_z(w1, l1, r1, z1)
        f2 = _rounded_rect_face_at_z(w2, l2, r2, z2)
    else:
        f1 = Rectangle(w1, l1).face().move(Location((0.0, 0.0, z1)))
        f2 = Rectangle(w2, l2).face().move(Location((0.0, 0.0, z2)))
    return loft([f1, f2])


def _apply_end_face_finish(
    blank: Solid,
    *,
    is_top: bool,
    finish: dict[str, Any] | None,
    body_h: float,
    t_wall: float,
) -> Solid:
    """Apply top or bottom outer edge fillet/chamfer on solid blank BEFORE cavity subtraction."""
    if not isinstance(finish, dict):
        return blank
    style = finish.get("style", "none")
    size = float(finish.get("size_mm", 0.0))
    if style == "none" or size <= 0.0:
        return blank
    eff_size = min(size, max(0.0, body_h * 0.30), max(0.0, t_wall * 0.45))
    if eff_size < 0.15:
        return blank
    end_face = blank.faces().sort_by(Axis.Z)[-1 if is_top else 0]
    edges = end_face.outer_wire().edges()
    if style == "chamfer":
        return chamfer(edges, length=eff_size)
    if style == "fillet":
        return fillet(edges, radius=eff_size)
    return blank


def _cutout_section_face(shape: str, w: float, h: float, cr: float, z: float) -> Face:
    """Build a 2D Face at local Z for constructive cutout flare/pocket lofting."""
    if shape == "circle":
        return Circle(max(w, h) / 2.0).face().move(Location((0.0, 0.0, z)))
    eff_r = (min(w, h) * 0.49) if shape == "stadium" else min(cr, w * 0.35, h * 0.35)
    if shape in {"rounded_rect", "stadium"} and eff_r > 0.05:
        return RectangleRounded(w, h, eff_r).face().move(Location((0.0, 0.0, z)))
    return Rectangle(w, h).face().move(Location((0.0, 0.0, z)))


def _cutout_prism(
    cutout: dict[str, Any],
    outer_w: float,
    outer_l: float,
    outer_z_min: float,
    outer_z_max: float,
    t_wall: float,
    wall_outer_offset: float = 0.0,
    r_outer: float = 2.0,
    end_finish_size: float = 0.8,
) -> Solid:
    """Build a constructive composite cutting solid: through-prism + 45 deg entry flare + optional overmold recess.

    Local +Z points OUTWARD from the nominal plain outer wall plane (local z = 0).
    In local XY (before rotation to side face):
    - North (+Y): local (+X, +Y) -> global (+X, +Z)
    - South (-Y): local (+X, +Y) -> global (+X, -Z)  [note: rotate(X, +90) maps (x, y, z) -> (x, -z, y)!]
    Let's double check local (+X, +Y) mapping for every face!
    """
    face = cutout["access_face"]
    shape = cutout.get("shape", "rect")
    cw = float(cutout["cutout_width_mm"])
    ch = float(cutout["cutout_height_mm"])
    cr = float(cutout.get("corner_radius_mm", 0.0))
    entry_ch = float(cutout.get("entry_chamfer_mm", 0.40))
    u, z = float(cutout["center_on_face_cad_mm"][0]), float(cutout["center_on_face_cad_mm"][1])
    depth = max(14.0, 4.0 * t_wall)

    # 1. Through-cutout core prism spanning [-depth/2, +depth/2]
    if shape == "circle":
        r = max(cw, ch) / 2.0
        tool: Any = Cylinder(r, depth)
    else:
        tool = Box(cw, ch, depth)
        eff_r = (min(cw, ch) * 0.49) if shape == "stadium" else min(cr, cw * 0.35, ch * 0.35)
        if shape in {"rounded_rect", "stadium"} and eff_r > 0.05:
            tool = fillet(tool.edges().filter_by(Axis.Z), radius=eff_r)

    # 2. Optional plug overmold recess pocket on exterior side (strictly clamped within safe wall rim)
    recess_cfg = cutout.get("overmold_recess_mm")
    recess_depth = 0.0
    pocket_envelops_cutout = False
    if (
        isinstance(recess_cfg, dict)
        and recess_cfg.get("enabled")
        and float(recess_cfg.get("depth_mm", 0.0)) > 0.05
        and face in {"north", "south", "east", "west"}
    ):
        raw_depth = float(recess_cfg["depth_mm"])
        rec_w = float(recess_cfg["width_mm"])
        rec_h = float(recess_cfg["height_mm"])
        rec_r = float(recess_cfg.get("corner_radius_mm", 1.0))
        rec_center = recess_cfg.get("center_on_face_cad_mm", [u, z])
        rec_u, rec_z = float(rec_center[0]), float(rec_center[1])

        # Enforce CAD-level rim clamping so top/bottom fillets & vertical corners can NEVER be notched
        z_margin = max(1.0, end_finish_size + 0.35)
        u_span = outer_l if face in {"east", "west"} else outer_w
        u_margin = max(1.2, r_outer * 0.85)
        u_lo = max(-u_span / 2.0 + u_margin, rec_u - rec_w / 2.0)
        u_hi = min(u_span / 2.0 - u_margin, rec_u + rec_w / 2.0)
        z_lo = max(outer_z_min + z_margin, rec_z - rec_h / 2.0)
        z_hi = min(outer_z_max - z_margin, rec_z + rec_h / 2.0)

        if (u_hi - u_lo) >= 1.0 and (z_hi - z_lo) >= 1.0:
            recess_depth = raw_depth
            clamped_w = u_hi - u_lo
            clamped_h = z_hi - z_lo
            clamped_cu = (u_lo + u_hi) / 2.0
            clamped_cz = (z_lo + z_hi) / 2.0
            pocket_envelops_cutout = (
                u_lo <= u - cw / 2.0 + 1e-6
                and u_hi >= u + cw / 2.0 - 1e-6
                and z_lo <= z - ch / 2.0 + 1e-6
                and z_hi >= z + ch / 2.0 - 1e-6
            )

            # Map face offset (du, dz) into local tool XY before face rotation:
            # north: rotate(X,-90) maps (lx, ly, 0) -> (lx, 0, -ly) => lx = +du, ly = -dz
            # south: rotate(X,+90) maps (lx, ly, 0) -> (lx, 0, +ly) => lx = +du, ly = +dz
            # east:  rotate(Z,90).rotate(Y,+90) maps (lx, ly, 0) -> (0, lx, +ly) => lx = +du, ly = +dz
            # west:  rotate(Z,90).rotate(Y,-90) maps (lx, ly, 0) -> (0, lx, -ly) => lx = +du, ly = -dz
            du = clamped_cu - u
            dz = clamped_cz - z
            local_dx = du
            local_dy = -dz if face in {"north", "west"} else dz

            rec_total_z = recess_depth + wall_outer_offset + 2.0
            pocket = Box(clamped_w, clamped_h, rec_total_z, align=(Align.CENTER, Align.CENTER, Align.MIN)).move(
                Location((local_dx, local_dy, -recess_depth))
            )
            eff_rec_r = min(rec_r, clamped_w * 0.35, clamped_h * 0.35)
            if eff_rec_r > 0.05:
                pocket = fillet(pocket.edges().filter_by(Axis.Z), radius=eff_rec_r)
            tool = tool + pocket

    # 3. Constructive 45-degree entry flare frustum
    # ALWAYS anchor z_base at plain outer wall (0.0) or recessed pocket floor (-recess_depth),
    # NEVER at +wall_outer_offset (which would shave off the chamfer on the plain wall outside the rim collar!).
    if entry_ch >= 0.10:
        z_base = -recess_depth if (recess_depth > 0.0 and pocket_envelops_cutout) else 0.0
        z_inner = z_base - entry_ch
        z_outer = (z_base + 0.30) if (recess_depth > 0.0 and pocket_envelops_cutout) else (max(0.0, wall_outer_offset) + 0.30)
        delta = z_outer - z_inner  # Exact 45.0 deg: radial delta == axial span
        f_in = _cutout_section_face(shape, cw, ch, cr, z_inner)
        f_out = _cutout_section_face(
            shape,
            cw + 2.0 * delta,
            ch + 2.0 * delta,
            cr + delta if shape != "rect" else 0.0,
            z_outer,
        )
        flare = loft([f_in, f_out])
        tool = tool + flare

    if face == "north":
        return tool.rotate(Axis.X, -90).move(Location((u, outer_l / 2.0, z)))
    if face == "south":
        return tool.rotate(Axis.X, 90).move(Location((u, -outer_l / 2.0, z)))
    if face == "east":
        return tool.rotate(Axis.Z, 90).rotate(Axis.Y, 90).move(Location((outer_w / 2.0, u, z)))
    if face == "west":
        return tool.rotate(Axis.Z, 90).rotate(Axis.Y, -90).move(Location((-outer_w / 2.0, u, z)))
    if face == "top":
        return tool.move(Location((u, z, outer_z_max)))
    return tool.rotate(Axis.X, 180).move(Location((u, z, outer_z_min)))


def _make_45deg_triangular_rib(
    bx: float,
    by: float,
    direction: str,
    r0: float,
    r_boss: float,
    leg_out: float,
    z_surf: float,
    is_upper: bool,
    rib_t: float,
    *,
    bridge_d_wall: float | None = None,
) -> Solid:
    """Build a strict 1:1 (exact 45.0 deg hypotenuse) stiffening rib around a boss in +X/-X/+Y/-Y."""
    sign = -1.0 if is_upper else 1.0
    z_embed = z_surf - sign * 0.20  # embed 0.20 mm into roof (+Z) or floor (-Z)

    if bridge_d_wall is not None:
        reach = bridge_d_wall + 0.30
        z_wall = z_surf + sign * 0.50
        dz_45 = bridge_d_wall - r0
        z_tip = z_wall + sign * dz_45
        pts = [
            (r0, z_embed),
            (reach, z_embed),
            (reach, z_wall),
            (bridge_d_wall, z_wall),
            (r0, z_tip),
        ]
    else:
        reach = r_boss + leg_out
        dz_45 = reach - r0  # Exact 45.0 deg: |z_tip - z_surf| == reach - r0
        z_tip = z_surf + sign * dz_45
        pts = [
            (r0, z_embed),
            (reach, z_embed),
            (reach, z_surf),
            (r0, z_tip),
        ]

    face_xy = BdPolygon(*pts, align=None)
    solid = extrude(face_xy, amount=rib_t / 2.0, both=True)
    # Map local (X, Y, Z) -> (X, -Z, Y) so rib lies in XZ plane with thickness along Y
    solid = solid.rotate(Axis.X, 90)
    if direction == "-X":
        solid = solid.rotate(Axis.Z, 180)
    elif direction == "+Y":
        solid = solid.rotate(Axis.Z, 90)
    elif direction == "-Y":
        solid = solid.rotate(Axis.Z, -90)
    return solid.move(Location((bx, by, 0.0)))


def _shapes_intersect(shape_a: Any, shape_b: Any) -> bool:
    """Fast AABB pre-reject followed by exact B-rep boolean overlap check."""
    bba = shape_a.bounding_box()
    bbb = shape_b.bounding_box()
    if (
        bba.max.X < bbb.min.X
        or bbb.max.X < bba.min.X
        or bba.max.Y < bbb.min.Y
        or bbb.max.Y < bba.min.Y
        or bba.max.Z < bbb.min.Z
        or bbb.max.Z < bba.min.Z
    ):
        return False
    common = shape_a & shape_b
    solids = list(common.solids()) if common is not None else []
    return any(float(s.volume) > 1e-6 for s in solids)


def _build_pcb_assembly(
    board_features: dict[str, Any],
    shell_spec: dict[str, Any],
) -> tuple[Solid, Compound]:
    """Build PCB substrate solid (with cutouts & mounting holes) and component bounding compound."""
    enc = shell_spec["enclosure"]
    shift_x, shift_y = shell_spec["cad_origin_policy"]["pcb_center_shift_mm"]
    bw = float(enc["board_width_mm"])
    bh = float(enc["board_height_mm"])
    bt = float(enc["board_thickness_mm"])

    pcb_plate: Any = Box(bw, bh, bt, align=(Align.CENTER, Align.CENTER, Align.MIN))

    # Subtract internal board cutouts if extracted
    for cutout in board_features["board"].get("cutouts_mm", []):
        pts = [(float(p[0]) + shift_x, float(p[1]) + shift_y) for p in cutout.get("polygon_mm", [])]
        if len(pts) >= 3:
            try:
                cut_face = BdPolygon(*pts, align=None)
                cut_solid = extrude(cut_face, amount=bt + 2.0).move(Location((0.0, 0.0, -1.0)))
                pcb_plate = pcb_plate - cut_solid
            except Exception:
                pass

    # Drill mounting holes
    for h in board_features.get("mounting_holes", []):
        hx = float(h["center_mm"][0]) + shift_x
        hy = float(h["center_mm"][1]) + shift_y
        hr = float(h["diameter_mm"]) / 2.0
        hole_cyl = Cylinder(hr, bt + 2.0).move(Location((hx, hy, bt / 2.0)))
        pcb_plate = pcb_plate - hole_cyl

    pcb_plate_part = Part() + pcb_plate
    pcb_plate_part.label = "pcb_substrate"
    pcb_plate_part.color = Color(0.11, 0.44, 0.22)

    tsol = shell_spec.get("thermal_solution") or {}
    thermal_des = {
        str(p.get("designator", ""))
        for p in (tsol.get("sources") or []) + (tsol.get("pedestals") or [])
        if p.get("designator")
    }

    parts: list[Any] = [pcb_plate_part]
    for comp in board_features.get("components", []):
        b3 = comp["bbox_3d_mm"]
        dx = float(b3["xmax"]) - float(b3["xmin"])
        dy = float(b3["ymax"]) - float(b3["ymin"])
        dz = float(b3["zmax"]) - float(b3["zmin"])
        if dx <= 0.05 or dy <= 0.05 or dz <= 0.05:
            continue
        cx = (float(b3["xmin"]) + float(b3["xmax"])) / 2.0 + shift_x
        cy = (float(b3["ymin"]) + float(b3["ymax"])) / 2.0 + shift_y
        cz = (float(b3["zmin"]) + float(b3["zmax"])) / 2.0
        cbox = Box(dx, dy, dz).move(Location((cx, cy, cz)))
        des = str(comp.get("designator", "comp"))
        cbox.label = des
        if comp.get("is_connector"):
            cbox.color = Color(0.84, 0.70, 0.30)  # Metallic brass/gold connector housing
        elif des in thermal_des:
            cbox.color = Color(0.14, 0.15, 0.18)  # Matte black high-power IC / MOSFET
        else:
            cbox.color = Color(0.58, 0.42, 0.24)  # Ceramic brown SMD passive
        parts.append(cbox)

    pcb_compound = Compound(children=parts)
    pcb_compound.label = "pcb_assembly"
    return pcb_plate, pcb_compound


def _load_aligned_pcba_step(
    pcba_step_path: Path,
    staging_dir: Path,
    *,
    expected_board_t_mm: float = 1.6,
) -> tuple[Compound, float]:
    """Import an external PCBA STEP and align its substrate plate to cad_origin_policy (XY centered, bottom Z=0).

    Returns `(aligned_compound, aligned_plate_zmax_mm)`.
    """
    if not pcba_step_path.exists():
        raise MechEDAError(
            ErrorCode.ERR_CAD_EXPORT_FAILED,
            f"Provided --pcba-step file does not exist: {pcba_step_path}",
            details={"pcba_step_path": str(pcba_step_path)},
        )
    safe_in = staging_dir / "input_pcba.step"
    shutil.copy2(pcba_step_path, safe_in)
    imported = import_step(str(safe_in))
    solids = list(imported.solids())
    if not solids:
        raise MechEDAError(
            ErrorCode.ERR_CAD_EXPORT_FAILED,
            f"Imported PCBA STEP contains no valid solids: {pcba_step_path}",
            details={"pcba_step_path": str(pcba_step_path)},
        )
    # Substrate plate is the largest XY solid whose Z thickness is consistent with board_t
    thick_candidates = [
        s for s in solids
        if abs((float(s.bounding_box().max.Z) - float(s.bounding_box().min.Z)) - expected_board_t_mm)
        <= max(0.5, expected_board_t_mm * 0.4)
    ]
    pool = thick_candidates or solids
    plate = max(
        pool,
        key=lambda s: (s.bounding_box().max.X - s.bounding_box().min.X)
        * (s.bounding_box().max.Y - s.bounding_box().min.Y),
    )
    pbb = plate.bounding_box()
    dx = -(float(pbb.min.X) + float(pbb.max.X)) / 2.0
    dy = -(float(pbb.min.Y) + float(pbb.max.Y)) / 2.0
    dz = -float(pbb.min.Z)
    plate_zmax = float(pbb.max.Z) + dz
    loc = Location((dx, dy, dz))
    ordered = [plate.move(loc)] + [s.move(loc) for s in solids if s is not plate]
    comp = Compound(children=ordered)
    comp.label = "pcb_assembly"
    return comp, plate_zmax


def build_enclosure_cad(
    board_features: dict[str, Any],
    shell_spec: dict[str, Any],
    out_dir: Path,
    *,
    board_features_path: Path | None = None,
    shell_spec_path: Path | None = None,
    pcba_step_path: Path | None = None,
) -> dict[str, Any]:
    """Generate lower/upper shells and assembly STEP/STL atomically, returning run_manifest dict."""
    validate_against_schema(board_features, "board_features.schema.json")
    validate_against_schema(shell_spec, "shell_spec.schema.json")

    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise MechEDAError(
            ErrorCode.ERR_CAD_EXPORT_FAILED,
            f"Cannot create CAD output directory '{out_dir}': {exc}",
            details={"out_dir": str(out_dir), "error": str(exc)},
        ) from exc
    enc = shell_spec["enclosure"]
    lip = shell_spec["split_lip"]
    process = shell_spec["process"]
    constraints = load_constraints()
    export_policy = constraints["process_profiles"][process]["export_policy"]

    outer_w = float(enc["outer_width_mm"])
    outer_l = float(enc["outer_length_mm"])
    inner_w = float(enc["inner_width_mm"])
    inner_l = float(enc["inner_length_mm"])
    outer_z_min = float(enc["outer_z_min_mm"])
    outer_z_max = float(enc["outer_z_max_mm"])
    inner_z_min = float(enc["inner_z_min_mm"])
    inner_z_max = float(enc["inner_z_max_mm"])
    parting_z = float(enc["parting_plane_z_mm"])
    t_wall = float(enc["wall_thickness_mm"])
    r_outer = float(enc["outer_fillet_radius_mm"])
    r_inner = max(0.5, r_outer - t_wall)
    edge_finish = enc.get("top_bottom_edge_finish")
    shift_x, shift_y = shell_spec["cad_origin_policy"]["pcb_center_shift_mm"]

    lip_h = float(lip["lip_height_mm"])
    lip_clr = float(lip["lip_clearance_mm"])
    lip_tip_gap = float(lip["lip_axial_tip_gap_mm"])
    lip_lead_ch = float(lip.get("lip_lead_chamfer_mm", 0.30))
    inner_lip_t = float(lip["inner_lip_thickness_mm"])
    local_rim_thickened = bool(lip.get("local_rim_thickened", False))
    rim_wall = float(lip.get("rim_wall_thickness_mm", t_wall))
    delta_out = max(0.0, rim_wall - t_wall) if local_rim_thickened else 0.0

    # Stage in system temp (ASCII-safe for OpenCASCADE StlAPI_Writer on non-ASCII Windows paths)
    staging_dir = Path(tempfile.mkdtemp(prefix="mecheda_stage_"))
    try:
        # 1. Lower shell body (apply bottom edge finish on solid blank BEFORE cavity cut)
        lower_h = parting_z - outer_z_min
        lower: Any = _rounded_box(outer_w, outer_l, lower_h, r_outer, outer_z_min)
        lower = _apply_end_face_finish(
            lower, is_top=False, finish=edge_finish, body_h=lower_h, t_wall=t_wall
        )

        # Optional external rim collar on lower shell (preserves inner_w x inner_l for Z <= board_t)
        if delta_out > 1e-4:
            z_collar_bot = max(outer_z_min + 0.9, parting_z - 2.2)
            avail_low = parting_z - z_collar_bot
            if avail_low > 0.4:
                h_ramp = min(delta_out, avail_low * 0.5)
                col_w = outer_w + 2.0 * delta_out
                col_l = outer_l + 2.0 * delta_out
                col_r = r_outer + delta_out
                ramp_low = _loft_rounded_frustum(
                    outer_w, outer_l, r_outer, z_collar_bot,
                    col_w, col_l, col_r, z_collar_bot + h_ramp,
                )
                band_low = _rounded_box(
                    col_w, col_l, parting_z - (z_collar_bot + h_ramp), col_r, z_collar_bot + h_ramp
                )
                lower = lower + ramp_low + band_low

        lower_cav = _rounded_box(inner_w, inner_l, parting_z - inner_z_min + 1.0, r_inner, inner_z_min)
        lower = lower - lower_cav

        # Male stepped lip with constructive 45-deg outer lead-in chamfer
        male_lip_h = max(0.4, lip_h - lip_tip_gap)
        male_outer_w = inner_w + 2.0 * inner_lip_t
        male_outer_l = inner_l + 2.0 * inner_lip_t
        r_male = r_inner + inner_lip_t
        eff_lead = min(lip_lead_ch, inner_lip_t * 0.35, male_lip_h * 0.40)
        if eff_lead >= 0.10:
            straight_h = male_lip_h - eff_lead
            male_base = _rounded_box(male_outer_w, male_outer_l, straight_h + 0.2, r_male, parting_z - 0.2)
            male_tip = _loft_rounded_frustum(
                male_outer_w,
                male_outer_l,
                r_male,
                parting_z + straight_h,
                male_outer_w - 2.0 * eff_lead,
                male_outer_l - 2.0 * eff_lead,
                max(0.2, r_male - eff_lead),
                parting_z + male_lip_h,
            )
            male_lip = male_base + male_tip
        else:
            male_lip = _rounded_box(male_outer_w, male_outer_l, male_lip_h + 0.2, r_male, parting_z - 0.2)
        male_lip_hole = _rounded_box(inner_w, inner_l, male_lip_h + 0.5, r_inner, parting_z - 0.3)
        lower = lower + (male_lip - male_lip_hole)

        # Optional external mounting flanges (goal == "flange_mount")
        flange = shell_spec.get("flange_mount")
        if isinstance(flange, dict) and flange.get("enabled"):
            ear_w = float(flange["ear_width_mm"])
            ear_l = float(flange["ear_length_mm"])
            ear_t = float(flange["ear_thickness_mm"])
            ear_hole_r = float(flange["hole_diameter_mm"]) / 2.0
            for sign in (-1.0, 1.0):
                ear_x = sign * (outer_w / 2.0 + ear_w / 2.0 - 1.0)
                ear = _rounded_box(ear_w + 2.0, ear_l, ear_t, 2.0, outer_z_min).move(Location((ear_x, 0.0, 0.0)))
                hole_x = sign * (outer_w / 2.0 + ear_w / 2.0)
                hole = Cylinder(ear_hole_r, ear_t + 2.0, align=(Align.CENTER, Align.CENTER, Align.MIN)).move(
                    Location((hole_x, 0.0, outer_z_min - 1.0))
                )
                lower = lower + (ear - hole)

        # 2. Upper shell body (apply top edge finish on solid blank BEFORE cavity cut)
        upper_h = outer_z_max - parting_z
        upper: Any = _rounded_box(outer_w, outer_l, upper_h, r_outer, parting_z)
        upper = _apply_end_face_finish(
            upper, is_top=True, finish=edge_finish, body_h=upper_h, t_wall=t_wall
        )

        # Optional external rim collar on upper shell
        if delta_out > 1e-4:
            z_collar_top = min(outer_z_max - 0.9, parting_z + lip_h + 1.2)
            avail_up = z_collar_top - parting_z
            if avail_up > 0.4:
                h_ramp = min(delta_out, avail_up * 0.4)
                col_w = outer_w + 2.0 * delta_out
                col_l = outer_l + 2.0 * delta_out
                col_r = r_outer + delta_out
                band_up = _rounded_box(col_w, col_l, avail_up - h_ramp, col_r, parting_z)
                ramp_up = _loft_rounded_frustum(
                    col_w, col_l, col_r, parting_z + avail_up - h_ramp,
                    outer_w, outer_l, r_outer, z_collar_top,
                )
                upper = upper + band_up + ramp_up

        upper_cav = _rounded_box(inner_w, inner_l, inner_z_max - parting_z + 1.0, r_inner, parting_z - 1.0)
        upper = upper - upper_cav

        groove_w = inner_w + 2.0 * (inner_lip_t + lip_clr)
        groove_l = inner_l + 2.0 * (inner_lip_t + lip_clr)
        female_groove = _rounded_box(
            groove_w, groove_l, lip_h + 0.1, r_inner + inner_lip_t + lip_clr, parting_z - 0.1
        )
        upper = upper - female_groove

        # Optional cooling features on upper roof (conduction_pedestal vs convection_vents)
        th_sol = shell_spec.get("thermal_solution")
        if isinstance(th_sol, dict):
            cooling_mode = th_sol.get("cooling_mode")
            if cooling_mode == "conduction_pedestal":
                ped_xy_clip = _rounded_box(
                    inner_w, inner_l, (inner_z_max - parting_z) + 1.0, r_inner, parting_z - 0.5
                )
                for ped in th_sol.get("pedestals", []):
                    protrusion = float(ped.get("protrusion_height_mm", 0.0))
                    if protrusion < 0.20:
                        continue
                    px, py = float(ped["center_cad_mm"][0]), float(ped["center_cad_mm"][1])
                    pw = float(ped["width_mm"])
                    pl = float(ped["length_mm"])
                    bot_z = float(ped["bottom_z_mm"])
                    ped_r = min(1.0, pw * 0.2, pl * 0.2)
                    ped_solid: Any = _rounded_box(pw, pl, protrusion + 0.30, ped_r, bot_z).move(
                        Location((px, py, 0.0))
                    )
                    # Subtract 0.4 mm safety boxes of all OTHER components to guarantee C03 == 0.0
                    for comp in board_features.get("components", []):
                        if comp["designator"] == ped["designator"]:
                            continue
                        b3 = comp["bbox_3d_mm"]
                        if float(b3["zmax"]) + 0.40 <= bot_z:
                            continue
                        dx = float(b3["xmax"]) - float(b3["xmin"]) + 0.80
                        dy = float(b3["ymax"]) - float(b3["ymin"]) + 0.80
                        dz = float(b3["zmax"]) - float(b3["zmin"]) + 0.80
                        ccx = (float(b3["xmin"]) + float(b3["xmax"])) / 2.0 + shift_x
                        ccy = (float(b3["ymin"]) + float(b3["ymax"])) / 2.0 + shift_y
                        ccz = (float(b3["zmin"]) + float(b3["zmax"])) / 2.0
                        ped_solid = ped_solid - Box(dx, dy, dz).move(Location((ccx, ccy, ccz)))
                    ped_clipped = ped_solid & ped_xy_clip
                    if list(ped_clipped.solids()):
                        upper = upper + ped_clipped

                # Outer roof blind fin grooves (never pierce inner cavity)
                fin_cnt = int(th_sol.get("fin_groove_count") or 0)
                fin_depth = float(th_sol.get("fin_groove_depth_mm") or 0.0)
                if fin_cnt > 0 and fin_depth >= 0.20 and (t_wall - fin_depth) >= 1.0 - 1e-9:
                    g_w = 2.0
                    g_pitch = 4.0
                    max_fit = max(0, int((inner_w - 6.0) // g_pitch))
                    eff_cnt = min(fin_cnt, max_fit)
                    g_len = max(8.0, inner_l - 12.0)
                    if eff_cnt > 0 and g_len > 4.0:
                        start_x = -0.5 * (eff_cnt - 1) * g_pitch
                        for idx in range(eff_cnt):
                            gx = start_x + idx * g_pitch
                            groove = Box(
                                g_w, g_len, fin_depth + 0.5, align=(Align.CENTER, Align.CENTER, Align.MIN)
                            ).move(Location((gx, 0.0, outer_z_max - fin_depth)))
                            upper = upper - groove
            elif int(th_sol.get("vent_slot_count") or 0) > 0:
                v_cnt = int(th_sol["vent_slot_count"])
                v_w = float(th_sol.get("vent_slot_width_mm") or 2.0)
                v_rib = float(th_sol.get("vent_rib_width_mm") or 2.0)
                pitch = v_w + v_rib
                slot_len = min(inner_l * 0.45, max(8.0, inner_l - 16.0))
                start_x = -0.5 * (v_cnt - 1) * pitch
                for idx in range(v_cnt):
                    sx = start_x + idx * pitch
                    slot = Box(v_w, slot_len, t_wall + 4.0).move(Location((sx, 0.0, outer_z_max - t_wall / 2.0)))
                    upper = upper - slot

        # Pre-load optional external PCBA STEP so upper screw boss seat clears mil-rounding skin thickness
        board_t = float(enc["board_thickness_mm"])
        aligned_external_pcb: Compound | None = None
        boss_seat_z = board_t
        if pcba_step_path is not None:
            aligned_external_pcb, ext_plate_zmax = _load_aligned_pcba_step(
                pcba_step_path, staging_dir, expected_board_t_mm=board_t
            )
            boss_seat_z = max(board_t, ext_plate_zmax + 0.001)

        # 3. Screw bosses & true 45.0-deg right-triangular stiffening ribs (with component-safe near-wall bridging)
        bosses = shell_spec["fastening"]["screw_bosses"]
        upper_rib_clip = _rounded_box(
            inner_w + 0.6, inner_l + 0.6, inner_z_max - boss_seat_z + 0.3, r_inner + 0.3, boss_seat_z
        )
        lower_rib_clip = _rounded_box(
            inner_w + 0.6, inner_l + 0.6, max(0.5, 0.0 - inner_z_min + 0.3), r_inner + 0.3, inner_z_min - 0.3
        )

        # Build component 3D guard boxes (0.35 mm clearance margin) shared by rib bridging & edge slots
        comp_guard_boxes: list[Solid] = []
        for comp in board_features.get("components", []):
            b3 = comp["bbox_3d_mm"]
            dx = float(b3["xmax"]) - float(b3["xmin"]) + 0.70
            dy = float(b3["ymax"]) - float(b3["ymin"]) + 0.70
            dz = float(b3["zmax"]) - float(b3["zmin"]) + 0.70
            if dx <= 0.1 or dy <= 0.1 or dz <= 0.1:
                continue
            ccx = (float(b3["xmin"]) + float(b3["xmax"])) / 2.0 + shift_x
            ccy = (float(b3["ymin"]) + float(b3["ymax"])) / 2.0 + shift_y
            ccz = (float(b3["zmin"]) + float(b3["zmax"])) / 2.0
            comp_guard_boxes.append(Box(dx, dy, dz).move(Location((ccx, ccy, ccz))))

        for boss in bosses:
            bx, by = float(boss["center_cad_mm"][0]), float(boss["center_cad_mm"][1])
            rib_cnt = int(boss.get("rib_count", 0))
            rib_t = float(boss.get("rib_thickness_mm", 1.0))

            lower_boss_h = 0.0 - inner_z_min
            l_od = float(boss["lower_od_mm"])
            l_id = float(boss["lower_id_mm"])
            if lower_boss_h > 0.2:
                standoff = Cylinder(
                    l_od / 2.0,
                    lower_boss_h + 0.2,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                ).move(Location((bx, by, inner_z_min - 0.2)))
                lower = lower + standoff

                if rib_cnt >= 4 and lower_boss_h >= 2.5 and rib_t >= 0.5:
                    r_boss_l = l_od / 2.0
                    r0_l = max(l_id / 2.0 + 0.2, r_boss_l - 0.4)
                    embed_l = r_boss_l - r0_l
                    max_vert_l = lower_boss_h - 0.4
                    leg_out_l = min(2.0, max_vert_l - embed_l)
                    dists = {
                        "+X": inner_w / 2.0 - bx,
                        "-X": inner_w / 2.0 + bx,
                        "+Y": inner_l / 2.0 - by,
                        "-Y": inner_l / 2.0 + by,
                    }
                    for dname, d_wall in dists.items():
                        w_gap = d_wall - r_boss_l
                        rib_c = None
                        if 0.0 < w_gap < 2.5 and max_vert_l >= (d_wall - r0_l) + 0.5:
                            cand_s = _make_45deg_triangular_rib(
                                bx,
                                by,
                                dname,
                                r0_l,
                                r_boss_l,
                                leg_out_l,
                                inner_z_min,
                                False,
                                rib_t,
                                bridge_d_wall=d_wall,
                            )
                            cand_c = cand_s & lower_rib_clip
                            if list(cand_c.solids()) and not any(_shapes_intersect(cand_c, gb) for gb in comp_guard_boxes):
                                rib_c = cand_c
                        if rib_c is None and leg_out_l >= 0.6 and w_gap >= leg_out_l + 0.1:
                            cand_s = _make_45deg_triangular_rib(
                                bx, by, dname, r0_l, r_boss_l, leg_out_l, inner_z_min, False, rib_t
                            )
                            cand_c = cand_s & lower_rib_clip
                            if list(cand_c.solids()) and not any(_shapes_intersect(cand_c, gb) for gb in comp_guard_boxes):
                                rib_c = cand_c
                        if rib_c is not None:
                            lower = lower + rib_c

            thru_h = 0.0 - outer_z_min + 0.4
            thru_cyl = Cylinder(
                l_id / 2.0,
                thru_h,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            ).move(Location((bx, by, outer_z_min - 0.2)))
            lower = lower - thru_cyl

            cbore_depth = max(0.0, t_wall - 1.2)
            if cbore_depth >= 0.4:
                cbore_cyl = Cylinder(
                    float(boss["cbore_dia_mm"]) / 2.0,
                    cbore_depth + 0.1,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                ).move(Location((bx, by, outer_z_min - 0.1)))
                lower = lower - cbore_cyl

            upper_boss_h = inner_z_max - boss_seat_z
            if upper_boss_h > 0.5:
                u_od = float(boss["upper_od_mm"])
                u_id = float(boss["upper_id_mm"])
                u_boss = Cylinder(
                    u_od / 2.0,
                    upper_boss_h + 0.2,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                ).move(Location((bx, by, boss_seat_z)))
                upper = upper + u_boss

                if rib_cnt >= 4 and upper_boss_h > 2.5 and rib_t >= 0.5:
                    r_boss_u = u_od / 2.0
                    r0_u = max(u_id / 2.0 + 0.2, r_boss_u - 0.4)
                    embed_u = r_boss_u - r0_u
                    max_vert_u = upper_boss_h - 0.4
                    leg_out_u = min(2.0, max_vert_u - embed_u)
                    dists = {
                        "+X": inner_w / 2.0 - bx,
                        "-X": inner_w / 2.0 + bx,
                        "+Y": inner_l / 2.0 - by,
                        "-Y": inner_l / 2.0 + by,
                    }
                    for dname, d_wall in dists.items():
                        w_gap = d_wall - r_boss_u
                        rib_c = None
                        if 0.0 < w_gap < 2.5 and max_vert_u >= (d_wall - r0_u) + 0.5:
                            cand_s = _make_45deg_triangular_rib(
                                bx,
                                by,
                                dname,
                                r0_u,
                                r_boss_u,
                                leg_out_u,
                                inner_z_max,
                                True,
                                rib_t,
                                bridge_d_wall=d_wall,
                            )
                            cand_c = cand_s & upper_rib_clip
                            if list(cand_c.solids()) and not any(_shapes_intersect(cand_c, gb) for gb in comp_guard_boxes):
                                rib_c = cand_c
                        if rib_c is None and leg_out_u >= 0.6 and w_gap >= leg_out_u + 0.1:
                            cand_s = _make_45deg_triangular_rib(
                                bx, by, dname, r0_u, r_boss_u, leg_out_u, inner_z_max, True, rib_t
                            )
                            cand_c = cand_s & upper_rib_clip
                            if list(cand_c.solids()) and not any(_shapes_intersect(cand_c, gb) for gb in comp_guard_boxes):
                                rib_c = cand_c
                        if rib_c is not None:
                            upper = upper + rib_c

                pilot_depth = max(0.5, upper_boss_h - 0.5)
                u_pilot = Cylinder(
                    u_id / 2.0,
                    pilot_depth + 0.2,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                ).move(Location((bx, by, board_t - 0.2)))
                upper = upper - u_pilot

        # 3b. Optional board_edge_slot clamping ledges (when datum_mode == "board_edge_slot" and no screw bosses)
        bes = shell_spec.get("board_edge_slots")
        if isinstance(bes, dict) and bes.get("enabled") and not bosses:
            ledge_w = float(bes.get("ledge_width_mm", 0.8))
            low_h = min(float(bes.get("lower_support_height_mm", 1.0)), max(0.3, 0.0 - inner_z_min - 0.1))
            up_h = min(float(bes.get("upper_clamp_height_mm", 1.0)), max(0.3, inner_z_max - board_t - 0.2))
            clamp_gap = float(bes.get("clamp_z_gap_mm", 0.05))
            ledge_len = min(8.0, max(3.5, inner_w * 0.18))
            x_off = max(0.0, inner_w / 2.0 - r_inner - ledge_len / 2.0 - 1.5)
            x_positions = [-x_off, x_off] if x_off > ledge_len * 0.6 else [0.0]

            for side_sign in (-1.0, 1.0):
                face_name = "north" if side_sign > 0 else "south"
                face_cutouts = [c for c in shell_spec.get("cutouts", []) if c["access_face"] == face_name]
                for lx in x_positions:
                    # Skip if overlapping a cutout on this face
                    if any(
                        abs(lx - float(c["center_on_face_cad_mm"][0])) < (float(c["cutout_width_mm"]) / 2.0 + ledge_len / 2.0 + 1.5)
                        for c in face_cutouts
                    ):
                        continue
                    ly = side_sign * (inner_l / 2.0 - (ledge_w - 0.3) / 2.0)
                    if low_h >= 0.3:
                        low_ledge: Any = Box(
                            ledge_len, ledge_w + 0.3, low_h, align=(Align.CENTER, Align.CENTER, Align.MAX)
                        ).move(Location((lx, ly, 0.0)))
                        for gb in comp_guard_boxes:
                            low_ledge = low_ledge - gb
                        if list(low_ledge.solids()):
                            lower = lower + low_ledge
                    if up_h >= 0.3 and (inner_z_max - (parting_z + lip_h)) >= 0.8:
                        anchor_top_z = min(inner_z_max - 0.1, parting_z + lip_h + 1.2)
                        anchor_bot_z = parting_z + lip_h + 0.1
                        # Vertical clamp finger clears the male lip radially by 0.05 mm
                        finger_thick = max(0.5, ledge_w - 0.05)
                        finger_y = side_sign * (inner_l / 2.0 - 0.05 - finger_thick / 2.0)
                        finger_h = anchor_top_z - (board_t + clamp_gap)
                        anchor_y = side_sign * (inner_l / 2.0 - (ledge_w - 0.35) / 2.0)
                        anchor_h = max(0.4, anchor_top_z - anchor_bot_z)
                        if finger_h >= 0.4:
                            finger: Any = Box(
                                ledge_len, finger_thick, finger_h, align=(Align.CENTER, Align.CENTER, Align.MIN)
                            ).move(Location((lx, finger_y, board_t + clamp_gap)))
                            anchor: Any = Box(
                                ledge_len, ledge_w + 0.35, anchor_h, align=(Align.CENTER, Align.CENTER, Align.MIN)
                            ).move(Location((lx, anchor_y, anchor_bot_z)))
                            up_ledge: Any = finger + anchor
                            for gb in comp_guard_boxes:
                                up_ledge = up_ledge - gb
                            if list(up_ledge.solids()):
                                upper = upper + up_ledge

        # 4. Connector cutouts (with constructive 45-deg flare & clamped overmold recess)
        end_fin_sz = (
            float(edge_finish.get("size_mm", 0.0))
            if isinstance(edge_finish, dict) and edge_finish.get("style", "none") != "none"
            else 0.0
        )
        for cutout in shell_spec.get("cutouts", []):
            prism = _cutout_prism(
                cutout,
                outer_w,
                outer_l,
                outer_z_min,
                outer_z_max,
                t_wall,
                wall_outer_offset=delta_out,
                r_outer=r_outer,
                end_finish_size=end_fin_sz,
            )
            lower = lower - prism
            upper = upper - prism

        lower_solids = list(lower.solids())
        upper_solids = list(upper.solids())
        if len(lower_solids) != 1 or len(upper_solids) != 1:
            raise MechEDAError(
                ErrorCode.ERR_CAD_EXPORT_FAILED,
                (
                    f"Shell split integrity failed: lower_solids={len(lower_solids)}, "
                    f"upper_solids={len(upper_solids)} (expected 1 each)."
                ),
                details={"lower_solids": len(lower_solids), "upper_solids": len(upper_solids)},
            )

        lower_solid = lower_solids[0]
        upper_solid = upper_solids[0]
        lower_part = Part() + lower_solid
        upper_part = Part() + upper_solid
        lower_part.label = "lower_shell"
        upper_part.label = "upper_shell"
        _shell_palette: dict[str, tuple[Color, Color]] = {
            "cnc_alu": (Color(0.24, 0.30, 0.38), Color(0.68, 0.76, 0.86)),
            "3d_print_resin": (Color(0.46, 0.54, 0.64), Color(0.88, 0.89, 0.91)),
            "3d_print_nylon": (Color(0.22, 0.24, 0.28), Color(0.46, 0.50, 0.55)),
            "injection_mold": (Color(0.30, 0.34, 0.40), Color(0.84, 0.86, 0.89)),
        }
        lower_col, upper_col = _shell_palette.get(
            process,
            (Color(0.35, 0.40, 0.48), Color(0.80, 0.83, 0.87)),
        )
        lower_part.color = lower_col
        upper_part.color = upper_col

        # 5. PCB assembly solid & full assembly STEP (optional real PCBA STEP alignment)
        if aligned_external_pcb is not None:
            pcb_compound = aligned_external_pcb
        else:
            _, pcb_compound = _build_pcb_assembly(board_features, shell_spec)
        assembly = Compound(children=[lower_part, upper_part, pcb_compound])
        assembly.label = "assembly_check"

        # 6. Export into staging directory first (atomic commit to out_dir on success)
        staged_files: list[tuple[str, Path, float, int | None]] = []
        lin_defl = 0.02
        ang_defl = 0.1

        for name, shape, vol in (
            ("lower_shell.step", lower_part, float(lower_solid.volume)),
            ("upper_shell.step", upper_part, float(upper_solid.volume)),
            ("pcb_assembly.step", pcb_compound, float(pcb_compound.volume)),
            ("assembly_check.step", assembly, float(assembly.volume)),
        ):
            sp = staging_dir / name
            export_step(shape, str(sp))
            _strip_step_overriding_styles(sp)
            staged_files.append((name, sp, vol, None))

        if export_policy.get("require_separate_single_body_stl"):
            for name, shape, vol in (
                ("lower_shell.stl", lower_solid, float(lower_solid.volume)),
                ("upper_shell.stl", upper_solid, float(upper_solid.volume)),
            ):
                sp = staging_dir / name
                export_stl(shape, str(sp), tolerance=lin_defl, angular_tolerance=ang_defl)
                staged_files.append((name, sp, vol, 1))

        # Commit staged files atomically into out_dir (cross-drive safe via local .tmp + replace)
        artifacts: dict[str, dict[str, Any]] = {}
        for name, sp, vol, scnt in staged_files:
            final_path = out_dir / name
            tmp_final = out_dir / (name + ".tmp")
            shutil.copy2(sp, tmp_final)
            tmp_final.replace(final_path)
            entry: dict[str, Any] = {
                "path": str(final_path),
                "sha256": sha256_file(final_path),
                "brep_volume_mm3": round(vol, 4),
            }
            if scnt is not None:
                entry["solids_count"] = scnt
            artifacts[name] = entry

        manifest: dict[str, Any] = {
            "schema_version": "1.0.0",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "process": process,
            "goal": shell_spec["goal"],
            "inputs": {
                "board_features_sha256": (
                    sha256_file(board_features_path)
                    if board_features_path and board_features_path.exists()
                    else shell_spec["provenance"]["source_board_sha256"]
                ),
                "shell_spec_sha256": (
                    sha256_file(shell_spec_path)
                    if shell_spec_path and shell_spec_path.exists()
                    else None
                ),
                "eprj3_sha256": board_features["source"].get("eprj3_sha256"),
                "pcba_step_source": str(pcba_step_path.resolve()) if pcba_step_path is not None else None,
            },
            "mesh_discretization": {
                "linear_deflection_mm": lin_defl,
                "angular_deflection_rad": ang_defl,
            },
            "tool_versions": {
                "mecheda_sync": __version__,
                "build123d": getattr(bd, "__version__", "unknown"),
                "constraints_v1": constraints["schema_version"],
            },
            "artifacts": artifacts,
        }

        tmp_manifest = out_dir / "run_manifest.json.tmp"
        tmp_manifest.write_text(json.dumps(manifest, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        tmp_manifest.replace(out_dir / "run_manifest.json")
        return manifest
    except MechEDAError:
        raise
    except Exception as exc:
        raise MechEDAError(
            ErrorCode.ERR_CAD_EXPORT_FAILED,
            f"build123d CAD generation or export failed: {exc}",
            details={"process": process, "error": str(exc)},
        ) from exc
    finally:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
