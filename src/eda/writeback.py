"""Transactional Level 1 / Level 2 safe writeback to .eprj3 / .epcb2.

Enforces docs/01_interfaces_and_rules.md Section 2 & SKILL.md Section 4.1:
- Always creates .eprj3.bak and .epcb2.bak before modifying disk files.
- Refuses Level 2 moves on routed boards unless --allow-ripup is explicitly passed.
- Runs `lceda-pro format validate --lenient` and DRC diffing when CLI is available;
  rolls back automatically on validation failure.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from mecheda.eda.epcb2_parser import extract_board_features, parse_epcb2_documents, resolve_epcb2_path
from mecheda.eda.lceda_cli import format_validate_file, run_headless_drc
from mecheda.errors import ErrorCode, MechEDAError

MM_TO_MIL = 1.0 / 0.0254


def writeback_project(
    project_path: Path,
    shell_spec: dict[str, Any],
    *,
    level: int = 1,
    allow_ripup: bool = False,
    run_cli_verify: bool = True,
) -> dict[str, Any]:
    """Safely write enclosure constraints back to .eprj3 with backup, validation, and rollback."""
    if level not in (1, 2):
        raise MechEDAError(
            ErrorCode.ERR_SCHEMA_VALIDATION_FAILED,
            f"Unsupported writeback level: {level} (expected 1 or 2).",
        )

    features = extract_board_features(project_path)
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

    _, epcb2_path = resolve_epcb2_path(project_path)
    parsed = parse_epcb2_documents(epcb2_path)
    next_ticket = int(parsed["max_ticket"]) + 1

    # Capture baseline DRC before writeback if CLI is available
    drc_before: dict[str, Any] | None = None
    if run_cli_verify:
        try:
            drc_before = run_headless_drc(project_path)
        except MechEDAError:
            drc_before = None

    # Create transactional backups
    eprj3_bak = project_path.with_suffix(project_path.suffix + ".bak")
    epcb2_bak = epcb2_path.with_suffix(epcb2_path.suffix + ".bak")
    shutil.copy2(project_path, eprj3_bak)
    shutil.copy2(epcb2_path, epcb2_bak)

    # Build Level 1 zero-DRC-risk REGION height-envelope keepout record around inner cavity perimeter
    ox, oy = features["coordinate_system"]["origin_offset_mm"]
    bw = float(features["board"]["bbox_2d_mm"]["xmax"])
    bh = float(features["board"]["bbox_2d_mm"]["ymax"])
    # Convert normalized perimeter back to PCB native mil coordinates
    x0_mil = round((0.0 - ox) * MM_TO_MIL, 2)
    y0_mil = round((0.0 - oy) * MM_TO_MIL, 2)
    x1_mil = round((bw - ox) * MM_TO_MIL, 2)
    y1_mil = round((bh - oy) * MM_TO_MIL, 2)

    region_id = "MECHEDA_L1_ENVELOPE"
    outer_meta = {
        "type": "REGION",
        "id": region_id,
        "ticket": next_ticket,
    }
    inner_body = {
        "layerId": 1,
        "groupId": 0,
        "locked": False,
        "width": 10,
        "regionType": "NORMAL",
        "name": f"MechEDA_MaxZ_{shell_spec['enclosure']['inner_z_max_mm']:.2f}mm",
        "prohibitType": [9],  # FOLLOW_REGION_RULE
        "path": [x0_mil, y0_mil, "L", x1_mil, y0_mil, x1_mil, y1_mil, x0_mil, y1_mil, x0_mil, y0_mil],
    }
    new_record = (
        f"{json.dumps(outer_meta, separators=(',', ':'))}"
        f"||{json.dumps(inner_body, separators=(',', ':'))}"
    )

    changed_objects = [
        {
            "action": "upsert_level1_region",
            "type": "REGION",
            "id": region_id,
            "ticket": next_ticket,
            "max_inner_z_mm": shell_spec["enclosure"]["inner_z_max_mm"],
        }
    ]

    try:
        original_text = epcb2_path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
        stripped = original_text.rstrip("\n")
        if stripped.endswith("||") and not stripped.endswith("|||"):
            prefix = stripped + "|\n"
        elif stripped.endswith("|"):
            prefix = stripped + "\n"
        else:
            prefix = stripped + "|\n"
        tmp_path = epcb2_path.with_suffix(".epcb2.tmp")
        with tmp_path.open("w", encoding="utf-8", newline="\n") as f:
            f.write(prefix + new_record)
        tmp_path.replace(epcb2_path)

        fmt_res: dict[str, Any] | None = None
        drc_after: dict[str, Any] | None = None
        if run_cli_verify:
            try:
                fmt_res = format_validate_file(epcb2_path, lenient=True)
                if not fmt_res["passed"]:
                    raise MechEDAError(
                        ErrorCode.ERR_INVALID_OR_MISSING_OUTLINE,
                        f"Post-writeback format validate failed: {fmt_res['raw_output'][:200]}",
                    )
            except MechEDAError as exc:
                if exc.code != ErrorCode.ERR_LCEDA_CLI_UNAVAILABLE:
                    raise
            try:
                drc_after = run_headless_drc(project_path)
            except MechEDAError:
                drc_after = None

        if drc_before is not None and drc_after is not None:
            before_cnt = int(drc_before.get("violation_count", 0))
            after_cnt = int(drc_after.get("violation_count", 0))
            if after_cnt > before_cnt:
                raise MechEDAError(
                    ErrorCode.ERR_PROCESS_CONSTRAINT_BLOCKER,
                    f"Writeback increased DRC violations ({before_cnt} -> {after_cnt}); rolled back.",
                    details={"drc_before": before_cnt, "drc_after": after_cnt},
                )

        return {
            "status": "committed",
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
        # Roll back atomically from backups
        shutil.copy2(eprj3_bak, project_path)
        shutil.copy2(epcb2_bak, epcb2_path)
        raise
