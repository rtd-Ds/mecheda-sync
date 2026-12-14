"""Deterministic .eprj3 / .epcb2 disk feature extractor.

Implements P1 probe findings (docs/03_eprj3_probe_notes.md) and v1.3 geometry/connector
boundary contracts (docs/01_interfaces_and_rules.md Section 5 & SKILL.md Section 0-1).
"""

from __future__ import annotations

import json
import math
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from shapely.geometry import Polygon

from mecheda import __version__
from mecheda.eda.lceda_cli import export_live_pcba_data
from mecheda.errors import ErrorCode, MechEDAError, WarningCode
from mecheda.solver.rules import sha256_file, validate_against_schema, validate_case_override_dict

MIL_TO_MM = 0.0254

# Word-boundary-safe external connector keywords (excludes diode SMA packages via designator filter)
CONNECTOR_NAME_RE = re.compile(
    r"(?:^|[^A-Z0-9])(USB|TYPE[-_]?C|RJ45|CAN|DB9|XT30|XT60|DC[-_]?JACK|BARREL|"
    r"TERM|TERMINAL|SD[-_]?CARD|TF[-_]?CARD|CONN|HDR|HEADER|XH|GH|VH|JST|KF|MOLEX|PH2\.0|PINHEADER)(?:[^A-Z0-9]|$)",
    re.IGNORECASE,
)
CONNECTOR_DES_RE = re.compile(r"^(J|JP|CN|P|USB|CON|XT|CAN)\d+$", re.IGNORECASE)
UI_DES_RE = re.compile(r"^(SW|KEY|BTN|LED)\d+$", re.IGNORECASE)
NON_CONNECTOR_DES_RE = re.compile(r"^(R|C|L|D|ZD|TVS|Q|U|IC|FB|F|TP|Y|X|BZ|M|H|FID)\d+$", re.IGNORECASE)

TITLE_HEIGHT_RE = re.compile(r"[-_]H(\d+(?:\.\d+)?)", re.IGNORECASE)
PROP_MM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(mm)?", re.IGNORECASE)

EDGE_PROXIMITY_MM = 3.0
AMBIGUITY_TIE_MM = 0.5


def _unpack_json_ref(val: Any) -> tuple[str | None, str | None]:
    """Unpack EasyEDA Pro stringified JSON reference `'{"name":"...","uuid":"..."}'` or plain string."""
    if val is None:
        return None, None
    s = str(val).strip()
    if not s:
        return None, None
    if s.startswith("{") and s.endswith("}"):
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                name = str(obj.get("name") or "").strip() or None
                uuid = str(obj.get("uuid") or "").strip() or None
                return name, uuid
        except json.JSONDecodeError:
            pass
    return s, s


