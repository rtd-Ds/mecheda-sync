"""Deterministic .eprj3 / .epcb2 disk feature extractor.

Implements P1 probe findings (docs/03_eprj3_probe_notes.md) and v1.3 geometry/connector
boundary contracts (docs/01_interfaces_and_rules.md Section 5 & SKILL.md Section 0-1).
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from shapely.geometry import Polygon

from mecheda import __version__
from mecheda.errors import ErrorCode, MechEDAError, WarningCode
from mecheda.solver.rules import sha256_file, validate_against_schema, validate_case_override_dict

MIL_TO_MM = 0.0254

CONNECTOR_NAME_RE = re.compile(
    r"(USB|TYPE[-_]?C|RJ45|CAN|DB9|XT30|XT60|DC[-_]?JACK|BARREL|TERM|SMA|SD|TF|"
    r"SW|KEY|BTN|LED|CONN|HDR|HEADER|XH|GH|VH|JST|KF|MOLEX|PH2\.0|PINHEADER)",
    re.IGNORECASE,
)
CONNECTOR_DES_RE = re.compile(r"^(J|CN|P|USB|CON|SW|KEY|BTN|LED)\d+", re.IGNORECASE)
TITLE_HEIGHT_RE = re.compile(r"[-_]H(\d+(?:\.\d+)?)", re.IGNORECASE)
PROP_MM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(mm)?", re.IGNORECASE)

EDGE_PROXIMITY_MM = 3.0
AMBIGUITY_TIE_MM = 0.5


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
    return proj_meta, candidates[0]


def parse_epcb2_documents(epcb2_path: Path) -> dict[str, Any]:
    """Parse multi-document .epcb2 stream with ticket-based latest-wins merging."""
    pcb_records: dict[tuple[str, str], tuple[int, dict[str, Any]]] = {}
    footprints: dict[str, dict[tuple[str, str], tuple[int, dict[str, Any]]]] = {}
    devices: dict[str, dict[str, Any]] = {}

    cur_doc_type: str | None = None
    cur_doc_uuid: str | None = None
    max_ticket = 0

    for raw_line in epcb2_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or "||" not in line:
            continue
        outer_str, rest = line.split("||", 1)
        if rest.endswith("|"):
            inner_str = rest[:-1]
        else:
            inner_str = rest
        try:
            outer = json.loads(outer_str)
        except json.JSONDecodeError:
            continue

        rec_type = str(outer.get("type", ""))
        rec_id = str(outer.get("id", ""))
        ticket = int(outer.get("ticket", 0) or 0)
        if ticket > max_ticket:
            max_ticket = ticket

        if inner_str == '""' or inner_str == "":
            inner = None
        else:
            try:
                inner = json.loads(inner_str)
            except json.JSONDecodeError:
                continue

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
    """Extract [x_mm, y_mm] vertices from EasyEDA Pro POLY/REGION path array (in mil)."""
    if not isinstance(path, list):
        return []
    pts: list[list[float]] = []
    # Path can be nested list [[x, y, "L", ...]] or flat [x, y, "L", x2, y2, ...]
    tokens = path[0] if (path and isinstance(path[0], list)) else path
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if isinstance(tok, str):
            cmd = tok.upper()
            i += 1
            if cmd == "ARC" and i + 2 < n:
                # ARC [angle, x, y] or similar - take endpoint
                if isinstance(tokens[i + 1], (int, float)) and isinstance(tokens[i + 2], (int, float)):
                    pts.append([float(tokens[i + 1]) * MIL_TO_MM, float(tokens[i + 2]) * MIL_TO_MM])
                i += 3
            continue
        if isinstance(tok, (int, float)) and i + 1 < n and isinstance(tokens[i + 1], (int, float)):
            pts.append([float(tok) * MIL_TO_MM, float(tokens[i + 1]) * MIL_TO_MM])
            i += 2
        else:
            i += 1

    # Remove consecutive duplicates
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

    # Check if all long edges (>= 1.0 mm) are within 1.0 deg of orthogonal X/Y axes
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
    if "SMA" in t:
        return "sma_rf"
    if "SD" in t or "TF" in t:
        return "sd_slot"
    if "DC" in t or "BARREL" in t:
        return "dc_barrel"
    if "TERM" in t or "KF" in t or "VH" in t:
        return "terminal_block"
    if "HDR" in t or "HEADER" in t or "PIN" in t:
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
                    # Transform sizeZ in EasyEDA is in mil if > 50 else mm
                    h = sz * MIL_TO_MM if sz > 50.0 else sz
                    if 0.0 < h <= 100.0:
                        return h, "transform_size_z"
            except ValueError:
                pass

    title = str(attrs.get("3D Model Title") or footprint or name or "")
    m = TITLE_HEIGHT_RE.search(title)
    if m:
        h = float(m.group(1))
        if 0.0 < h <= 100.0:
            return h, "title_regex"

    # Estimated fallback by package family
    upper = f"{name} {footprint}".upper()
    if any(k in upper for k in ("0402", "0603", "0805", "1206")):
        return 1.2, "estimated"
    if any(k in upper for k in ("LQFP", "QFN", "SOIC", "SOT", "TSSOP")):
        return 2.0, "estimated"
    if any(k in upper for k in ("CAP-TH", "ELEC", "IND", "COIL")):
        return 10.0, "estimated"
    if any(k in upper for k in ("USB", "TYPE-C", "RJ45", "XH", "HDR", "HEADER", "TERM", "XT")):
        return 6.0, "estimated"
    return 3.0, "estimated"


def _footprint_local_bbox_mm(fp_recs: dict[tuple[str, str], dict[str, Any]] | None) -> tuple[float, float, float, float]:
    """Estimate 2D local bbox (xmin, ymin, xmax, ymax) in mm from footprint pads/lines."""
    if not fp_recs:
        return (-2.0, -2.0, 2.0, 2.0)
    xs: list[float] = []
    ys: list[float] = []
    for (rtype, _), rec in fp_recs.items():
        if rtype == "PAD":
            x = float(rec.get("x", 0.0)) * MIL_TO_MM
            y = float(rec.get("y", 0.0)) * MIL_TO_MM
            pad = rec.get("pad")
            half = 0.6
            if isinstance(pad, list) and len(pad) >= 3:
                try:
                    w = float(pad[1]) * MIL_TO_MM
                    h = float(pad[2]) * MIL_TO_MM
                    half = max(w, h) / 2.0
                except (ValueError, TypeError):
                    pass
            xs.extend([x - half, x + half])
            ys.extend([y - half, y + half])
        elif rtype == "LINE":
            for kx, ky in (("startX", "startY"), ("endX", "endY")):
                if kx in rec and ky in rec:
                    xs.append(float(rec[kx]) * MIL_TO_MM)
                    ys.append(float(rec[ky]) * MIL_TO_MM)
    if not xs or not ys:
        return (-2.0, -2.0, 2.0, 2.0)
    return (min(xs), min(ys), max(xs), max(ys))


def extract_board_features(
    project_path: Path,
    *,
    envelope_box: bool = False,
    override: dict[str, Any] | None = None,
    lceda_cli_version: str = "epcb2_disk_offline",
) -> dict[str, Any]:
    """Extract normalized board_features.json from a real .eprj3 project."""
    proj_meta, epcb2_path = resolve_epcb2_path(project_path)
    parsed = parse_epcb2_documents(epcb2_path)
    pcb = parsed["pcb"]
    footprints = parsed["footprints"]
    devices = parsed["devices"]

    applied_ov = validate_case_override_dict(override) if override else {}
    conn_ov_map = {c["designator"]: c for c in applied_ov.get("connectors", [])}

    # 1. Board outline (BOARD singleton or POLY on layer 11)
    outline_pts_raw: list[list[float]] = []
    best_area = 0.0
    for (rtype, _), rec in pcb.items():
        if rtype == "BOARD" and "path" in rec:
            pts = _extract_points_from_path(rec["path"])
            if len(pts) >= 3:
                area = Polygon(pts).area
                if area > best_area:
                    best_area = area
                    outline_pts_raw = pts
        elif rtype == "POLY" and rec.get("layerId") == 11 and "path" in rec:
            pts = _extract_points_from_path(rec["path"])
            if len(pts) >= 3:
                area = Polygon(pts).area
                if area > best_area:
                    best_area = area
                    outline_pts_raw = pts

    if not outline_pts_raw:
        raise MechEDAError(
            ErrorCode.ERR_INVALID_OR_MISSING_OUTLINE,
            f"No closed board outline (BOARD or POLY layerId=11) found in {epcb2_path.name}.",
            details={"epcb2_path": str(epcb2_path)},
        )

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

    # 2. Board thickness
    thickness_mm = 1.6
    thickness_source = "default_1_6mm"
    for (rtype, _), rec in pcb.items():
        if rtype == "D3_ATTRIBUTE" and rec.get("substrateHeight"):
            try:
                val = float(rec["substrateHeight"])
                if 0.2 <= val <= 10.0:
                    thickness_mm = round(val, 4)
                    thickness_source = "d3_substrate_height"
                    break
            except (ValueError, TypeError):
                pass

    # 3. Mounting holes (layer 12 FILL circles or standalone large PADs)
    mounting_holes: list[dict[str, Any]] = []
    hole_idx = 1
    for (rtype, rid), rec in pcb.items():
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
            if isinstance(hole, list) and len(hole) >= 2:
                try:
                    dia = float(hole[1]) * MIL_TO_MM
                except (ValueError, TypeError):
                    dia = 0.0
                if 1.8 <= dia <= 8.0:
                    cx = float(rec.get("x", 0.0)) * MIL_TO_MM + ox
                    cy = float(rec.get("y", 0.0)) * MIL_TO_MM + oy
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
    components: list[dict[str, Any]] = []
    connectors: list[dict[str, Any]] = []
    estimated_count = 0

    for (rtype, rid), rec in pcb.items():
        if rtype != "COMPONENT":
            continue
        attrs = dict(rec.get("attrs") or {})
        attrs.update(attrs_by_parent.get(rid, {}))

        designator = str(attrs.get("Designator") or rec.get("designator") or rid)
        name = str(attrs.get("Name") or "") or None
        fp_uuid = str(attrs.get("Footprint") or rec.get("footprintId") or "")
        dev_uuid = str(attrs.get("Device") or "")
        dev_meta = devices.get(dev_uuid, {})
        dev_attrs = dev_meta.get("attributes") if isinstance(dev_meta, dict) else {}
        if isinstance(dev_attrs, dict):
            for k, v in dev_attrs.items():
                attrs.setdefault(k, v)

        fp_name = str(attrs.get("FootprintName") or attrs.get("Package") or fp_uuid or "") or None
        lcsc_raw = str(attrs.get("Supplier Part") or "")
        lcsc_part = lcsc_raw if re.match(r"^C[0-9]+$", lcsc_raw) else None

        side = "bottom" if int(rec.get("layerId", 1)) == 2 else "top"
        cx = float(rec.get("x", 0.0)) * MIL_TO_MM + ox
        cy = float(rec.get("y", 0.0)) * MIL_TO_MM + oy
        rot = float(rec.get("rotation", 0.0))

        lx0, ly0, lx1, ly1 = _footprint_local_bbox_mm(footprints.get(fp_uuid))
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
        if height_source == "estimated":
            estimated_count += 1

        if side == "top":
            zmin, zmax = thickness_mm, thickness_mm + height_mm
        else:
            zmin, zmax = -height_mm, 0.0

        mtype_raw = str(attrs.get("Mounting Type") or "").lower()
        if "插件" in mtype_raw or "tht" in mtype_raw or "through" in mtype_raw:
            mtype = "tht"
        elif "贴片" in mtype_raw or "smd" in mtype_raw or "surface" in mtype_raw:
            mtype = "smd"
        else:
            mtype = "unknown"

        combined_text = f"{designator} {name or ''} {fp_name or ''}"
        is_conn_candidate = bool(
            CONNECTOR_DES_RE.match(designator) or CONNECTOR_NAME_RE.search(combined_text)
        )
        is_heat = designator.upper().startswith(("Q", "U", "IC", "MOS")) and any(
            k in combined_text.upper() for k in ("MOS", "DRV", "LDO", "REG", "BUCK", "TO-252", "TO-263", "TO-220", "PDFN")
        )

        # Connector edge proximity & override resolution
        resolved_face: str | None = None
        ov = conn_ov_map.get(designator)
        if ov:
            if ov["action"] == "cutout":
                resolved_face = ov["access_face"]
            elif ov["action"] == "ignore":
                is_conn_candidate = False

        if is_conn_candidate and resolved_face is None:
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
            else:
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
            "is_user_interface": bool(re.search(r"(SW|KEY|BTN|LED)", designator, re.IGNORECASE)),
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

    # 6. Keepout regions
    rule_type_map = {
        2: "NO_COMPONENTS",
        5: "NO_WIRES",
        6: "NO_FILLS",
        7: "NO_POURS",
        8: "NO_INNER_ELECTRICAL_LAYERS",
        9: "FOLLOW_REGION_RULE",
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
        mapped = [rule_type_map[r] for r in raw_rtypes if r in rule_type_map]
        keepout_regions.append(
            {
                "region_id": rid,
                "name": rec.get("name") or rec.get("regionName"),
                "layer_id": lid,
                "side": side,
                "rule_types": mapped,
                "max_height_mm": None,
                "polygon_mm": [[round(p[0] + ox, 4), round(p[1] + oy, 4)] for p in pts],
                "holes_mm": [],
            }
        )

    # 7. Routing state
    track_count = sum(
        1 for (rt, _), r in pcb.items()
        if rt in {"LINE", "TRACK", "ARC"} and int(r.get("layerId", 0)) in {1, 2, 15, 16, 17, 18}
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
            "step_export_path": None,
            "idx_export_path": None,
            "extracted_at": datetime.now(timezone.utc).isoformat(),
            "lceda_cli_version": lceda_cli_version,
            "extraction_modes": ["epcb2_disk"],
        },
        "coordinate_system": {
            "origin_mode": "pcb_bbox_min_corner",
            "origin_offset_mm": [round(ox, 4), round(oy, 4)],
            "z_datum": "pcb_bottom_face_z0",
            "handedness": "right_handed_z_up",
        },
        "board": {
            "outline_mm": outline_norm,
            "cutouts_mm": [],
            "bbox_2d_mm": {
                "xmin": 0.0,
                "ymin": 0.0,
                "xmax": board_w,
                "ymax": board_h,
            },
            "thickness_mm": thickness_mm,
            "thickness_source": thickness_source,
            "layer_count": 2,
            "edge_panelization": {
                "default_edge_type": "routed",
                "vcut_edges": [],
            },
        },
        "mounting_holes": mounting_holes,
        "components": components,
        "connectors": connectors,
        "keepout_regions": keepout_regions,
        "routing_state": {
            "is_routed": is_routed,
            "track_count": track_count,
            "via_count": via_count,
            "pour_count": pour_count,
            "initial_drc_error_count": None,
        },
        "extraction_warnings": warnings,
    }

    validate_against_schema(features, "board_features.schema.json")
    return features
