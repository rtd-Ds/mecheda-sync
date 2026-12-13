"""Transactional Level 1 / Level 2 safe writeback to .eprj3 / .epcb2.

Enforces docs/01_interfaces_and_rules.md Section 2 & SKILL.md Section 4.1:
- Validates shell_spec schema and project SHA-256 / board-size lineage before writing.
- Propagates envelope_box mode from shell_spec.provenance.geometry_mode.
- Preserves original .bak restore point without overwriting; subsequent runs create timestamped backups.
- Level 1 writes BOTH REGION (`MECHEDA_L1_ENVELOPE`) AND numeric HEIGHT RULE + RULE_SELECTOR.
- Level 2 refuses routed PCBs without `--allow-ripup`, requires explicit `component_moves`,
  updates COMPONENT x/y coordinates, and rips up touching copper tracks when authorized.
- Marks unverified offline runs (`run_cli_verify=False`) explicitly as `committed_unverified`.
"""

from __future__ import annotations

import json
import math
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from shapely.geometry import Polygon as ShapelyPolygon, box as shapely_box

from mecheda.eda.epcb2_parser import MIL_TO_MM, extract_board_features, parse_epcb2_documents, resolve_epcb2_path
from mecheda.eda.lceda_cli import format_validate_file, run_headless_drc
from mecheda.errors import ErrorCode, MechEDAError
from mecheda.solver.rules import sha256_file, validate_against_schema

MM_TO_MIL = 1.0 / MIL_TO_MM


def _create_non_destructive_backup(path: Path) -> Path:
    """Create `<file>.bak` on first write; if already present, create a timestamped backup."""
    primary_bak = path.with_suffix(path.suffix + ".bak")
    if not primary_bak.exists():
        shutil.copy2(path, primary_bak)
        return primary_bak
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    ts_bak = path.with_suffix(path.suffix + f".bak.{ts}")
    shutil.copy2(path, ts_bak)
    return ts_bak


