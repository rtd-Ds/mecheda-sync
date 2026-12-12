"""Parametric build123d enclosure generator and atomic process-aware CAD exporter.

Coordinate system (docs/04_sw_preferences.md):
- XY origin: PCB 2D bounding box center (0, 0)
- Z origin: PCB bottom face Z = 0 (PCB occupies [0, board_thickness])
"""

from __future__ import annotations

import json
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
    Compound,
    Cylinder,
    Face,
    Location,
    Polygon as BdPolygon,
    Rotation,
    Solid,
    export_step,
    export_stl,
    extrude,
    fillet,
)

from mecheda import __version__
from mecheda.errors import ErrorCode, MechEDAError
from mecheda.solver.rules import load_constraints, sha256_file, validate_against_schema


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


def _cutout_prism(
    cutout: dict[str, Any],
    outer_w: float,
    outer_l: float,
    outer_z_min: float,
    outer_z_max: float,
    t_wall: float,
) -> Solid:
    """Build a cutting prism for an orthogonal wall/top/bottom connector cutout."""
    face = cutout["access_face"]
    shape = cutout.get("shape", "rect")
    cw = float(cutout["cutout_width_mm"])
    ch = float(cutout["cutout_height_mm"])
    cr = float(cutout.get("corner_radius_mm", 0.0))
    u, z = float(cutout["center_on_face_cad_mm"][0]), float(cutout["center_on_face_cad_mm"][1])
    depth = max(14.0, 4.0 * t_wall)

    if shape == "circle":
        r = max(cw, ch) / 2.0
        if face in {"north", "south"}:
            y_pos = (outer_l / 2.0) if face == "north" else (-outer_l / 2.0)
            return Cylinder(r, depth, rotation=Rotation(90, 0, 0)).move(Location((u, y_pos, z)))
        if face in {"east", "west"}:
            x_pos = (outer_w / 2.0) if face == "east" else (-outer_w / 2.0)
            return Cylinder(r, depth, rotation=Rotation(0, 90, 0)).move(Location((x_pos, u, z)))
        z_pos = outer_z_max if face == "top" else outer_z_min
        return Cylinder(r, depth).move(Location((u, z, z_pos)))

    prism = Box(cw, ch, depth)
    eff_r = (min(cw, ch) * 0.49) if shape == "stadium" else min(cr, cw * 0.35, ch * 0.35)
    if shape in {"rounded_rect", "stadium"} and eff_r > 0.05:
        prism = fillet(prism.edges().filter_by(Axis.Z), radius=eff_r)

    if face == "north":
        return prism.rotate(Axis.X, -90).move(Location((u, outer_l / 2.0, z)))
    if face == "south":
        return prism.rotate(Axis.X, 90).move(Location((u, -outer_l / 2.0, z)))
    if face == "east":
        return prism.rotate(Axis.Z, 90).rotate(Axis.Y, 90).move(Location((outer_w / 2.0, u, z)))
    if face == "west":
        return prism.rotate(Axis.Z, 90).rotate(Axis.Y, -90).move(Location((-outer_w / 2.0, u, z)))
    if face == "top":
        return prism.move(Location((u, z, outer_z_max)))
    return prism.move(Location((u, z, outer_z_min)))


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
                cut_face = Face(BdPolygon(*pts, align=None))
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

    parts: list[Any] = [pcb_plate]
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
        parts.append(Box(dx, dy, dz).move(Location((cx, cy, cz))))

    pcb_compound = Compound(children=parts)
    pcb_compound.label = "pcb_assembly"
    return pcb_plate, pcb_compound