def resolve_epcb2_path(project_path: Path) -> tuple[dict[str, Any], Path]:
    """Locate the primary .epcb2 file from an .eprj3 index file."""
    if not project_path.exists():
        raise MechEDAError(
            ErrorCode.ERR_INVALID_OR_MISSING_OUTLINE,
            f"Project file does not exist: {project_path}",
            details={"project_path": str(project_path)},
        )
    try:
        proj_meta = json.loads(project_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise MechEDAError(
            ErrorCode.ERR_INVALID_OR_MISSING_OUTLINE,
            f"Failed to parse .eprj3 JSON index: {exc}",
            details={"project_path": str(project_path)},
        ) from exc

    proj_dir = project_path.parent
    pcb_dir = proj_dir / "pcb"
    candidates = sorted(pcb_dir.glob("*.epcb2")) if pcb_dir.exists() else []
    if not candidates:
        candidates = sorted(proj_dir.rglob("*.epcb2"))
    if not candidates:
        raise MechEDAError(
            ErrorCode.ERR_INVALID_OR_MISSING_OUTLINE,
            f"No .epcb2 file found under {proj_dir}",
            details={"project_dir": str(proj_dir)},
        )

    profile = proj_meta.get("profile") if isinstance(proj_meta.get("profile"), dict) else {}
    pcbs_meta = profile.get("pcbs")
    boards_meta = profile.get("boards")
    pcb_count = max(
        len(candidates),
        len(pcbs_meta) if isinstance(pcbs_meta, (dict, list)) else 0,
        len(boards_meta) if isinstance(boards_meta, (dict, list)) else 0,
    )
    if pcb_count > 1:
        raise MechEDAError(
            ErrorCode.ERR_UNSUPPORTED_BOARD_GEOMETRY,
            f"Multi-board project detected (board_count={pcb_count} > 1); v1.0 supports single rigid board only.",
            details={"board_count": pcb_count, "epcb2_files": [str(c) for c in candidates]},
        )
    return proj_meta, candidates[0]


def parse_epcb2_documents(epcb2_path: Path) -> dict[str, Any]:
    """Parse multi-document .epcb2 stream with ticket-based latest-wins merging."""
    pcb_records: dict[tuple[str, str], tuple[int, dict[str, Any]]] = {}
    footprints: dict[str, dict[tuple[str, str], tuple[int, dict[str, Any]]]] = {}
    devices: dict[str, dict[str, Any]] = {}

    cur_doc_type: str | None = None
    cur_doc_uuid: str | None = None
    max_ticket = 0

    for line_no, raw_line in enumerate(epcb2_path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        if "||" not in line:
            raise MechEDAError(
                ErrorCode.ERR_INVALID_OR_MISSING_OUTLINE,
                f"Corrupted .epcb2 record at line {line_no}: missing '||' delimiter.",
                details={"epcb2_path": str(epcb2_path), "line_no": line_no},
            )
        outer_str, rest = line.split("||", 1)
        inner_str = rest[:-1] if rest.endswith("|") else rest
        try:
            outer = json.loads(outer_str)
        except json.JSONDecodeError as exc:
            raise MechEDAError(
                ErrorCode.ERR_INVALID_OR_MISSING_OUTLINE,
                f"Corrupted .epcb2 outer JSON at line {line_no}: {exc}",
                details={"epcb2_path": str(epcb2_path), "line_no": line_no},
            ) from exc

        if not isinstance(outer, dict):
            raise MechEDAError(
                ErrorCode.ERR_INVALID_OR_MISSING_OUTLINE,
                f"Corrupted .epcb2 outer header at line {line_no}: expected JSON object.",
                details={"epcb2_path": str(epcb2_path), "line_no": line_no},
            )

        rec_type = str(outer.get("type", ""))
        rec_id = str(outer.get("id", ""))
        ticket = int(outer.get("ticket", 0) or 0)
        if ticket > max_ticket:
            max_ticket = ticket

        if inner_str in ('""', ""):
            inner = None
        else:
            try:
                inner = json.loads(inner_str)
            except json.JSONDecodeError as exc:
                raise MechEDAError(
                    ErrorCode.ERR_INVALID_OR_MISSING_OUTLINE,
                    f"Corrupted .epcb2 inner JSON at line {line_no} (type={rec_type}, id={rec_id}): {exc}",
                    details={"epcb2_path": str(epcb2_path), "line_no": line_no, "type": rec_type, "id": rec_id},
                ) from exc

        if rec_type == "DOCHEAD" and isinstance(inner, dict):
            cur_doc_type = str(inner.get("docType") or inner.get("type") or "").upper()
            cur_doc_uuid = str(inner.get("uuid") or inner.get("id") or rec_id)
            if cur_doc_type == "FOOTPRINT":
                footprints.setdefault(cur_doc_uuid, {})
            continue

        key = (rec_type, rec_id)
        if cur_doc_type == "PCB":
            prev = pcb_records.get(key)
            if prev is None or ticket >= prev[0]:
                if inner is None:
                    pcb_records.pop(key, None)
                else:
                    pcb_records[key] = (ticket, inner)
        elif cur_doc_type == "FOOTPRINT" and cur_doc_uuid is not None:
            bucket = footprints.setdefault(cur_doc_uuid, {})
            prev = bucket.get(key)
            if prev is None or ticket >= prev[0]:
                if inner is None:
                    bucket.pop(key, None)
                else:
                    bucket[key] = (ticket, inner)
        elif cur_doc_type == "DEVICE" and cur_doc_uuid is not None and rec_type == "META" and isinstance(inner, dict):
            devices[cur_doc_uuid] = inner

    return {
        "pcb": {k: v[1] for k, v in pcb_records.items()},
        "footprints": {
            fp_id: {k: v[1] for k, v in recs.items()}
            for fp_id, recs in footprints.items()
        },
        "devices": devices,
        "max_ticket": max_ticket,
    }


def _extract_points_from_path(path: Any) -> list[list[float]]:
    """Extract [x_mm, y_mm] vertices from EasyEDA Pro POLY/FILL/REGION path array (in mil)."""
    if not isinstance(path, list) or not path:
        return []
    tokens = path[0] if isinstance(path[0], list) else path
    if not tokens:
        return []

    # Handle ['R', x_mil, y_max_mil, w_mil, h_mil, ...] (anchor = min-x / max-y corner, h extends toward -y)
    if isinstance(tokens[0], str) and tokens[0].upper() == "R" and len(tokens) >= 5:
        try:
            rx = float(tokens[1]) * MIL_TO_MM
            ry_top = float(tokens[2]) * MIL_TO_MM
            rw = float(tokens[3]) * MIL_TO_MM
            rh = float(tokens[4]) * MIL_TO_MM
            ry_bot = ry_top - rh
            return [
                [rx, ry_bot],
                [rx + rw, ry_bot],
                [rx + rw, ry_top],
                [rx, ry_top],
            ]
        except (ValueError, TypeError):
            return []

    # Handle ['CIRCLE', cx_mil, cy_mil, r_mil]
    if isinstance(tokens[0], str) and tokens[0].upper() == "CIRCLE" and len(tokens) >= 4:
        try:
            cx = float(tokens[1]) * MIL_TO_MM
            cy = float(tokens[2]) * MIL_TO_MM
            r = abs(float(tokens[3])) * MIL_TO_MM
            return [
                [cx + r * math.cos(2.0 * math.pi * k / 16), cy + r * math.sin(2.0 * math.pi * k / 16)]
                for k in range(16)
            ]
        except (ValueError, TypeError):
            return []

    pts: list[list[float]] = []
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if isinstance(tok, str):
            cmd = tok.upper()
            i += 1
            if cmd in {"ARC", "CARC"} and i + 2 < n:
                if isinstance(tokens[i + 1], (int, float)) and isinstance(tokens[i + 2], (int, float)):
                    pts.append([float(tokens[i + 1]) * MIL_TO_MM, float(tokens[i + 2]) * MIL_TO_MM])
                i += 3
            continue
        if isinstance(tok, (int, float)) and i + 1 < n and isinstance(tokens[i + 1], (int, float)):
            pts.append([float(tok) * MIL_TO_MM, float(tokens[i + 1]) * MIL_TO_MM])
            i += 2
        else:
            i += 1

    dedup: list[list[float]] = []
    for p in pts:
        if not dedup or (abs(p[0] - dedup[-1][0]) > 1e-6 or abs(p[1] - dedup[-1][1]) > 1e-6):
            dedup.append(p)
    if len(dedup) >= 2 and abs(dedup[0][0] - dedup[-1][0]) < 1e-6 and abs(dedup[0][1] - dedup[-1][1]) < 1e-6:
        dedup.pop()
    return dedup


def _check_outline_geometry(
    outline_pts: list[list[float]],
    *,
    envelope_box: bool,
) -> tuple[list[list[float]], str, list[dict[str, Any]]]:
    """Validate orthogonality and concavity per SKILL.md Section 0."""
    if len(outline_pts) < 3:
        raise MechEDAError(
            ErrorCode.ERR_INVALID_OR_MISSING_OUTLINE,
            "Board outline has fewer than 3 valid vertices.",
        )

    poly = Polygon(outline_pts)
    if not poly.is_valid or poly.area <= 1e-3:
        raise MechEDAError(
            ErrorCode.ERR_INVALID_OR_MISSING_OUTLINE,
            f"Board outline polygon is invalid or degenerate (area={poly.area:.4f} mm^2).",
        )

    minx, miny, maxx, maxy = poly.bounds
    bbox_area = (maxx - minx) * (maxy - miny)
    concave_ratio = max(0.0, (bbox_area - poly.area) / bbox_area) if bbox_area > 0 else 1.0

    non_ortho_edges = 0
    coords = list(outline_pts) + [outline_pts[0]]
    for a, b in zip(coords, coords[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        seg_len = math.hypot(dx, dy)
        if seg_len < 1.0:
            continue
        ang = abs(math.degrees(math.atan2(dy, dx))) % 90.0
        dev = min(ang, 90.0 - ang)
        if dev > 1.0:
            non_ortho_edges += 1

    is_exact_ortho = (non_ortho_edges == 0) and (concave_ratio <= 0.02)
    warnings: list[dict[str, Any]] = []

    if is_exact_ortho:
        return outline_pts, "exact", warnings

    if not envelope_box:
        raise MechEDAError(
            ErrorCode.ERR_UNSUPPORTED_BOARD_GEOMETRY,
            (
                f"Non-orthogonal or concave board outline detected "
                f"(non_ortho_edges={non_ortho_edges}, concave_area_pct={concave_ratio*100:.1f}%)."
            ),
            details={
                "non_ortho_edges": non_ortho_edges,
                "concave_area_pct": round(concave_ratio * 100.0, 2),
            },
        )

    if concave_ratio > 0.15:
        raise MechEDAError(
            ErrorCode.ERR_UNSUPPORTED_BOARD_GEOMETRY,
            f"Concave area {concave_ratio*100:.1f}% exceeds 15% --envelope-box limit.",
            details={"concave_area_pct": round(concave_ratio * 100.0, 2)},
        )

    env_pts = [[minx, miny], [maxx, miny], [maxx, maxy], [minx, maxy]]
    warnings.append(
        {
            "code": "WARN_ENVELOPE_BOX_DEGRADED",
            "severity": "warning",
            "entity_id": "BOARD",
            "message": (
                f"Degraded non-orthogonal outline (concave {concave_ratio*100:.1f}%) "
                "to orthogonal envelope box via --envelope-box."
            ),
        }
    )
    return env_pts, "envelope_box", warnings


def _infer_connector_type(text: str) -> str:
    t = text.upper()
    if "TYPE-C" in t or "TYPEC" in t or "USB-C" in t or "USBC" in t:
        return "usb_c"
    if "MICRO" in t and "USB" in t:
        return "usb_micro"
    if "USB" in t:
        return "usb_a"
    if "RJ45" in t:
        return "rj45"
    if "XT30" in t or "XT60" in t:
        return "xt30_xt60"
    if "DB9" in t:
        return "can_db9"
    if "CAN" in t or "GH" in t or "XH" in t:
        return "can_xh_gh"
    if "SMA" in t and "RF" in t:
        return "sma_rf"
    if "SD" in t or "TF" in t:
        return "sd_slot"
    if "DC" in t or "BARREL" in t:
        return "dc_barrel"
    if "TERM" in t or "KF" in t or "VH" in t or "5.08" in t or "3.81" in t:
        return "terminal_block"
    if "HDR" in t or "HEADER" in t or "PIN" in t or "2.54" in t:
        return "pin_header"
    return "other"


def _resolve_height_mm(attrs: dict[str, Any], name: str, footprint: str) -> tuple[float, str]:
    """Resolve component height strictly following SKILL.md Section 1.2 priority."""
    for key in ("Height - Seated (Max)", "Height", "height_mm", "Height(mm)"):
        val = attrs.get(key)
        if val is not None and str(val).strip():
            m = PROP_MM_RE.search(str(val))
            if m:
                h = float(m.group(1))
                if 0.0 < h <= 100.0:
                    return h, "property"

    transform = attrs.get("3D Model Transform")
    if isinstance(transform, str):
        parts = [p.strip() for p in transform.split(",")]
        if len(parts) >= 3:
            try:
                sz = float(parts[2])
                if sz > 0.0:
                    h = sz * MIL_TO_MM if sz > 50.0 else sz
                    if 0.0 < h <= 100.0:
                        return h, "transform_size_z"
            except ValueError:
                pass

    for candidate in (attrs.get("3D Model Title"), footprint, name):
        if candidate:
            m = TITLE_HEIGHT_RE.search(str(candidate))
            if m:
                h = float(m.group(1))
                if 0.0 < h <= 100.0:
                    return h, "title_regex"

    upper = f"{name} {footprint}".upper()
    if any(k in upper for k in ("0402", "0603", "0805", "1206")):
        return 1.2, "estimated"
    if any(k in upper for k in ("LQFP", "QFN", "SOIC", "SOT", "TSSOP", "PDFN")):
        return 2.0, "estimated"
    if any(k in upper for k in ("CAP-TH", "ELEC", "IND", "COIL", "5.08")):
        return 10.0, "estimated"
    if any(k in upper for k in ("USB", "TYPE-C", "RJ45", "XH", "HDR", "HEADER", "TERM", "XT")):
        return 6.0, "estimated"
    return 3.0, "estimated"


def _footprint_local_bbox_mm(fp_recs: dict[tuple[str, str], dict[str, Any]] | None) -> tuple[float, float, float, float]:
    """Compute exact 2D local bbox (xmin, ymin, xmax, ymax) in mm from EasyEDA Pro FOOTPRINT primitives."""
    if not fp_recs:
        return (-1.0, -1.0, 1.0, 1.0)

    xs: list[float] = []
    ys: list[float] = []

    for (rtype, _), rec in fp_recs.items():
        if rtype == "PAD":
            # Support both real .epcb2 centerX/centerY/defaultPad and synthetic x/y/pad
            cx = float(rec.get("centerX", rec.get("x", 0.0))) * MIL_TO_MM
            cy = float(rec.get("centerY", rec.get("y", 0.0))) * MIL_TO_MM
            w_mm, h_mm = 1.0, 1.0
            def_pad = rec.get("defaultPad")
            if isinstance(def_pad, dict):
                w_mm = max(0.2, float(def_pad.get("width", 40.0)) * MIL_TO_MM)
                h_mm = max(0.2, float(def_pad.get("height", 40.0)) * MIL_TO_MM)
            elif isinstance(rec.get("pad"), list) and len(rec["pad"]) >= 3:
                try:
                    w_mm = float(rec["pad"][1]) * MIL_TO_MM
                    h_mm = float(rec["pad"][2]) * MIL_TO_MM
                except (ValueError, TypeError):
                    pass
            ang = math.radians(float(rec.get("padAngle", 0.0)) + float(rec.get("relativeAngle", 0.0)))
            hw, hh = w_mm / 2.0, h_mm / 2.0
            dx = abs(hw * math.cos(ang)) + abs(hh * math.sin(ang))
            dy = abs(hw * math.sin(ang)) + abs(hh * math.cos(ang))
            xs.extend([cx - dx, cx + dx])
            ys.extend([cy - dy, cy + dy])
        elif rtype == "POLY" and int(rec.get("layerId", 0)) in {3, 4, 13, 14, 48, 49, 50}:
            # Silkscreen / courtyard / component body outline layers
            pts = _extract_points_from_path(rec.get("path"))
            for px, py in pts:
                xs.append(px)
                ys.append(py)
        elif rtype == "LINE":
            for kx, ky in (("startX", "startY"), ("endX", "endY")):
                if kx in rec and ky in rec:
                    xs.append(float(rec[kx]) * MIL_TO_MM)
                    ys.append(float(rec[ky]) * MIL_TO_MM)

    if not xs or not ys:
        return (-1.0, -1.0, 1.0, 1.0)
    return (min(xs), min(ys), max(xs), max(ys))


def _extract_stackup(pcb: dict[tuple[str, str], dict[str, Any]]) -> tuple[float, str, int, dict[str, float] | None]:
    """Extract physical board thickness, layer count, and copper oz from LAYER_PHYS or D3_ATTRIBUTE."""
    layer_phys = [(rid, rec) for (rt, rid), rec in pcb.items() if rt == "LAYER_PHYS"]
    if layer_phys:
        total_mil = 0.0
        copper_layers: dict[int, float] = {}
        for rid, rec in layer_phys:
            t = float(rec.get("thickness") or 0.0)
            total_mil += max(0.0, t)
            try:
                parsed_id = json.loads(rid)
                if isinstance(parsed_id, list) and len(parsed_id) >= 2:
                    lid = int(parsed_id[1])
                    # Copper layers in EasyEDA Pro: 1=Top, 2=Bottom, 15..46=Inner
                    if lid in {1, 2} or (15 <= lid <= 46):
                        copper_layers[lid] = t
            except (json.JSONDecodeError, ValueError, TypeError):
                pass
        total_mm = total_mil * MIL_TO_MM
        if 0.2 <= total_mm <= 10.0:
            layer_cnt = max(1, len(copper_layers)) if copper_layers else 2
            outer_mil = max(copper_layers.get(1, 1.378), copper_layers.get(2, 1.378))
            inner_vals = [v for k, v in copper_layers.items() if k not in {1, 2}]
            inner_mil = max(inner_vals) if inner_vals else 0.0
            # 1 oz copper ~= 1.378 mil (35 um)
            copper_oz = {
                "outer": round(max(0.5, outer_mil / 1.378), 2),
                "inner": round(inner_mil / 1.378, 2),
            }
            return round(total_mm, 4), "pcb_stackup_api", layer_cnt, copper_oz

    for (rtype, _), rec in pcb.items():
        if rtype == "D3_ATTRIBUTE" and rec.get("substrateHeight"):
            try:
                val = float(rec["substrateHeight"])
                if 0.2 <= val <= 10.0:
                    return round(val, 4), "d3_substrate_height", 2, None
            except (ValueError, TypeError):
                pass

    return 1.6, "default_1_6mm", 2, None


def _extract_step_solid_heights(
    step_path: Path,
    board_w: float,
    board_h: float,
    board_t: float,
) -> list[tuple[float, float, float, float, float, float]]:
    """Parse exported PCBA STEP solids and return [(xmin, ymin, xmax, ymax, zmin, zmax)] normalized to board frame.

    Normalizes STEP coordinates so the substrate plate's min-corner is at (0, 0) and bottom face is Z=0.
    """
    from build123d import import_step

    staging = Path(tempfile.mkdtemp(prefix="mecheda_step_in_"))
    try:
        safe_copy = staging / "pcba.step"
        shutil.copy2(step_path, safe_copy)
        shape = import_step(str(safe_copy))
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    solids = list(shape.solids())
    if not solids:
        return []

    # Identify PCB substrate plate: largest XY footprint among solids matching board_t thickness
    thick_candidates = [
        s for s in solids
        if abs((float(s.bounding_box().max.Z) - float(s.bounding_box().min.Z)) - board_t)
        <= max(0.5, board_t * 0.4)
    ]
    pool = thick_candidates or solids
    plate = max(
        pool,
        key=lambda s: (s.bounding_box().max.X - s.bounding_box().min.X)
        * (s.bounding_box().max.Y - s.bounding_box().min.Y),
    )
    pbb = plate.bounding_box()
    dx = -float(pbb.min.X)
    dy = -float(pbb.min.Y)
    dz = -float(pbb.min.Z)

    boxes: list[tuple[float, float, float, float, float, float]] = []
    for s in solids:
        if s is plate:
            continue
        bb = s.bounding_box()
        x0 = float(bb.min.X) + dx
        y0 = float(bb.min.Y) + dy
        x1 = float(bb.max.X) + dx
        y1 = float(bb.max.Y) + dy
        z0 = float(bb.min.Z) + dz
        z1 = float(bb.max.Z) + dz
        if (x1 - x0) >= board_w * 0.90 and (y1 - y0) >= board_h * 0.90 and (z1 - z0) <= board_t * 1.3:
            continue
        boxes.append((x0, y0, x1, y1, z0, z1))
    return boxes


def extract_board_features(
    project_path: Path,
    *,
    envelope_box: bool = False,
    override: dict[str, Any] | None = None,
    lceda_cli_version: str = "epcb2_disk_offline",
    live_cli: bool = False,
    export_step_path: Path | None = None,
) -> dict[str, Any]:
    """Extract normalized board_features.json from a real .eprj3 project."""
    proj_meta, epcb2_path = resolve_epcb2_path(project_path)
    parsed = parse_epcb2_documents(epcb2_path)
    pcb = parsed["pcb"]
    footprints = parsed["footprints"]
    devices = parsed["devices"]

    live_data: dict[str, Any] | None = None
    live_comp_by_des: dict[str, dict[str, Any]] = {}
    extraction_modes: list[str] = ["epcb2_disk"]
    resolved_step_path: str | None = None
    initial_drc_cnt: int | None = None

    if live_cli:
        live_data = export_live_pcba_data(project_path, export_step_path=export_step_path)
        lceda_cli_version = str(live_data.get("lceda_cli_version") or lceda_cli_version)
        extraction_modes.append("cli_api")
        if live_data.get("initial_drc_error_count") is not None:
            initial_drc_cnt = int(live_data["initial_drc_error_count"])
        if live_data.get("step_export_path"):
            resolved_step_path = str(live_data["step_export_path"])
        for lc in live_data.get("components") or []:
            des = str(lc.get("designator") or "").strip()
            if des:
                live_comp_by_des[des] = lc

    applied_ov = validate_case_override_dict(override) if override else {}
    conn_ov_map = {c["designator"]: c for c in applied_ov.get("connectors", [])}

    # 0. Reject FPC / rigid-flex substrates (SKILL.md Section 0)
    fpc_tokens = ("FPC", "POLYIMIDE", "FLEX", "RIGID_FLEX", "KAPTON")
    for (rtype, _), rec in pcb.items():
        if rtype in {"LAYER_PHYS", "D3_ATTRIBUTE", "META"} and isinstance(rec, dict):
            mat_text = " ".join(str(rec.get(k, "")) for k in ("material", "materials", "boardType", "substrate")).upper()
            if any(tok in mat_text for tok in fpc_tokens) or mat_text.strip() == "PI":
                raise MechEDAError(
                    ErrorCode.ERR_UNSUPPORTED_BOARD_GEOMETRY,
                    f"Flexible / rigid-flex PCB material detected ({mat_text.strip()}); v1.0 supports rigid boards only.",
                    details={"record_type": rtype, "material": mat_text.strip()},
                )

    # 1. Board outline (BOARD singleton or POLY on layer 11) + internal cutouts
    outline_candidates: list[tuple[float, str, list[list[float]]]] = []
    for (rtype, rid), rec in pcb.items():
        if (rtype == "BOARD" or (rtype == "POLY" and rec.get("layerId") == 11)) and "path" in rec:
            pts = _extract_points_from_path(rec["path"])
            if len(pts) >= 3:
                poly_c = Polygon(pts)
                if poly_c.is_valid and poly_c.area > 1e-3:
                    outline_candidates.append((poly_c.area, rid, pts))

    if not outline_candidates:
        raise MechEDAError(
            ErrorCode.ERR_INVALID_OR_MISSING_OUTLINE,
            f"No closed board outline (BOARD or POLY layerId=11) found in {epcb2_path.name}.",
            details={"epcb2_path": str(epcb2_path)},
        )

    outline_candidates.sort(key=lambda item: item[0], reverse=True)
    _, main_outline_id, outline_pts_raw = outline_candidates[0]
    outline_checked, geometry_mode, warnings = _check_outline_geometry(
        outline_pts_raw, envelope_box=envelope_box
    )
    minx_raw = min(p[0] for p in outline_checked)
    miny_raw = min(p[1] for p in outline_checked)
    maxx_raw = max(p[0] for p in outline_checked)
    maxy_raw = max(p[1] for p in outline_checked)

    ox, oy = -minx_raw, -miny_raw
    outline_norm = [[round(p[0] + ox, 4), round(p[1] + oy, 4)] for p in outline_checked]
    board_w = round(maxx_raw - minx_raw, 4)
    board_h = round(maxy_raw - miny_raw, 4)

    cutouts_mm: list[dict[str, Any]] = []
    for _, cid, cpts in outline_candidates[1:]:
        cutouts_mm.append(
            {
                "id": cid,
                "polygon_mm": [[round(p[0] + ox, 4), round(p[1] + oy, 4)] for p in cpts],
                "source_primitive": "epcb2_poly_outline",
            }
        )

    # 2. Board physical stackup & thickness
    thickness_mm, thickness_source, layer_count, copper_oz = _extract_stackup(pcb)

    # 3. Mounting holes (layer 12 FILL circles or standalone large PADs)
    mounting_holes: list[dict[str, Any]] = []
    hole_idx = 1
    for (rtype, _), rec in pcb.items():
        if rtype == "FILL" and rec.get("layerId") == 12 and "path" in rec:
            pts = _extract_points_from_path(rec["path"])
            if len(pts) >= 3:
                p_minx = min(p[0] for p in pts)
                p_maxx = max(p[0] for p in pts)
                p_miny = min(p[1] for p in pts)
                p_maxy = max(p[1] for p in pts)
                w, h = p_maxx - p_minx, p_maxy - p_miny
                dia = (w + h) / 2.0
                if 1.5 <= dia <= 8.0 and abs(w - h) <= 0.5:
                    cx = (p_minx + p_maxx) / 2.0 + ox
                    cy = (p_miny + p_maxy) / 2.0 + oy
                    mounting_holes.append(
                        {
                            "id": f"MH{hole_idx}",
                            "designator": None,
                            "center_mm": [round(cx, 4), round(cy, 4)],
                            "diameter_mm": round(dia, 4),
                            "pad_outer_diameter_mm": None,
                            "slot_length_mm": None,
                            "slot_angle_deg": None,
                            "plated": False,
                            "source_primitive": "epcb2_fill_multi",
                            "role": "screw_mounting",
                            "screw_spec": None,
                            "head_keepout_diameter_mm": round(dia + 3.0, 4),
                        }
                    )
                    hole_idx += 1
        elif rtype == "PAD" and not rec.get("parentId"):
            hole = rec.get("hole")
            dia = 0.0
            if isinstance(hole, dict):
                dia = float(hole.get("width") or hole.get("diameter") or 0.0) * MIL_TO_MM
            elif isinstance(hole, list) and len(hole) >= 2:
                try:
                    dia = float(hole[1]) * MIL_TO_MM
                except (ValueError, TypeError):
                    dia = 0.0
            if 1.8 <= dia <= 8.0:
                cx = float(rec.get("centerX", rec.get("x", 0.0))) * MIL_TO_MM + ox
                cy = float(rec.get("centerY", rec.get("y", 0.0))) * MIL_TO_MM + oy
                mounting_holes.append(
                    {
                        "id": f"MH{hole_idx}",
                        "designator": None,
                        "center_mm": [round(cx, 4), round(cy, 4)],
                        "diameter_mm": round(dia, 4),
                        "pad_outer_diameter_mm": None,
                        "slot_length_mm": None,
                        "slot_angle_deg": None,
                        "plated": bool(rec.get("plated", 0)),
                        "source_primitive": "epcb2_pad",
                        "role": "screw_mounting",
                        "screw_spec": None,
                        "head_keepout_diameter_mm": round(dia + 3.0, 4),
                    }
                )
                hole_idx += 1

    # 4. Collect component ATTRs by parentId
    attrs_by_parent: dict[str, dict[str, Any]] = {}
    for (rtype, _), rec in pcb.items():
        if rtype == "ATTR" and rec.get("parentId"):
            pid = str(rec["parentId"])
            key = str(rec.get("key") or rec.get("name") or "")
            if key:
                attrs_by_parent.setdefault(pid, {})[key] = rec.get("value")

    # 5. Components & connector inference
    step_solid_boxes: list[tuple[float, float, float, float, float, float]] = []
    if resolved_step_path and Path(resolved_step_path).exists():
        try:
            step_solid_boxes = _extract_step_solid_heights(
                Path(resolved_step_path), board_w, board_h, thickness_mm
            )
            if "step_ocp" not in extraction_modes:
                extraction_modes.append("step_ocp")
        except Exception:
            step_solid_boxes = []

    components: list[dict[str, Any]] = []
    connectors: list[dict[str, Any]] = []
    estimated_count = 0

    for (rtype, rid), rec in pcb.items():
        if rtype != "COMPONENT":
            continue
        attrs = dict(rec.get("attrs") or {})
        attrs.update(attrs_by_parent.get(rid, {}))

        designator = str(attrs.get("Designator") or rec.get("designator") or rid).strip()

        live_comp = live_comp_by_des.get(designator)
        if live_comp and isinstance(live_comp.get("other_props"), dict):
            for lk, lv in live_comp["other_props"].items():
                if lv is not None and str(lv).strip():
                    attrs[lk] = lv

        _, fp_uuid_attr = _unpack_json_ref(attrs.get("Footprint") or rec.get("footprintId"))
        dev_name_attr, dev_uuid_attr = _unpack_json_ref(attrs.get("Device") or attrs.get("DeviceName"))

        dev_meta = devices.get(dev_uuid_attr or "", {})
        dev_attrs = dev_meta.get("attributes") if isinstance(dev_meta, dict) else {}
        if isinstance(dev_attrs, dict):
            for k, v in dev_attrs.items():
                attrs.setdefault(k, v)

        fp_name_clean, fp_uuid_from_name = _unpack_json_ref(attrs.get("FootprintName") or attrs.get("Package"))
        fp_uuid = fp_uuid_attr or fp_uuid_from_name or ""
        fp_name = fp_name_clean or fp_uuid or None

        raw_name = str(attrs.get("Name") or "").strip()
        if not raw_name or raw_name.startswith("={"):
            raw_name = str(
                attrs.get("Manufacturer Part")
                or attrs.get("LCSC Part Name")
                or (dev_meta.get("title") if isinstance(dev_meta, dict) else "")
                or dev_name_attr
                or ""
            ).strip()
        name = raw_name or None

        lcsc_raw = str(attrs.get("Supplier Part") or "").strip()
        lcsc_part = lcsc_raw if re.match(r"^C[0-9]+$", lcsc_raw) else None

        side = "bottom" if int(rec.get("layerId", 1)) == 2 else "top"
        cx = float(rec.get("x", 0.0)) * MIL_TO_MM + ox
        cy = float(rec.get("y", 0.0)) * MIL_TO_MM + oy
        rot = float(rec.get("angle", rec.get("rotation", 0.0)))

        lx0, ly0, lx1, ly1 = _footprint_local_bbox_mm(footprints.get(fp_uuid))
        if side == "bottom":
            # Bottom-layer footprints mirror across X axis before rotation in EasyEDA Pro
            lx0, lx1 = -lx1, -lx0
        rad = math.radians(rot)
        cos_r, sin_r = math.cos(rad), math.sin(rad)
        corners = [
            (cx + px * cos_r - py * sin_r, cy + px * sin_r + py * cos_r)
            for px in (lx0, lx1)
            for py in (ly0, ly1)
        ]
        b2_xmin = min(c[0] for c in corners)
        b2_xmax = max(c[0] for c in corners)
        b2_ymin = min(c[1] for c in corners)
        b2_ymax = max(c[1] for c in corners)

        height_mm, height_source = _resolve_height_mm(attrs, name or "", fp_name or "")
        # Priority 1: Upgrade height from exported PCBA STEP solid matching component 2D footprint box
        if step_solid_boxes:
            matched_h: float | None = None
            pad_tol = 0.35
            for sx0, sy0, sx1, sy1, sz0, sz1 in step_solid_boxes:
                scx = (sx0 + sx1) / 2.0
                scy = (sy0 + sy1) / 2.0
                in_comp_box = (b2_xmin - pad_tol <= scx <= b2_xmax + pad_tol) and (
                    b2_ymin - pad_tol <= scy <= b2_ymax + pad_tol
                )
                comp_in_solid = (sx0 - pad_tol <= cx <= sx1 + pad_tol) and (
                    sy0 - pad_tol <= cy <= sy1 + pad_tol
                )
                if in_comp_box or comp_in_solid:
                    cand_h = (sz1 - thickness_mm) if side == "top" else (-sz0)
                    if 0.1 <= cand_h <= 100.0:
                        matched_h = max(matched_h or 0.0, cand_h)
            if matched_h is not None:
                height_mm = round(matched_h, 4)
                height_source = "step_bbox"

        if height_source == "estimated":
            estimated_count += 1

        if side == "top":
            zmin, zmax = thickness_mm, thickness_mm + height_mm
        else:
            zmin, zmax = -height_mm, 0.0

        mtype_raw = f"{attrs.get('Mounting Type', '')} {fp_name or ''}".upper()
        if any(k in mtype_raw for k in ("插件", "THT", "THROUGH", "-TH_", "HDR-TH", "CONN-TH", "CAP-TH")):
            mtype = "tht"
        elif any(k in mtype_raw for k in ("贴片", "SMD", "SURFACE", "0402", "0603", "0805", "1206", "LQFP", "QFN", "SOIC", "SOT")):
            mtype = "smd"
        else:
            mtype = "unknown"

        combined_text = f"{designator} {name or ''} {fp_name or ''}"
        is_ui = bool(UI_DES_RE.match(designator))
        is_non_conn = bool(NON_CONNECTOR_DES_RE.match(designator))
        is_side_conn_candidate = (not is_non_conn) and (not is_ui) and bool(
            CONNECTOR_DES_RE.match(designator) or CONNECTOR_NAME_RE.search(combined_text)
        )
        # Edge-mounted buttons/switches (<= 3.0mm from board edge) can also be side cutouts;
        # interior LEDs/switches stay as top-face UI items without emitting false connector warnings.
        is_edge_ui_candidate = is_ui

        is_heat = designator.upper().startswith(("Q", "U", "IC", "MOS")) and any(
            k in combined_text.upper()
            for k in ("MOS", "DRV", "LDO", "REG", "BUCK", "TO-252", "TO-263", "TO-220", "PDFN")
        )

        resolved_face: str | None = None
        ov = conn_ov_map.get(designator)
        if ov:
            if ov["action"] == "cutout":
                resolved_face = ov["access_face"]
            elif ov["action"] == "ignore":
                is_side_conn_candidate = False
                is_edge_ui_candidate = False

        if (is_side_conn_candidate or is_edge_ui_candidate) and resolved_face is None:
            edge_dists = {
                "west": b2_xmin,
                "east": board_w - b2_xmax,
                "south": b2_ymin,
                "north": board_h - b2_ymax,
            }
            sorted_edges = sorted(edge_dists.items(), key=lambda kv: kv[1])
            best_face, best_dist = sorted_edges[0]
            second_dist = sorted_edges[1][1]
            if best_dist <= EDGE_PROXIMITY_MM:
                if abs(second_dist - best_dist) <= AMBIGUITY_TIE_MM and second_dist <= EDGE_PROXIMITY_MM:
                    if is_side_conn_candidate:
                        warnings.append(
                            {
                                "code": WarningCode.WARN_AMBIGUOUS_CONNECTOR.value,
                                "severity": "warning",
                                "entity_id": designator,
                                "message": (
                                    f"Connector {designator} is equidistant to two board edges "
                                    f"({best_face}:{best_dist:.2f}mm, {sorted_edges[1][0]}:{second_dist:.2f}mm); "
                                    "cutout skipped by default."
                                ),
                            }
                        )
                else:
                    resolved_face = best_face
            elif is_side_conn_candidate:
                warnings.append(
                    {
                        "code": WarningCode.WARN_AMBIGUOUS_CONNECTOR.value,
                        "severity": "warning",
                        "entity_id": designator,
                        "message": (
                            f"Connector candidate {designator} is {best_dist:.2f}mm from nearest edge "
                            f"(> {EDGE_PROXIMITY_MM}mm); cutout skipped by default."
                        ),
                    }
                )

        comp_entry = {
            "primitive_id": rid,
            "designator": designator,
            "name": name,
            "footprint_name": fp_name,
            "lcsc_part": lcsc_part,
            "mounting_type": mtype,
            "side": side,
            "center_mm": [round(cx, 4), round(cy, 4)],
            "rotation_deg": round(rot, 3),
            "bbox_2d_mm": {
                "xmin": round(b2_xmin, 4),
                "ymin": round(b2_ymin, 4),
                "xmax": round(b2_xmax, 4),
                "ymax": round(b2_ymax, 4),
            },
            "bbox_3d_mm": {
                "xmin": round(b2_xmin, 4),
                "ymin": round(b2_ymin, 4),
                "zmin": round(zmin, 4),
                "xmax": round(b2_xmax, 4),
                "ymax": round(b2_ymax, 4),
                "zmax": round(zmax, 4),
            },
            "height_mm": round(height_mm, 4),
            "height_source": height_source,
            "model_3d": None,
            "is_connector": resolved_face is not None,
            "is_heat_source": is_heat,
            "is_user_interface": is_ui,
            "movable_in_optimization": False,
            "thermal": None,
        }
        components.append(comp_entry)

        if resolved_face is not None:
            face_vec = {
                "north": [0.0, 1.0, 0.0],
                "south": [0.0, -1.0, 0.0],
                "east": [1.0, 0.0, 0.0],
                "west": [-1.0, 0.0, 0.0],
                "top": [0.0, 0.0, 1.0],
                "bottom": [0.0, 0.0, -1.0],
            }[resolved_face]
            if resolved_face in {"north", "south"}:
                c_w = max(b2_xmax - b2_xmin, 3.0)
                u_center = (b2_xmin + b2_xmax) / 2.0
                protrusion = (b2_ymax - board_h) if resolved_face == "north" else (-b2_ymin)
            elif resolved_face in {"east", "west"}:
                c_w = max(b2_ymax - b2_ymin, 3.0)
                u_center = (b2_ymin + b2_ymax) / 2.0
                protrusion = (b2_xmax - board_w) if resolved_face == "east" else (-b2_xmin)
            else:
                c_w = max(b2_xmax - b2_xmin, 3.0)
                u_center = (b2_xmin + b2_xmax) / 2.0
                protrusion = 0.0

            c_h = max(height_mm, 2.5)
            z_center = (zmin + zmax) / 2.0
            connectors.append(
                {
                    "designator": designator,
                    "primitive_id": rid,
                    "connector_type": _infer_connector_type(combined_text),
                    "access_face": resolved_face,
                    "mating_direction": face_vec,
                    "body_bbox_3d_mm": comp_entry["bbox_3d_mm"],
                    "cutout_profile_mm": {
                        "shape": "rounded_rect",
                        "width_mm": round(c_w, 4),
                        "height_mm": round(c_h, 4),
                        "corner_radius_mm": 0.5,
                        "center_on_face_mm": [round(u_center, 4), round(z_center, 4)],
                    },
                    "plug_overmold_clearance_mm": None,
                    "protrusion_past_board_edge_mm": round(protrusion, 4),
                    "conn_half_width_tol_mm": 0.10,
                }
            )

    if estimated_count > 0:
        warnings.append(
            {
                "code": WarningCode.WARN_HEIGHT_FALLBACK_ESTIMATED.value,
                "severity": "warning",
                "entity_id": None,
                "message": (
                    f"{estimated_count} component(s) fell back to estimated height; "
                    "C04 Z clearance >= 0.80 mm enforced."
                ),
            }
        )

    # 6. Keepout regions & bound HEIGHT rules
    height_rules_mm: dict[str, float] = {}
    for (rtype, rid), rec in pcb.items():
        if rtype == "RULE" and "HEIGHT" in rid.upper():
            ctx = rec.get("ruleContext") or {}
            if isinstance(ctx, dict) and ctx.get("maxHeight") is not None:
                raw_h = float(ctx["maxHeight"])
                # .epcb2 RULE (HEIGHT) stores maxHeight internally in mil (1 mil = 0.0254 mm)
                if raw_h > 0:
                    height_rules_mm[rid] = round(raw_h * MIL_TO_MM, 4)

    region_max_h: dict[str, float] = {}
    for (rtype, _), rec in pcb.items():
        if rtype == "RULE_SELECTOR":
            sel = rec.get("ruleSelect")
            if isinstance(sel, list) and len(sel) >= 2 and sel[0] == "REGION":
                reg_id = str(sel[1])
                bound_rule_id = rec.get("ruleId")
                if bound_rule_id is not None and str(bound_rule_id) in height_rules_mm:
                    region_max_h[reg_id] = height_rules_mm[str(bound_rule_id)]
                elif height_rules_mm:
                    region_max_h[reg_id] = next(iter(height_rules_mm.values()))

    rule_type_map: dict[Any, str] = {
        2: "NO_COMPONENTS",
        5: "NO_WIRES",
        6: "NO_FILLS",
        7: "NO_POURS",
        8: "NO_INNER_ELECTRICAL_LAYERS",
        9: "FOLLOW_REGION_RULE",
        "COMPONENT": "NO_COMPONENTS",
        "TRACK": "NO_WIRES",
        "VIA": "NO_WIRES",
        "FILL": "NO_FILLS",
        "COPPER": "NO_POURS",
        "PLANE": "NO_INNER_ELECTRICAL_LAYERS",
    }
    keepout_regions: list[dict[str, Any]] = []
    for (rtype, rid), rec in pcb.items():
        if rtype != "REGION":
            continue
        pts = _extract_points_from_path(rec.get("path") or rec.get("complexPolygon") or [])
        if len(pts) < 3:
            continue
        lid = int(rec.get("layerId", 1))
        side = "top" if lid == 1 else ("bottom" if lid == 2 else "both")
        raw_rtypes = rec.get("prohibitType") or rec.get("ruleType") or []
        mapped: list[str] = []
        for r in raw_rtypes:
            key = r.upper() if isinstance(r, str) else r
            if key in rule_type_map and rule_type_map[key] not in mapped:
                mapped.append(rule_type_map[key])
        keepout_regions.append(
            {
                "region_id": rid,
                "name": rec.get("name") or rec.get("regionName"),
                "layer_id": lid,
                "side": side,
                "rule_types": mapped,
                "max_height_mm": region_max_h.get(rid),
                "polygon_mm": [[round(p[0] + ox, 4), round(p[1] + oy, 4)] for p in pts],
                "holes_mm": [],
            }
        )

    # 7. Routing state
    track_count = sum(
        1 for (rt, _), r in pcb.items()
        if rt in {"LINE", "TRACK", "ARC"} and int(r.get("layerId", 0)) in ({1, 2} | set(range(15, 47)))
    )
    via_count = sum(1 for (rt, _) in pcb if rt == "VIA")
    pour_count = sum(1 for (rt, _) in pcb if rt in {"POUR", "COPPERAREA"})
    is_routed = (track_count > 0) or (via_count > 0)

    pcb_uuid = "PCB1"
    if isinstance(proj_meta.get("profile"), dict):
        pcbs = proj_meta["profile"].get("pcbs")
        if isinstance(pcbs, dict) and pcbs:
            pcb_uuid = next(iter(pcbs.keys()))
        elif isinstance(pcbs, list) and pcbs:
            pcb_uuid = str(pcbs[0])

    board_dict: dict[str, Any] = {
        "outline_mm": outline_norm,
        "cutouts_mm": cutouts_mm,
        "bbox_2d_mm": {
            "xmin": 0.0,
            "ymin": 0.0,
            "xmax": board_w,
            "ymax": board_h,
        },
        "thickness_mm": thickness_mm,
        "thickness_source": thickness_source,
        "layer_count": layer_count,
        "edge_panelization": {
            "default_edge_type": "routed",
            "vcut_edges": [],
        },
    }
    if copper_oz is not None:
        board_dict["copper_weight_oz"] = copper_oz

    features: dict[str, Any] = {
        "schema_version": "1.0.0",
        "units": {
            "length": "mm",
            "angle": "deg",
            "temperature": "C",
            "power": "W",
            "current": "A",
        },
        "source": {
            "project_name": project_path.stem,
            "project_path": str(project_path),
            "pcb_name": epcb2_path.stem,
            "pcb_uuid": pcb_uuid,
            "epcb2_path": str(epcb2_path),
            "epcb2_sha256": sha256_file(epcb2_path),
            "eprj3_sha256": sha256_file(project_path),
            "extractor_version": __version__,
            "geometry_mode": geometry_mode,
            "step_export_path": resolved_step_path,
            "idx_export_path": None,
            "extracted_at": datetime.now(timezone.utc).isoformat(),
            "lceda_cli_version": lceda_cli_version,
            "extraction_modes": extraction_modes,
        },
        "coordinate_system": {
            "origin_mode": "pcb_bbox_min_corner",
            "origin_offset_mm": [round(ox, 4), round(oy, 4)],
            "z_datum": "pcb_bottom_face_z0",
            "handedness": "right_handed_z_up",
        },
        "board": board_dict,
        "mounting_holes": mounting_holes,
        "components": components,
        "connectors": connectors,
        "keepout_regions": keepout_regions,
        "routing_state": {
            "is_routed": is_routed,
            "track_count": track_count,
            "via_count": via_count,
            "pour_count": pour_count,
            "initial_drc_error_count": initial_drc_cnt,
        },
        "extraction_warnings": warnings,
    }

    validate_against_schema(features, "board_features.schema.json")
    return features