def writeback_project(
    project_path: Path,
    shell_spec: dict[str, Any],
    *,
    level: int = 1,
    allow_ripup: bool = False,
    run_cli_verify: bool = True,
    component_moves: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Safely write enclosure constraints back to .eprj3 with lineage check, backup, and rollback."""
    if level not in (1, 2):
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            f"Unsupported writeback level: {level} (expected 1 or 2).",
        )

    validate_against_schema(shell_spec, "shell_spec.schema.json")

    # Verify project provenance lineage before writing
    expected_eprj3_sha = shell_spec["provenance"].get("source_eprj3_sha256")
    actual_eprj3_sha = sha256_file(project_path)
    if expected_eprj3_sha and expected_eprj3_sha != actual_eprj3_sha:
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            "shell_spec.provenance.source_eprj3_sha256 does not match target .eprj3 file.",
            details={"expected": expected_eprj3_sha, "actual": actual_eprj3_sha},
        )

    envelope_mode = shell_spec["provenance"].get("geometry_mode") == "envelope_box"
    features = extract_board_features(project_path, envelope_box=envelope_mode)

    # Verify board dimensions still match shell_spec within 0.05 mm
    bf_w = float(features["board"]["bbox_2d_mm"]["xmax"]) - float(features["board"]["bbox_2d_mm"]["xmin"])
    bf_h = float(features["board"]["bbox_2d_mm"]["ymax"]) - float(features["board"]["bbox_2d_mm"]["ymin"])
    ss_w = float(shell_spec["enclosure"]["board_width_mm"])
    ss_h = float(shell_spec["enclosure"]["board_height_mm"])
    if abs(bf_w - ss_w) > 0.05 or abs(bf_h - ss_h) > 0.05:
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            f"Board size mismatch between target project ({bf_w:.2f}x{bf_h:.2f}mm) and shell_spec ({ss_w:.2f}x{ss_h:.2f}mm).",
            details={"project_mm": [bf_w, bf_h], "shell_spec_mm": [ss_w, ss_h]},
        )

    is_routed = bool(features["routing_state"]["is_routed"])
    if level == 2 and is_routed and not allow_ripup:
        raise MechEDAError(
            ErrorCode.ERR_ROUTED_BOARD_UNSAFE_MOVE,
            (
                "Refused Level 2 component relocation on a routed PCB "
                f"(tracks={features['routing_state']['track_count']}, "
                f"vias={features['routing_state']['via_count']}) without --allow-ripup."
            ),
            details={"routing_state": features["routing_state"], "level": level},
        )

    if level == 2 and not component_moves:
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            "Level 2 writeback requires at least one explicit component move ({designator, dx_mm, dy_mm}).",
        )

    _, epcb2_path = resolve_epcb2_path(project_path)
    parsed = parse_epcb2_documents(epcb2_path)
    pcb_records = parsed["pcb"]
    next_ticket = int(parsed["max_ticket"]) + 1

    drc_before: dict[str, Any] | None = None
    if run_cli_verify:
        drc_before = run_headless_drc(project_path)

    eprj3_bak = _create_non_destructive_backup(project_path)
    epcb2_bak = _create_non_destructive_backup(epcb2_path)

    ox, oy = features["coordinate_system"]["origin_offset_mm"]
    bw = float(features["board"]["bbox_2d_mm"]["xmax"])
    bh = float(features["board"]["bbox_2d_mm"]["ymax"])
    x0_mil = round((0.0 - ox) * MM_TO_MIL, 2)
    y0_mil = round((0.0 - oy) * MM_TO_MIL, 2)
    x1_mil = round((bw - ox) * MM_TO_MIL, 2)
    y1_mil = round((bh - oy) * MM_TO_MIL, 2)

    max_comp_height_mm = round(
        float(shell_spec["enclosure"]["inner_z_max_mm"]) - float(shell_spec["enclosure"]["board_thickness_mm"]),
        3,
    )

    records_to_append: list[str] = []
    changed_objects: list[dict[str, Any]] = []

    def _add_record(outer: dict[str, Any], inner: dict[str, Any] | None) -> None:
        if inner is None:
            records_to_append.append(f"{json.dumps(outer, separators=(',', ':'))}||")
        else:
            records_to_append.append(
                f"{json.dumps(outer, separators=(',', ':'))}||{json.dumps(inner, separators=(',', ':'))}"
            )

    # 1a. Level 1 Global Envelope REGION + numeric HEIGHT RULE + RULE_SELECTOR binding
    # Written BEFORE local pedestal rules so EasyEDA Pro's primary HEIGHT rule stays at global max_comp_height_mm
    # (never falsely tightening board-wide height to a lower pedestal height).
    region_id = "MECHEDA_L1_ENVELOPE"
    rule_id = '["RULE","HEIGHT","MECHEDA_L1_HEIGHT"]'
    selector_id = "MECHEDA_L1_HEIGHT_SEL"

    _add_record(
        {"type": "REGION", "id": region_id, "ticket": next_ticket},
        {
            "partitionId": "",
            "layerId": 1,
            "groupId": 0,
            "locked": False,
            "zIndex": -1,
            "width": 10,
            "regionType": "CONSTRAINT",
            "name": f"MechEDA_MaxH_{max_comp_height_mm:.2f}mm",
            "prohibitType": [],
            "path": [[x0_mil, y0_mil, "L", x1_mil, y0_mil, x1_mil, y1_mil, x0_mil, y1_mil, x0_mil, y0_mil]],
        },
    )
    changed_objects.append(
        {"action": "upsert_level1_region", "type": "REGION", "id": region_id, "ticket": next_ticket}
    )
    next_ticket += 1

    max_comp_height_mil = round(max_comp_height_mm * MM_TO_MIL, 4)

    _add_record(
        {"type": "RULE", "id": rule_id, "ticket": next_ticket},
        {
            "ruleState": "CUSTOM",
            "ruleContext": {"unit": "mm", "maxHeight": max_comp_height_mil},
        },
    )
    changed_objects.append(
        {
            "action": "upsert_height_rule",
            "type": "RULE",
            "id": rule_id,
            "ticket": next_ticket,
            "max_height_mm": max_comp_height_mm,
        }
    )
    next_ticket += 1

    _add_record(
        {"type": "RULE_SELECTOR", "id": selector_id, "ticket": next_ticket},
        {"ruleSelect": ["REGION", region_id], "ruleId": rule_id},
    )
    changed_objects.append(
        {"action": "bind_height_rule_selector", "type": "RULE_SELECTOR", "id": selector_id, "ticket": next_ticket}
    )
    next_ticket += 1

    # 1b. Level 1 Screw Boss anti-crush keepout rings (MECHEDA_BOSS_KO_<hole_id>)
    shift_x, shift_y = shell_spec["cad_origin_policy"]["pcb_center_shift_mm"]
    comp_boxes_top = [
        shapely_box(
            float(c["bbox_2d_mm"]["xmin"]),
            float(c["bbox_2d_mm"]["ymin"]),
            float(c["bbox_2d_mm"]["xmax"]),
            float(c["bbox_2d_mm"]["ymax"]),
        )
        for c in features.get("components", [])
        if c.get("side", "top") == "top"
    ]
    board_clip = shapely_box(0.2, 0.2, max(0.4, bw - 0.2), max(0.4, bh - 0.2))

    for boss in shell_spec.get("fastening", {}).get("screw_bosses", []):
        hole_id = str(boss["hole_id"])
        bx_mm = float(boss["center_cad_mm"][0]) - float(shift_x)
        by_mm = float(boss["center_cad_mm"][1]) - float(shift_y)
        r_ko = float(boss["upper_od_mm"]) / 2.0 + 0.80

        oct_pts = [
            (
                bx_mm + r_ko * math.cos(2.0 * math.pi * i / 8.0),
                by_mm + r_ko * math.sin(2.0 * math.pi * i / 8.0),
            )
            for i in range(8)
        ]
        ko_poly = ShapelyPolygon(oct_pts).intersection(board_clip)
        if ko_poly.is_empty or not hasattr(ko_poly, "exterior"):
            continue
        coords_mm = list(ko_poly.exterior.coords)
        if len(coords_mm) < 4:
            continue

        # Zero-false-positive DRC check: downgrade to CONSTRAINT hint if an existing component overlaps
        has_overlap = any(ko_poly.intersects(cb) for cb in comp_boxes_top)
        reg_type = "CONSTRAINT" if has_overlap else "PROHIBIT"
        prohibit = [] if has_overlap else ["COMPONENT"]
        reg_name = f"MechEDA_BossHint_{hole_id}" if has_overlap else f"MechEDA_BossKO_{hole_id}"
        boss_reg_id = f"MECHEDA_BOSS_KO_{hole_id}"

        ring_mil: list[Any] = [
            round((coords_mm[0][0] - ox) * MM_TO_MIL, 2),
            round((coords_mm[0][1] - oy) * MM_TO_MIL, 2),
            "L",
        ]
        for px_m, py_m in coords_mm[1:]:
            ring_mil.append(round((px_m - ox) * MM_TO_MIL, 2))
            ring_mil.append(round((py_m - oy) * MM_TO_MIL, 2))

        _add_record(
            {"type": "REGION", "id": boss_reg_id, "ticket": next_ticket},
            {
                "partitionId": "",
                "layerId": 1,
                "groupId": 0,
                "locked": False,
                "zIndex": -1,
                "width": 10,
                "regionType": reg_type,
                "name": reg_name,
                "prohibitType": prohibit,
                "path": [ring_mil],
            },
        )
        changed_objects.append(
            {
                "action": "upsert_boss_keepout_region",
                "type": "REGION",
                "id": boss_reg_id,
                "hole_id": hole_id,
                "region_type": reg_type,
                "radius_mm": round(r_ko, 3),
                "downgraded_due_to_existing_component": has_overlap,
                "ticket": next_ticket,
            }
        )
        next_ticket += 1

    # 1c. Level 1 Thermal pedestal local height-constrained regions (MECHEDA_PED_<designator> + RULE + RULE_SELECTOR)
    th_sol = shell_spec.get("thermal_solution") or {}
    board_t_mm = float(shell_spec["enclosure"]["board_thickness_mm"])
    for ped in th_sol.get("pedestals") or []:
        des = str(ped["designator"])
        px_mm = float(ped["center_cad_mm"][0]) - float(shift_x)
        py_mm = float(ped["center_cad_mm"][1]) - float(shift_y)
        hw = float(ped["width_mm"]) / 2.0
        hl = float(ped["length_mm"]) / 2.0
        ped_poly = shapely_box(px_mm - hw, py_mm - hl, px_mm + hw, py_mm + hl).intersection(board_clip)
        if ped_poly.is_empty or not hasattr(ped_poly, "exterior"):
            continue
        pcoords = list(ped_poly.exterior.coords)
        if len(pcoords) < 4:
            continue
        ped_ring: list[Any] = [
            round((pcoords[0][0] - ox) * MM_TO_MIL, 2),
            round((pcoords[0][1] - oy) * MM_TO_MIL, 2),
            "L",
        ]
        for px_m, py_m in pcoords[1:]:
            ped_ring.append(round((px_m - ox) * MM_TO_MIL, 2))
            ped_ring.append(round((py_m - oy) * MM_TO_MIL, 2))

        ped_max_h_mm = round(max(0.1, float(ped["bottom_z_mm"]) - board_t_mm), 3)
        ped_max_h_mil = round(ped_max_h_mm * MM_TO_MIL, 4)

        ped_reg_id = f"MECHEDA_PED_{des}"
        ped_rule_id = f'["RULE","HEIGHT","MECHEDA_PED_H_{des}"]'
        ped_sel_id = f"MECHEDA_PED_SEL_{des}"

        _add_record(
            {"type": "REGION", "id": ped_reg_id, "ticket": next_ticket},
            {
                "partitionId": "",
                "layerId": 1,
                "groupId": 0,
                "locked": False,
                "zIndex": -1,
                "width": 10,
                "regionType": "CONSTRAINT",
                "name": f"MechEDA_ThermalPad_{des}_MaxH_{ped_max_h_mm:.2f}mm",
                "prohibitType": [],
                "path": [ped_ring],
            },
        )
        changed_objects.append(
            {
                "action": "upsert_thermal_pedestal_region",
                "type": "REGION",
                "id": ped_reg_id,
                "designator": des,
                "max_height_mm": ped_max_h_mm,
                "ticket": next_ticket,
            }
        )
        next_ticket += 1

        _add_record(
            {"type": "RULE", "id": ped_rule_id, "ticket": next_ticket},
            {
                "ruleState": "CUSTOM",
                "ruleContext": {"unit": "mm", "maxHeight": ped_max_h_mil},
            },
        )
        changed_objects.append(
            {
                "action": "upsert_pedestal_height_rule",
                "type": "RULE",
                "id": ped_rule_id,
                "designator": des,
                "max_height_mm": ped_max_h_mm,
                "ticket": next_ticket,
            }
        )
        next_ticket += 1

        _add_record(
            {"type": "RULE_SELECTOR", "id": ped_sel_id, "ticket": next_ticket},
            {"ruleSelect": ["REGION", ped_reg_id], "ruleId": ped_rule_id},
        )
        changed_objects.append(
            {
                "action": "bind_pedestal_height_rule_selector",
                "type": "RULE_SELECTOR",
                "id": ped_sel_id,
                "designator": des,
                "ticket": next_ticket,
            }
        )
        next_ticket += 1

    # 2. Level 2 real component relocation + local fanout rip-up (when authorized)
    if level == 2 and component_moves:
        comp_by_des = {c["designator"]: c for c in features["components"]}
        for mv in component_moves:
            des = str(mv.get("designator", "")).strip()
            dx_mm = float(mv.get("dx_mm", 0.0))
            dy_mm = float(mv.get("dy_mm", 0.0))
            if des not in comp_by_des:
                raise MechEDAError(
                    ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
                    f"Level 2 move target component '{des}' not found in PCB.",
                )
            comp_info = comp_by_des[des]
            pid = comp_info["primitive_id"]
            orig_rec = pcb_records.get(("COMPONENT", pid))
            if not orig_rec:
                raise MechEDAError(
                    ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
                    f"COMPONENT record for '{des}' ({pid}) missing from .epcb2.",
                )

            # Rip up local copper tracks touching the component's old 2D bbox when routed + allow_ripup
            ripped_ids: list[str] = []
            if is_routed and allow_ripup:
                b2 = comp_info["bbox_2d_mm"]
                pad_margin = 1.0
                for (rt, tid), trec in pcb_records.items():
                    if rt not in {"LINE", "TRACK"}:
                        continue
                    if int(trec.get("layerId", 0)) not in ({1, 2} | set(range(15, 47))):
                        continue
                    sx = float(trec.get("startX", 0.0)) * MIL_TO_MM + ox
                    sy = float(trec.get("startY", 0.0)) * MIL_TO_MM + oy
                    ex = float(trec.get("endX", 0.0)) * MIL_TO_MM + ox
                    ey = float(trec.get("endY", 0.0)) * MIL_TO_MM + oy
                    in_start = (b2["xmin"] - pad_margin <= sx <= b2["xmax"] + pad_margin) and (
                        b2["ymin"] - pad_margin <= sy <= b2["ymax"] + pad_margin
                    )
                    in_end = (b2["xmin"] - pad_margin <= ex <= b2["xmax"] + pad_margin) and (
                        b2["ymin"] - pad_margin <= ey <= b2["ymax"] + pad_margin
                    )
                    if in_start or in_end:
                        _add_record({"type": rt, "id": tid, "ticket": next_ticket}, None)
                        ripped_ids.append(tid)
                        next_ticket += 1

            updated_comp = dict(orig_rec)
            updated_comp["x"] = round(float(orig_rec.get("x", 0.0)) + dx_mm * MM_TO_MIL, 2)
            updated_comp["y"] = round(float(orig_rec.get("y", 0.0)) + dy_mm * MM_TO_MIL, 2)
            _add_record({"type": "COMPONENT", "id": pid, "ticket": next_ticket}, updated_comp)
            changed_objects.append(
                {
                    "action": "relocate_component",
                    "type": "COMPONENT",
                    "id": pid,
                    "designator": des,
                    "dx_mm": dx_mm,
                    "dy_mm": dy_mm,
                    "ripped_track_count": len(ripped_ids),
                    "ticket": next_ticket,
                }
            )
            next_ticket += 1

    try:
        original_text = epcb2_path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
        stripped = original_text.rstrip("\n")
        if stripped.endswith("||") and not stripped.endswith("|||"):
            prefix = stripped + "|\n"
        elif stripped.endswith("|"):
            prefix = stripped + "\n"
        else:
            prefix = stripped + "|\n"

        body = "|\n".join(records_to_append)
        tmp_path = epcb2_path.with_suffix(".epcb2.tmp")
        with tmp_path.open("w", encoding="utf-8", newline="\n") as f:
            f.write(prefix + body)
        tmp_path.replace(epcb2_path)

        fmt_res: dict[str, Any] | None = None
        drc_after: dict[str, Any] | None = None
        if run_cli_verify:
            fmt_res = format_validate_file(epcb2_path, lenient=True)
            if not fmt_res["passed"]:
                raise MechEDAError(
                    ErrorCode.ERR_INVALID_OR_MISSING_OUTLINE,
                    f"Post-writeback format validate failed (errors={fmt_res['error_count']}).",
                    details={"format_validate": fmt_res},
                )
            drc_after = run_headless_drc(project_path)
            before_cnt = int(drc_before["violation_count"]) if drc_before else 0
            after_cnt = int(drc_after["violation_count"])
            if after_cnt - before_cnt > 0 or after_cnt > 0:
                raise MechEDAError(
                    ErrorCode.ERR_PROCESS_CONSTRAINT_BLOCKER,
                    f"Writeback DRC gate failed (drc_before={before_cnt}, drc_after={after_cnt}); rolled back.",
                    details={
                        "drc_before": before_cnt,
                        "drc_after": after_cnt,
                        "drc_after_groups": drc_after.get("groups"),
                    },
                )

        return {
            "status": "committed" if run_cli_verify else "committed_unverified",
            "level": level,
            "project_path": str(project_path),
            "epcb2_path": str(epcb2_path),
            "backup_files": [str(eprj3_bak), str(epcb2_bak)],
            "changed_objects": changed_objects,
            "format_validate": fmt_res,
            "drc_before": drc_before,
            "drc_after": drc_after,
            "rolled_back": False,
        }
    except Exception:
        shutil.copy2(eprj3_bak, project_path)
        shutil.copy2(epcb2_bak, epcb2_path)
        raise