def build_enclosure_cad(
    board_features: dict[str, Any],
    shell_spec: dict[str, Any],
    out_dir: Path,
    *,
    board_features_path: Path | None = None,
    shell_spec_path: Path | None = None,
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

    lip_h = float(lip["lip_height_mm"])
    lip_clr = float(lip["lip_clearance_mm"])
    lip_tip_gap = float(lip["lip_axial_tip_gap_mm"])
    inner_lip_t = float(lip["inner_lip_thickness_mm"])

    # Stage in system temp (ASCII-safe for OpenCASCADE StlAPI_Writer on non-ASCII Windows paths)
    staging_dir = Path(tempfile.mkdtemp(prefix="mecheda_stage_"))
    try:
        # 1. Lower shell body
        lower_h = parting_z - outer_z_min
        lower: Any = _rounded_box(outer_w, outer_l, lower_h, r_outer, outer_z_min)
        lower_cav = _rounded_box(inner_w, inner_l, parting_z - inner_z_min + 1.0, r_inner, inner_z_min)
        lower = lower - lower_cav

        male_lip_h = max(0.4, lip_h - lip_tip_gap)
        male_outer_w = inner_w + 2.0 * inner_lip_t
        male_outer_l = inner_l + 2.0 * inner_lip_t
        male_lip = _rounded_box(male_outer_w, male_outer_l, male_lip_h, r_inner + inner_lip_t, parting_z)
        male_lip_hole = _rounded_box(inner_w, inner_l, male_lip_h + 0.2, r_inner, parting_z - 0.1)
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

        # 2. Upper shell body
        upper_h = outer_z_max - parting_z
        upper: Any = _rounded_box(outer_w, outer_l, upper_h, r_outer, parting_z)
        upper_cav = _rounded_box(inner_w, inner_l, inner_z_max - parting_z + 1.0, r_inner, parting_z - 1.0)
        upper = upper - upper_cav

        groove_w = inner_w + 2.0 * (inner_lip_t + lip_clr)
        groove_l = inner_l + 2.0 * (inner_lip_t + lip_clr)
        female_groove = _rounded_box(
            groove_w, groove_l, lip_h + 0.1, r_inner + inner_lip_t + lip_clr, parting_z - 0.1
        )
        upper = upper - female_groove

        # Optional cooling vent slots on upper roof (goal == "thermal_coupled")
        th_sol = shell_spec.get("thermal_solution")
        if isinstance(th_sol, dict) and int(th_sol.get("vent_slot_count") or 0) > 0:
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

        # 3. Screw bosses & root stiffening ribs
        bosses = shell_spec["fastening"]["screw_bosses"]
        board_t = float(enc["board_thickness_mm"])
        upper_cav_clip = _rounded_box(inner_w, inner_l, inner_z_max - board_t, r_inner, board_t)

        for boss in bosses:
            bx, by = float(boss["center_cad_mm"][0]), float(boss["center_cad_mm"][1])
            rib_cnt = int(boss.get("rib_count", 0))
            rib_t = float(boss.get("rib_thickness_mm", 1.0))

            lower_boss_h = 0.0 - inner_z_min
            if lower_boss_h > 0.2:
                standoff = Cylinder(
                    float(boss["lower_od_mm"]) / 2.0,
                    lower_boss_h,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                ).move(Location((bx, by, inner_z_min)))
                lower = lower + standoff

            thru_h = 0.0 - outer_z_min + 0.4
            thru_cyl = Cylinder(
                float(boss["lower_id_mm"]) / 2.0,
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

            upper_boss_h = inner_z_max - board_t
            if upper_boss_h > 0.5:
                u_od = float(boss["upper_od_mm"])
                u_boss = Cylinder(
                    u_od / 2.0,
                    upper_boss_h,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                ).move(Location((bx, by, board_t)))
                upper = upper + u_boss

                if rib_cnt >= 4 and upper_boss_h > 3.0 and rib_t >= 0.5:
                    rib_h = min(upper_boss_h * 0.45, max(1.0, upper_boss_h - 2.0))
                    rib_span = u_od + 2.4
                    rib_x = Box(rib_span, rib_t, rib_h, align=(Align.CENTER, Align.CENTER, Align.MAX)).move(
                        Location((bx, by, inner_z_max))
                    )
                    rib_y = Box(rib_t, rib_span, rib_h, align=(Align.CENTER, Align.CENTER, Align.MAX)).move(
                        Location((bx, by, inner_z_max))
                    )
                    upper = upper + ((rib_x + rib_y) & upper_cav_clip)

                pilot_depth = max(0.5, upper_boss_h - 0.5)
                u_pilot = Cylinder(
                    float(boss["upper_id_mm"]) / 2.0,
                    pilot_depth + 0.2,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                ).move(Location((bx, by, board_t - 0.2)))
                upper = upper - u_pilot

        # 4. Connector cutouts
        for cutout in shell_spec.get("cutouts", []):
            prism = _cutout_prism(cutout, outer_w, outer_l, outer_z_min, outer_z_max, t_wall)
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
        lower_solid.label = "lower_shell"
        upper_solid.label = "upper_shell"

        # 5. PCB assembly solid & full assembly STEP
        _, pcb_compound = _build_pcb_assembly(board_features, shell_spec)
        assembly = Compound(children=[lower_solid, upper_solid, pcb_compound])
        assembly.label = "assembly_check"

        # 6. Export into staging directory first (atomic commit to out_dir on success)
        staged_files: list[tuple[str, Path, float, int | None]] = []
        lin_defl = 0.02
        ang_defl = 0.1

        for name, shape, vol in (
            ("lower_shell.step", lower_solid, float(lower_solid.volume)),
            ("upper_shell.step", upper_solid, float(upper_solid.volume)),
            ("pcb_assembly.step", pcb_compound, float(pcb_compound.volume)),
            ("assembly_check.step", assembly, float(assembly.volume)),
        ):
            sp = staging_dir / name
            export_step(shape, str(sp))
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
