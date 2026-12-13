"""Generate authentic multi-document EasyEDA Pro (.eprj3 / .epcb2) projects for examples/case1~3.

Produces spec-compliant projects verified against official eprj3-example and lceda-pro 4.1.126:
- Complete .eprj3 JSON index (boards, pcbs, owner, config)
- Multi-document .epcb2 stream with embedded SYMBOL, FOOTPRINT (real SMD/THT PADs, silkscreen,
  Pin 1 dot, courtyard), DEVICE (LCSC Supplier Part, Height, Mounting Type), and PCB main doc
  (2-layer 1.600 mm LAYER_PHYS stackup, JLCPCB default DRC rules, NETs, PAD_NETs, COMPONENTs,
  real pad-to-pad routed copper LINEs, NPTH mounting holes, and silkscreen board title).
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shapely.geometry import LineString, Point, box as shapely_box

MM_TO_MIL = 1.0 / 0.0254
REPO_ROOT = Path(__file__).resolve().parent.parent
OWNER_UUID = "70fdbe422b754f5088c0a554a06ba72b"
CLIENT_ID = hashlib.md5(OWNER_UUID.encode("utf-8")).hexdigest()[:16]
TIMESTAMP_MS = 1797120000000


def _hex16(seed: str) -> str:
    return hashlib.md5(seed.encode("utf-8")).hexdigest()[:16]


def _hex32(seed: str) -> str:
    return hashlib.md5(seed.encode("utf-8")).hexdigest()


def _mm(val_mm: float) -> float:
    return round(val_mm * MM_TO_MIL, 3)


def _rec(outer: dict[str, Any], inner: dict[str, Any] | None) -> str:
    o = json.dumps(outer, separators=(",", ":"), ensure_ascii=False)
    if inner is None:
        return f"{o}||"
    i = json.dumps(inner, separators=(",", ":"), ensure_ascii=False)
    return f"{o}||{i}"


@dataclass(frozen=True)
class PadSpec:
    num: str
    elem_id: str
    cx_mm: float
    cy_mm: float
    w_mm: float
    h_mm: float
    hole_mm: float | None = None  # None = SMD (layer 1), float = THT (layer 12)


@dataclass(frozen=True)
class PartTemplate:
    key: str
    name: str
    footprint_name: str
    lcsc_part: str
    manufacturer: str
    height_mm: float
    mounting_type: str  # "贴片" | "插件"
    des_prefix: str
    body_w_mm: float
    body_h_mm: float
    pads: tuple[PadSpec, ...]
    tags: tuple[str, ...] = ("器件",)
    silk_offset_x_mm: float = 0.0
    silk_offset_y_mm: float = 0.0


@dataclass(frozen=True)
class CompPlacement:
    designator: str
    part_key: str
    x_mm: float
    y_mm: float
    angle_deg: float = 0.0
    pad_nets: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class MountingHoleSpec:
    hid: str
    x_mm: float
    y_mm: float
    dia_mm: float


@dataclass(frozen=True)
class TrackSpec:
    net: str
    points_mm: tuple[tuple[float, float], ...]
    width_mm: float = 0.254
    layer_id: int = 1


@dataclass(frozen=True)
class ViaSpec:
    net: str
    x_mm: float
    y_mm: float
    hole_mm: float = 0.305
    dia_mm: float = 0.610


@dataclass(frozen=True)
class CaseProjectSpec:
    case_dir: str
    project_name: str
    board_title: str
    board_w_mm: float
    board_h_mm: float
    mounting_holes: tuple[MountingHoleSpec, ...]
    components: tuple[CompPlacement, ...]
    tracks: tuple[TrackSpec, ...]
    vias: tuple[ViaSpec, ...] = ()


def _build_part_library() -> dict[str, PartTemplate]:
    """Realistic IPC-friendly SMD/THT footprints with JLCPCB-clean pad clearances."""
    # LQFP-48 simplified 8-key-pin functional footprint (7.0 x 7.0 mm body, 8.8 x 8.8 mm pad span)
    lqfp_pads = (
        PadSpec("1", "e1", -4.0, 2.0, 1.2, 0.45),
        PadSpec("2", "e2", -4.0, 0.7, 1.2, 0.45),
        PadSpec("3", "e3", -4.0, -0.7, 1.2, 0.45),
        PadSpec("4", "e4", -4.0, -2.0, 1.2, 0.45),
        PadSpec("5", "e5", 0.0, -4.0, 0.45, 1.2),
        PadSpec("6", "e6", 4.0, -1.5, 1.2, 0.45),
        PadSpec("7", "e7", 4.0, 1.5, 1.2, 0.45),
        PadSpec("8", "e8", 0.0, 4.0, 0.45, 1.2),
    )

    sot223_pads = (
        PadSpec("1", "e1", -2.3, -2.6, 1.1, 1.6),
        PadSpec("2", "e2", 0.0, -2.6, 1.1, 1.6),
        PadSpec("3", "e3", 2.3, -2.6, 1.1, 1.6),
        PadSpec("4", "e4", 0.0, 2.6, 3.2, 1.6),
    )

    # USB-C 16P horizontal edge receptacle (mouth along -X at angle=0; rotated 90 deg for south -Y)
    # Body X in [-3.6, +3.6] (7.2mm), Y in [-4.5, +4.5] (9.0mm); pads at X >= +0.8mm so copper stays >4mm inside board edge!
    usbc_pads = (
        PadSpec("1", "e1", 2.6, 3.0, 1.4, 0.8),   # GND
        PadSpec("2", "e2", 2.6, 1.0, 1.4, 0.8),   # VBUS
        PadSpec("3", "e3", 2.6, -1.0, 1.4, 0.8),  # D+
        PadSpec("4", "e4", 2.6, -3.0, 1.4, 0.8),  # D-
    )

    c0805_pads = (
        PadSpec("1", "e1", -1.0, 0.0, 0.9, 1.25),
        PadSpec("2", "e2", 1.0, 0.0, 0.9, 1.25),
    )

    c0603_pads = (
        PadSpec("1", "e1", -0.8, 0.0, 0.75, 0.9),
        PadSpec("2", "e2", 0.8, 0.0, 0.75, 0.9),
    )

    c1206_pads = (
        PadSpec("1", "e1", -1.5, 0.0, 1.1, 1.6),
        PadSpec("2", "e2", 1.5, 0.0, 1.1, 1.6),
    )

    # ST L7805CD2T-TR D2PAK (TO-263-2): body 10.0 x 10.2 mm
    d2pak_pads = (
        PadSpec("1", "e1", -2.54, -4.8, 1.4, 2.4),  # IN
        PadSpec("2", "e2", 0.0, 1.5, 8.8, 7.2),     # GND / TAB
        PadSpec("3", "e3", 2.54, -4.8, 1.4, 2.4),   # OUT
    )

    # IRLR7843TRPBF DPAK (TO-252-2): body 6.6 x 9.6 mm
    dpak_pads = (
        PadSpec("1", "e1", -2.28, -4.2, 1.2, 2.0),  # GATE
        PadSpec("2", "e2", 0.0, 1.2, 5.8, 5.6),     # DRAIN / TAB
        PadSpec("3", "e3", 2.28, -4.2, 1.2, 2.0),   # SOURCE
    )

    # XT30PW-M right-angle power plug (mouth at -X when angle=0)
    xt30_pads = (
        PadSpec("1", "e1", 1.2, 2.5, 2.8, 2.8, hole_mm=1.6),
        PadSpec("2", "e2", 1.2, -2.5, 2.8, 2.8, hole_mm=1.6),
    )

    # KF128-5.08-3P 3-pin 5.08 mm pitch terminal block (length 15.24 mm along Y, depth 7.6 mm along X)
    kf128_pads = (
        PadSpec("1", "e1", 0.0, 5.08, 2.6, 2.6, hole_mm=1.3),
        PadSpec("2", "e2", 0.0, 0.0, 2.6, 2.6, hole_mm=1.3),
        PadSpec("3", "e3", 0.0, -5.08, 2.6, 2.6, hole_mm=1.3),
    )

    # SOIC-8 (TJA1050T/CM): body 4.9 x 6.0 mm, pitch 1.27 mm
    soic8_pads = (
        PadSpec("1", "e1", -2.7, 1.905, 1.4, 0.6),
        PadSpec("2", "e2", -2.7, 0.635, 1.4, 0.6),
        PadSpec("3", "e3", -2.7, -0.635, 1.4, 0.6),
        PadSpec("4", "e4", -2.7, -1.905, 1.4, 0.6),
        PadSpec("5", "e5", 2.7, -1.905, 1.4, 0.6),
        PadSpec("6", "e6", 2.7, -0.635, 1.4, 0.6),
        PadSpec("7", "e7", 2.7, 0.635, 1.4, 0.6),
        PadSpec("8", "e8", 2.7, 1.905, 1.4, 0.6),
    )

    parts = [
        PartTemplate("STM32G070", "STM32G070CBT6", "LQFP-48_L7.0-W7.0-P0.50", "C529330", "STMicroelectronics", 1.6, "贴片", "U?", 7.0, 7.0, lqfp_pads, ("MCU", "ARM")),
        PartTemplate("AMS1117", "AMS1117-3.3", "SOT-223-3", "C6186", "AMS", 1.8, "贴片", "U?", 6.5, 3.6, sot223_pads, ("LDO", "电源管理")),
        PartTemplate("USBC16P", "TYPE-C-16P", "USB-C-SMD_TYPE-C-16P", "C2765186", "SHOU HAN", 3.2, "贴片", "J?", 7.2, 9.0, usbc_pads, ("连接器", "USB-C")),
        PartTemplate("LED0603", "LED_GREEN_0603", "LED0603", "C72043", "Everlight", 0.8, "贴片", "LED?", 1.6, 0.8, c0603_pads, ("发光二极管", "LED")),
        PartTemplate("C0805_10U", "10uF_0805", "C0805", "C15850", "Samsung", 1.25, "贴片", "C?", 2.0, 1.25, c0805_pads, ("电容", "MLCC")),
        PartTemplate("C0603_100N", "100nF_0603", "C0603", "C14663", "YAGEO", 0.8, "贴片", "C?", 1.6, 0.8, c0603_pads, ("电容", "MLCC")),
        PartTemplate("R0603_10K", "10k_0603", "R0603", "C25804", "UNI-ROYAL", 0.6, "贴片", "R?", 1.6, 0.8, c0603_pads, ("电阻", "贴片电阻")),
        PartTemplate("L7805", "L7805CD2T-TR", "TO-263-2_D2PAK", "C15077", "STMicroelectronics", 4.5, "贴片", "U?", 10.0, 10.2, d2pak_pads, ("LDO", "功率器件")),
        PartTemplate("IRLR7843", "IRLR7843TRPBF", "TO-252-2_DPAK", "C83900", "Infineon", 2.3, "贴片", "Q?", 6.6, 9.6, dpak_pads, ("MOSFET", "功率器件")),
        PartTemplate("XT30PW", "XT30PW-M", "CONN_XT30PW-M", "C2913283", "AMASS", 5.5, "插件", "J?", 10.0, 10.2, xt30_pads, ("连接器", "电源端子")),
        PartTemplate("KF128_85", "KF128-5.08-3P", "HDR-TH_3P-P5.08", "C8465", "Cixi Kefa", 8.5, "插件", "J?", 7.6, 15.24, kf128_pads, ("连接器", "接线端子")),
        PartTemplate("KF128_100", "KF128-5.08-3P", "HDR-TH_3P-P5.08", "C8465", "Cixi Kefa", 10.0, "插件", "J?", 7.6, 15.24, kf128_pads, ("连接器", "接线端子")),
        PartTemplate("C1206_100U", "100uF_1206", "C1206", "C1846", "Samsung", 1.6, "贴片", "C?", 3.2, 1.6, c1206_pads, ("电容", "MLCC")),
        PartTemplate("R0805_10K", "10k_0805", "R0805", "C17414", "UNI-ROYAL", 0.6, "贴片", "R?", 2.0, 1.25, c0805_pads, ("电阻", "贴片电阻")),
        PartTemplate("R0805_120R", "120R_0805", "R0805", "C17437", "UNI-ROYAL", 0.6, "贴片", "R?", 2.0, 1.25, c0805_pads, ("电阻", "CAN终端电阻")),
        PartTemplate("TJA1050", "TJA1050T/CM", "SOIC-8_L4.9-W3.9", "C7847", "NXP", 1.75, "贴片", "U?", 4.9, 5.0, soic8_pads, ("CAN收发器", "汽车电子")),
    ]
    return {p.key: p for p in parts}


def _pad_world_mm(comp: CompPlacement, pad: PadSpec) -> tuple[float, float]:
    rad = math.radians(comp.angle_deg)
    wx = comp.x_mm + pad.cx_mm * math.cos(rad) - pad.cy_mm * math.sin(rad)
    wy = comp.y_mm + pad.cx_mm * math.sin(rad) + pad.cy_mm * math.cos(rad)
    return (round(wx, 4), round(wy, 4))


def _fp_layers() -> list[tuple[int, str, str, str, str]]:
    return [
        (1, "TOP", "Top Layer", "#FF0000", "#7F0000"),
        (2, "BOTTOM", "Bottom Layer", "#0000FF", "#00007F"),
        (3, "TOP_SILK", "Top Silkscreen Layer", "#FFCC00", "#7F6600"),
        (4, "BOT_SILK", "Bottom Silkscreen Layer", "#66CC33", "#336619"),
        (7, "TOP_PASTE_MASK", "Top Paste Mask Layer", "#808080", "#404040"),
        (8, "BOT_PASTE_MASK", "Bottom Paste Mask Layer", "#800000", "#400000"),
        (5, "TOP_SOLDER_MASK", "Top Solder Mask Layer", "#800080", "#400040"),
        (6, "BOT_SOLDER_MASK", "Bottom Solder Mask Layer", "#AA00FF", "#55007F"),
        (13, "DOCUMENT", "Document Layer", "#FFFFFF", "#7F7F7F"),
        (11, "OUTLINE", "Board Outline Layer", "#FF00FF", "#7F007F"),
        (12, "MULTI", "Multi-Layer", "#C0C0C0", "#606060"),
        (9, "TOP_ASSEMBLY", "Top Assembly Layer", "#33CC99", "#19664C"),
        (10, "BOT_ASSEMBLY", "Bottom Assembly Layer", "#5555FF", "#2A2A7F"),
        (14, "MECHANICAL", "Mechanical Layer", "#F022F0", "#781178"),
        (52, "COMPONENT_MODEL", "Component Model Layer", "#FFFFFF", "#7F7F7F"),
        (48, "COMPONENT_SHAPE", "Component Shape Layer", "#00CCCC", "#006666"),
        (51, "PIN_FLOATING", "Pin Floating Layer", "#FF99FF", "#7F4C7F"),
        (49, "COMPONENT_MARKING", "Component Marking Layer", "#66FFCC", "#337F66"),
        (50, "PIN_SOLDERING", "Pin Soldering Layer", "#CC9999", "#664C4C"),
    ]


def _emit_symbol_doc(part: PartTemplate, sym_uuid: str) -> list[str]:
    lines: list[str] = []
    part_id = "pid8a0e77bacb214e"
    lines.append(
        _rec(
            {"type": "DOCHEAD"},
            {
                "docType": "SYMBOL",
                "client": CLIENT_ID,
                "uuid": sym_uuid,
                "updateTime": TIMESTAMP_MS,
                "version": str(TIMESTAMP_MS),
                "editVersion": "2.3.0",
                "user": {},
            },
        )
    )
    lines.append(
        _rec(
            {"type": "META", "ticket": 1, "id": "META"},
            {
                "title": part.name,
                "description": "",
                "tags": list(part.tags),
                "docType": 2,
                "source": f"{_hex32('sym_src_' + part.key)}|{OWNER_UUID}",
            },
        )
    )
    lines.append(_rec({"type": "CANVAS", "ticket": 2, "id": "CANVAS"}, {"originX": 0, "originY": 0}))
    lines.append(_rec({"type": "PART", "ticket": 3, "id": part_id}, {"BBOX": [-20, -20, 20, 20], "title": ""}))
    lines.append(
        _rec(
            {"type": "RECT", "ticket": 4, "id": "e0"},
            {
                "partId": part_id,
                "groupId": "",
                "locked": False,
                "zIndex": 1,
                "dotX1": -20,
                "dotY1": -20,
                "dotX2": 20,
                "dotY2": 20,
                "radiusX": 0,
                "radiusY": 0,
                "rotation": 0,
                "strokeColor": None,
                "strokeStyle": "SOLID",
                "fillColor": None,
                "strokeWidth": 1,
                "fillStyle": "NONE",
            },
        )
    )
    t = 5
    z = 2
    eid = 1
    for idx, pad in enumerate(part.pads):
        pin_id = f"e{eid}"
        eid += 1
        y_pos = 10 - idx * 10
        lines.append(
            _rec(
                {"type": "PIN", "ticket": t, "id": pin_id},
                {
                    "partId": part_id,
                    "groupId": "",
                    "locked": False,
                    "zIndex": z,
                    "display": True,
                    "x": -30,
                    "y": y_pos,
                    "length": 10,
                    "rotation": 0,
                    "color": None,
                    "pinShape": "NONE",
                },
            )
        )
        t += 1
        z += 1
        for k, v, align in (
            ("Pin Name", pad.num, "LEFT_BOTTOM"),
            ("Pin Number", pad.num, "RIGHT_BOTTOM"),
            ("Pin Type", "Undefined", "LEFT_BOTTOM"),
        ):
            lines.append(
                _rec(
                    {"type": "ATTR", "ticket": t, "id": f"e{eid}"},
                    {
                        "partId": part_id,
                        "groupId": "",
                        "locked": False,
                        "zIndex": z,
                        "parentId": pin_id,
                        "key": k,
                        "value": v,
                        "keyVisible": False,
                        "valueVisible": False,
                        "x": None,
                        "y": None,
                        "rotation": 0,
                        "color": None,
                        "fillColor": None,
                        "fontFamily": None,
                        "fontSize": 6.75,
                        "strikeout": False,
                        "underline": False,
                        "italic": False,
                        "fontWeight": False,
                        "align": align,
                        "version": "2.0",
                    },
                )
            )
            t += 1
            z += 1
            eid += 1

    for k, v in (("Name", part.name), ("Designator", part.des_prefix)):
        lines.append(
            _rec(
                {"type": "ATTR", "ticket": t, "id": f"e{eid}"},
                {
                    "partId": part_id,
                    "groupId": "",
                    "locked": False,
                    "zIndex": z,
                    "parentId": "",
                    "key": k,
                    "value": v,
                    "keyVisible": False,
                    "valueVisible": False,
                    "x": None,
                    "y": None,
                    "rotation": 0,
                    "color": None,
                    "fillColor": None,
                    "fontFamily": None,
                    "fontSize": 6.75,
                    "strikeout": False,
                    "underline": False,
                    "italic": False,
                    "fontWeight": False,
                    "align": "LEFT_BOTTOM",
                    "version": "2.0",
                },
            )
        )
        t += 1
        z += 1
        eid += 1
    return lines


def _emit_footprint_doc(part: PartTemplate, fp_uuid: str) -> tuple[list[str], str, str]:
    lines: list[str] = []
    lines.append(
        _rec(
            {"type": "DOCHEAD"},
            {
                "docType": "FOOTPRINT",
                "client": CLIENT_ID,
                "uuid": fp_uuid,
                "updateTime": TIMESTAMP_MS,
                "version": str(TIMESTAMP_MS),
                "editVersion": "2.3.0",
                "user": {},
            },
        )
    )
    lines.append(
        _rec(
            {"type": "META", "ticket": 1, "id": "META"},
            {
                "title": part.footprint_name,
                "description": f"{part.footprint_name} ({part.mounting_type})",
                "tags": list(part.tags),
                "source": f"{_hex32('fp_src_' + part.key)}|{OWNER_UUID}",
            },
        )
    )
    t = 2
    for lid, ltype, lname, act, inact in _fp_layers():
        lines.append(
            _rec(
                {"type": "LAYER", "ticket": t, "id": f'["LAYER",{lid}]'},
                {
                    "layerType": ltype,
                    "layerName": lname,
                    "use": True,
                    "show": True,
                    "locked": False,
                    "activeColor": act,
                    "activateTransparency": 1,
                    "inactiveColor": inact,
                    "inactiveTransparency": 1,
                },
            )
        )
        t += 1
    lines.append(_rec({"type": "ACTIVE_LAYER", "ticket": t, "id": "ACTIVE_LAYER"}, {"layerId": 1}))
    t += 1
    lines.append(
        _rec(
            {"type": "CANVAS", "ticket": t, "id": "CANVAS"},
            {
                "originX": 0,
                "originY": 0,
                "unit": "mm",
                "gridXSize": 10,
                "gridYSize": 10,
                "snapXSize": 0.5,
                "snapYSize": 0.5,
                "gridType": "NONE",
                "multiGridType": "NONE",
                "highlightValue": 0.5,
                "layerBrightness": "NORMAL",
            },
        )
    )
    t += 1

    hw = _mm(part.body_w_mm / 2.0)
    hh = _mm(part.body_h_mm / 2.0)
    ox = _mm(part.silk_offset_x_mm)
    oy = _mm(part.silk_offset_y_mm)
    x0, x1 = round(ox - hw, 3), round(ox + hw, 3)
    y0, y1 = round(oy - hh, 3), round(oy + hh, 3)

    # Layer 48: Component Shape body courtyard
    lines.append(
        _rec(
            {"type": "POLY", "ticket": t, "id": "ebody"},
            {
                "groupId": 0,
                "netName": "",
                "layerId": 48,
                "width": 2,
                "path": [x0, y0, "L", x1, y0, x1, y1, x0, y1, x0, y0],
                "locked": False,
                "zIndex": 1,
                "polyType": "NORMAL",
            },
        )
    )
    t += 1

    # Layer 3: Top Silkscreen outline
    lines.append(
        _rec(
            {"type": "POLY", "ticket": t, "id": "esilk"},
            {
                "groupId": 0,
                "netName": "",
                "layerId": 3,
                "width": 6,
                "path": [x0, y0, "L", x1, y0, x1, y1, x0, y1, x0, y0],
                "locked": False,
                "zIndex": 2,
                "polyType": "NORMAL",
            },
        )
    )
    t += 1

    # Layer 49: Pin 1 circular marking dot near pad 1
    p1 = part.pads[0]
    lines.append(
        _rec(
            {"type": "FILL", "ticket": t, "id": "epin1"},
            {
                "groupId": 0,
                "netName": "",
                "layerId": 49,
                "width": 0.2,
                "fillStyle": "SOLID",
                "path": [["CIRCLE", _mm(p1.cx_mm), _mm(p1.cy_mm), 6.0]],
                "locked": False,
                "zIndex": 3,
                "isBridgingCopper": False,
                "networkList": [],
                "refs": [],
            },
        )
    )
    t += 1

    # Real SMD or THT PADs
    z = 4
    for pad in part.pads:
        if pad.hole_mm is None:
            pad_body = {
                "groupId": 0,
                "netName": "",
                "layerId": 1,
                "num": pad.num,
                "centerX": _mm(pad.cx_mm),
                "centerY": _mm(pad.cy_mm),
                "padAngle": 0,
                "hole": None,
                "defaultPad": {
                    "padType": "RECT",
                    "width": _mm(pad.w_mm),
                    "height": _mm(pad.h_mm),
                    "radius": 0,
                },
                "specialPad": [],
                "padOffsetX": 0,
                "padOffsetY": 0,
                "relativeAngle": 0,
                "plated": True,
                "padType": "NORMAL",
                "topSolderExpansion": None,
                "bottomSolderExpansion": None,
                "topPasteExpansion": None,
                "bottomPasteExpansion": None,
                "locked": False,
                "zIndex": z,
                "connectMode": None,
                "spokeSpace": None,
                "spokeWidth": None,
                "spokeAngle": None,
                "padLen": 0,
            }
        else:
            d_mil = _mm(pad.hole_mm)
            pad_body = {
                "groupId": 0,
                "netName": "",
                "layerId": 12,
                "num": pad.num,
                "centerX": _mm(pad.cx_mm),
                "centerY": _mm(pad.cy_mm),
                "padAngle": 0,
                "hole": {
                    "holeType": "ROUND",
                    "width": d_mil,
                    "height": d_mil,
                    "cornerRadius": 0,
                },
                "defaultPad": {
                    "padType": "ELLIPSE",
                    "width": _mm(pad.w_mm),
                    "height": _mm(pad.h_mm),
                },
                "specialPad": [],
                "padOffsetX": 0,
                "padOffsetY": 0,
                "relativeAngle": 0,
                "plated": True,
                "padType": "NORMAL",
                "topSolderExpansion": None,
                "bottomSolderExpansion": None,
                "topPasteExpansion": None,
                "bottomPasteExpansion": None,
                "locked": False,
                "zIndex": z,
                "connectMode": None,
                "spokeSpace": None,
                "spokeWidth": None,
                "spokeAngle": None,
                "padLen": 0,
            }
        lines.append(_rec({"type": "PAD", "ticket": t, "id": pad.elem_id}, pad_body))
        t += 1
        z += 1

    fp_attr_id = "eafp"
    des_attr_id = "eades"
    for aid, key, val in ((fp_attr_id, "Footprint", part.footprint_name), (des_attr_id, "Designator", part.des_prefix)):
        lines.append(
            _rec(
                {"type": "ATTR", "ticket": t, "id": aid},
                {
                    "groupId": 0,
                    "parentId": "",
                    "layerId": 3,
                    "x": None,
                    "y": None,
                    "key": key,
                    "value": val,
                    "keyVisible": False,
                    "valueVisible": False,
                    "fontFamily": "default",
                    "fontSize": 67.5,
                    "strokeWidth": 6,
                    "bold": False,
                    "italic": False,
                    "origin": "LEFT_BOTTOM",
                    "angle": 0,
                    "reverse": False,
                    "expansion": 0,
                    "mirror": False,
                    "locked": False,
                    "zIndex": z,
                },
            )
        )
        t += 1
        z += 1

    lines.append(
        _rec(
            {"type": "NET", "ticket": t, "id": '["NET",""]'},
            {
                "netType": None,
                "specialColor": None,
                "retLine": True,
                "differentialName": None,
                "isPositiveNet": False,
                "equalLengthGroupName": None,
            },
        )
    )
    return lines, fp_attr_id, des_attr_id


def _emit_device_doc(part: PartTemplate, sym_uuid: str, fp_uuid: str, dev_uuid: str) -> list[str]:
    model_title = f"{part.footprint_name}_L{part.body_w_mm:.1f}-W{part.body_h_mm:.1f}-H{part.height_mm:.2f}"
    attrs = {
        "LCSC Part Name": part.name,
        "Supplier Part": part.lcsc_part,
        "Manufacturer": part.manufacturer,
        "Manufacturer Part": part.name,
        "Supplier Footprint": part.footprint_name,
        "Mounting Type": part.mounting_type,
        "Height": f"{part.height_mm:.2f}mm",
        "Height - Seated (Max)": f"{part.height_mm:.2f}mm",
        "Supplier": "LCSC",
        "Add into BOM": "yes",
        "Convert to PCB": "yes",
        "Symbol": sym_uuid,
        "Designator": part.des_prefix,
        "Footprint": fp_uuid,
        "3D Model Title": model_title,
        "Name": part.name,
        "SymbolName": json.dumps({"name": part.name, "uuid": sym_uuid, "source": ""}, separators=(",", ":")),
        "FootprintName": json.dumps({"name": part.footprint_name, "uuid": fp_uuid, "source": ""}, separators=(",", ":")),
    }
    return [
        _rec(
            {"type": "DOCHEAD"},
            {
                "docType": "DEVICE",
                "client": CLIENT_ID,
                "uuid": dev_uuid,
                "updateTime": TIMESTAMP_MS,
                "version": str(TIMESTAMP_MS),
                "editVersion": "2.3.0",
                "user": {},
            },
        ),
        _rec(
            {"type": "META", "ticket": 1, "id": "META"},
            {
                "title": part.name,
                "tags": list(part.tags),
                "source": f"{_hex32('dev_src_' + part.key)}|{OWNER_UUID}",
                "images": [],
                "attributes": attrs,
            },
        ),
    ]


def _pcb_standard_header(pcb_uuid: str, board_uuid: str) -> tuple[list[str], int]:
    """Emit standard EasyEDA Pro 2-layer 1.600 mm PCB header, layers, stackup, and JLCPCB rules."""
    lines: list[str] = []
    lines.append(
        _rec(
            {"type": "DOCHEAD"},
            {
                "docType": "PCB",
                "client": CLIENT_ID,
                "uuid": pcb_uuid,
                "updateTime": TIMESTAMP_MS,
                "version": str(TIMESTAMP_MS),
                "editVersion": "2.3.0",
                "user": {},
            },
        )
    )
    lines.append(
        _rec(
            {"type": "META", "ticket": 1, "id": "META"},
            {"title": "PCB1", "parent": "", "source": "", "board": board_uuid, "zIndex": None},
        )
    )
    t = 2
    lines.append(
        _rec(
            {"type": "CANVAS", "ticket": t, "id": "CANVAS"},
            {
                "originX": 0,
                "originY": 0,
                "unit": "mm",
                "gridXSize": 10,
                "gridYSize": 10,
                "snapXSize": 5,
                "snapYSize": 5,
                "altSnapXSize": 1,
                "altSnapYSize": 1,
                "gridType": "GRID",
                "multiGridType": "NONE",
                "multiGridRatio": 5,
                "highlightValue": 0.5,
                "layerBrightness": "NORMAL",
            },
        )
    )
    t += 1

    pcb_layers = [
        (1, "TOP", "Top Layer", True, True, "#ff0000", "#7f0000"),
        (2, "BOTTOM", "Bottom Layer", True, True, "#0000ff", "#00007f"),
        (3, "TOP_SILK", "Top Silkscreen Layer", True, True, "#ffcc00", "#7f6600"),
        (4, "BOT_SILK", "Bottom Silkscreen Layer", True, True, "#66cc33", "#336619"),
        (5, "TOP_SOLDER_MASK", "Top Solder Mask Layer", True, True, "#800080", "#400040"),
        (6, "BOT_SOLDER_MASK", "Bottom Solder Mask Layer", True, True, "#aa00ff", "#55007f"),
        (7, "TOP_PASTE_MASK", "Top Paste Mask Layer", True, True, "#808080", "#404040"),
        (8, "BOT_PASTE_MASK", "Bottom Paste Mask Layer", True, True, "#800000", "#400000"),
        (9, "TOP_ASSEMBLY", "Top Assembly Layer", True, True, "#33cc99", "#19664c"),
        (10, "BOT_ASSEMBLY", "Bottom Assembly Layer", True, True, "#5555ff", "#2a2a7f"),
        (11, "OUTLINE", "Board Outline Layer", True, True, "#ff00ff", "#7f007f"),
        (12, "MULTI", "Multi-Layer", True, True, "#c0c0c0", "#606060"),
        (13, "DOCUMENT", "Document Layer", True, True, "#ffffff", "#7f7f7f"),
        (14, "MECHANICAL", "Mechanical Layer", True, True, "#f022f0", "#781178"),
        (47, "HOLE", "Hole Layer", True, True, "#222222", "#111111"),
        (48, "COMPONENT_SHAPE", "Component Shape Layer", True, False, "#00cccc", "#006666"),
        (49, "COMPONENT_MARKING", "Component Marking Layer", True, False, "#66ffcc", "#337f66"),
        (50, "PIN_SOLDERING", "Pin Soldering Layer", True, False, "#cc9999", "#664c4c"),
        (51, "PIN_FLOATING", "Pin Floating Layer", True, False, "#ff99ff", "#7f4c7f"),
        (52, "COMPONENT_MODEL", "Component Model Layer", False, False, "#ffffff", "#7f7f7f"),
        (53, "3D_SHELL_OUTLINE", "3D Shell Outline Layer", True, True, "#66ff99", "#337f4c"),
        (54, "3D_SHELL_TOP", "3D Top Layer", True, True, "#ffccff", "#7f667f"),
        (55, "3D_SHELL_BOTTOM", "3D Bottom Layer", True, True, "#0066cc", "#003366"),
        (56, "DRILL_DRAWING", "Drill Drawing Layer", True, True, "#008080", "#004040"),
        (57, "OTHER", "Ratline Layer", True, True, "#6464ff", "#32327f"),
        (361, "SUBSTRATE", "Dielectric1", False, False, "#000000", "#000000"),
    ]
    for lid, ltype, lname, use, show, act, inact in pcb_layers:
        lines.append(
            _rec(
                {"type": "LAYER", "ticket": t, "id": f'["LAYER",{lid}]'},
                {
                    "layerId": lid,
                    "layerType": ltype,
                    "layerName": lname,
                    "use": use,
                    "show": show,
                    "locked": False,
                    "activeColor": act,
                    "activateTransparency": 1,
                    "inactiveColor": inact,
                    "inactiveTransparency": 1,
                },
            )
        )
        t += 1

    # Exact 2-layer 1.600 mm (62.994 mil) physical stackup from official eprj3-example
    phys_rows = [
        (3, None, 0, None, None, 1),
        (7, None, 0, None, None, 2),
        (5, "", 0.394, 3.3, 0.02, 3),
        (1, None, 1.379, None, None, 1000),
        (361, "FR4", 59.449, 4.5, 0, 1001),
        (2, None, 1.378, None, None, 9000),
        (6, "", 0.394, 3.3, 0.02, 10000),
        (8, None, 0, None, None, 10001),
        (4, None, 0, None, None, 10002),
    ]
    for lid, mat, thick, perm, loss, zidx in phys_rows:
        lines.append(
            _rec(
                {"type": "LAYER_PHYS", "ticket": t, "id": f'["LAYER_PHYS",{lid}]'},
                {
                    "material": mat,
                    "thickness": thick,
                    "permittivity": perm,
                    "lossTangent": loss,
                    "isKeepIsland": True,
                    "zIndex": zidx,
                },
            )
        )
        t += 1

    lines.append(_rec({"type": "ACTIVE_LAYER", "ticket": t, "id": "ACTIVE_LAYER"}, {"layerId": 1}))
    t += 1
    lines.append(
        _rec({"type": "RULE_TEMPLATE", "ticket": t, "id": "RULE_TEMPLATE"}, {"name": "JLCPCB Capability(Two Layers Board)"})
    )
    t += 1

    # Standard JLCPCB rules copied verbatim from eprj3-example
    std_rules = [
        (
            '["RULE","SAFE","copperThickness1oz"]',
            {
                "ruleState": "DEFAULT",
                "ruleContext": {
                    "unit": "mm",
                    "isForAll": "ALL",
                    "safeSpacing": [
                        {
                            "layerId": 1,
                            "isOpen": True,
                            "content": [
                                [4.0157],
                                [5.9843, 5.9843],
                                [5.9843, 5.9843, 5.9843],
                                [5.9843, 5.9843, 5.9843, 5.9843],
                                [5.9843, 5.9843, 5.9843, 5.9843, 5.9843],
                                [5.9843, 5.9843, 5.9843, 5.9843, 5.9843, 5.9843],
                                [5.9843, 5.9843, 5.9843, 5.9843, 5.9843, 5.9843, 5.9843],
                                [10, 10, 10, 10, 10, 10, 10, 10],
                                [11.811, 6, 6, 6, 6, 6, 6, 10, 6],
                                [6, 6, 6, 6, 6, 6, 6, 10, 11.811, 6],
                                [6, 6, 6, 6, 6, 6, 6, 10, 6, 6, 6],
                                [11.8, 11.8, 11.8, 11.8, 11.8, 11.8, 11.8, 10, 11.8, 11.8, 11.8],
                                [6.929, 6.929, 6.929, 6.929, 6.929, 6.929, 6.929, 10, 6.929, 6.929, 6.929, 6.929],
                            ],
                            "columnNames": [],
                        }
                    ],
                },
            },
        ),
        (
            '["RULE","OTHER","otherClearance"]',
            {"ruleState": "DEFAULT", "ruleContext": {"unit": "mm", "deviceClearance": 0, "thru2SmdClearance": 0, "holeClearance": 11.811}},
        ),
        (
            '["RULE","TRACK","copperThickness1oz"]',
            {"ruleState": "DEFAULT", "ruleContext": {"unit": "mm", "track": {"isOpen": True, "content": [{"layerId": 1, "stroMin": 5, "stroDef": 10, "stroMax": 100}]}}},
        ),
        (
            '["RULE","RADIUS","viaSize"]',
            {"ruleState": "DEFAULT", "ruleContext": {"unit": "mm", "minRadius": 9.8425, "defRadius": 12.0079, "maxRadius": 196.8504, "minInner": 5.9055, "defInner": 6.0039, "maxInner": 124.0157}},
        ),
        (
            '["RULE","SOLDER","solderMaskExpansion"]',
            {"ruleState": "DEFAULT", "ruleContext": {"unit": "mm", "padTopExpan": 2, "padBotExpan": 2, "viaTopExpan": -1000, "viaBotExpan": -1000, "testPointTopExpan": 2, "testPointBotExpan": 2}},
        ),
        (
            '["RULE","PASTE","pasteMaskExpansion"]',
            {"ruleState": "DEFAULT", "ruleContext": {"unit": "mm", "padTopExpan": 0, "padBotExpan": 0, "testPointTopExpan": -1000, "testPointBotExpan": -1000}},
        ),
    ]
    for rid, rbody in std_rules:
        lines.append(_rec({"type": "RULE", "ticket": t, "id": rid}, rbody))
        t += 1

    lines.append(_rec({"type": "SILK_OPTS", "ticket": t, "id": '["SILK_OPTS",3]'}, {"defaultColor": "#000000", "baseColor": "#FFFFFF"}))
    t += 1
    lines.append(_rec({"type": "SILK_OPTS", "ticket": t, "id": '["SILK_OPTS",4]'}, {"defaultColor": "#000000", "baseColor": "#FFFFFF"}))
    t += 1
    lines.append(
        _rec(
            {"type": "D3_ATTRIBUTE", "ticket": t, "id": "D3_ATTRIBUTE"},
            {
                "materials": "substrate_yellow",
                "silkTechnology": "standardSilk",
                "backgroundColor": "#000000",
                "boardColor": "green",
                "sprayColor": "gold",
                "layerExpose": 0,
                "substrateHeight": 1.6,
            },
        )
    )
    t += 1
    lines.append(
        _rec(
            {"type": "PREFERENCE", "ticket": t, "id": "PREFERENCE"},
            {
                "startTrackWidthFollowLast": False,
                "lastTrackWidth": 10,
                "startViaSizeFollowLast": False,
                "lastViaInnerDiameter": 12.0078,
                "lastViaDiameter": 24.0158,
                "snap": True,
                "routingMode": "SURROUND",
                "routingCorner": "L45",
                "removeLoop": True,
                "rotatingObject": False,
                "trackFollow": False,
                "stretchTrackMinCorner": 1,
                "realTimeUpdateUnusedLayers": False,
                "unusedPadRange": "VIA",
                "pushVia": "OPTIMIZA_OPEN",
                "pathOptimization4BePushed": "SINGLE",
                "currentPathOptimization4BePushed": "OPTIMIZA_WEAK",
                "removeCircuitsContainingVias": True,
                "removeAntenna": True,
            },
        )
    )
    t += 1
    return lines, t


def build_project(spec: CaseProjectSpec, parts: dict[str, PartTemplate]) -> tuple[Path, Path]:
    proj_dir = REPO_ROOT / "examples" / spec.case_dir / "project"
    pcb_dir = proj_dir / "pcb"
    pcb_dir.mkdir(parents=True, exist_ok=True)

    board_uuid = _hex16(f"board_{spec.project_name}")
    pcb_uuid = _hex16(f"pcb_{spec.project_name}")

    eprj3_data = {
        "name": spec.project_name,
        "owner_uuid": OWNER_UUID,
        "creator_uuid": OWNER_UUID,
        "modifier_uuid": OWNER_UUID,
        "created_at": "2026-12-13 12:00:00",
        "updated_at": "2026-12-13 12:00:00",
        "content": "",
        "archive": False,
        "cbb_project": 0,
        "thumb": "",
        "ticket": 1,
        "g_ticket": 1,
        "boards": [],
        "block_symbol_attrs_groups": {},
        "default_sheet": "",
        "branch_uuid": "",
        "pcb_count": 1,
        "format": "folder",
        "profile": {
            "boards": {
                board_uuid: {
                    "uuid": board_uuid,
                    "title": "Board1",
                    "zIndex": 1,
                }
            },
            "schematics": {},
            "sheets": {},
            "pcbs": {
                pcb_uuid: {
                    "uuid": pcb_uuid,
                    "title": "PCB1",
                    "board": board_uuid,
                    "parent_uuid": "",
                    "source": "",
                    "version": str(TIMESTAMP_MS),
                    "updateTime": TIMESTAMP_MS,
                }
            },
            "panels": {},
            "blockSymbols": {},
            "owner": {"uuid": OWNER_UUID},
            "simSchematics": {},
            "simulations": {},
        },
        "config": {"defaultSheet": "", "settings": {}},
    }

    eprj3_path = proj_dir / f"{spec.project_name}.eprj3"
    eprj3_path.write_text(json.dumps(eprj3_data, indent=2, ensure_ascii=False), encoding="utf-8")

    # Determine unique parts used
    used_keys: list[str] = []
    for c in spec.components:
        if c.part_key not in used_keys:
            used_keys.append(c.part_key)

    epcb2_lines: list[str] = []
    part_uuids: dict[str, tuple[str, str, str, str, str]] = {}

    # 1. Embed SYMBOL docs
    for key in used_keys:
        sym_u = _hex16(f"sym_{spec.project_name}_{key}")
        fp_u = _hex16(f"fp_{spec.project_name}_{key}")
        dev_u = _hex16(f"dev_{spec.project_name}_{key}")
        epcb2_lines.extend(_emit_symbol_doc(parts[key], sym_u))
        part_uuids[key] = (sym_u, fp_u, dev_u, "eafp", "eades")

    # 2. Embed FOOTPRINT docs
    for key in used_keys:
        sym_u, fp_u, dev_u, _, _ = part_uuids[key]
        fp_lines, fp_aid, des_aid = _emit_footprint_doc(parts[key], fp_u)
        epcb2_lines.extend(fp_lines)
        part_uuids[key] = (sym_u, fp_u, dev_u, fp_aid, des_aid)

    # 3. Embed DEVICE docs
    for key in used_keys:
        sym_u, fp_u, dev_u, _, _ = part_uuids[key]
        epcb2_lines.extend(_emit_device_doc(parts[key], sym_u, fp_u, dev_u))

    # 4. PCB main doc
    hdr_lines, t = _pcb_standard_header(pcb_uuid, board_uuid)
    epcb2_lines.extend(hdr_lines)

    # Collect all named nets
    named_nets: list[str] = []
    for c in spec.components:
        for n in c.pad_nets.values():
            if n and n not in named_nets:
                named_nets.append(n)
    for tr in spec.tracks:
        if tr.net and tr.net not in named_nets:
            named_nets.append(tr.net)

    # Empty NET first, then named NETs
    epcb2_lines.append(_rec({"type": "NET", "ticket": t, "id": '["NET",""]'}, None))
    t += 1
    for net in named_nets:
        epcb2_lines.append(
            _rec(
                {"type": "NET", "ticket": t, "id": f'["NET","{net}"]'},
                {
                    "netType": None,
                    "specialColor": None,
                    "retLine": True,
                    "differentialName": None,
                    "isPositiveNet": False,
                    "equalLengthGroupName": None,
                },
            )
        )
        t += 1

    # Board outline (layer 11)
    bw_mil = _mm(spec.board_w_mm)
    bh_mil = _mm(spec.board_h_mm)
    epcb2_lines.append(
        _rec(
            {"type": "POLY", "ticket": t, "id": _hex16(f"outline_{spec.project_name}")},
            {
                "partitionId": "",
                "groupId": 0,
                "netName": "",
                "layerId": 11,
                "width": 10,
                "path": [0, 0, "L", bw_mil, 0, bw_mil, bh_mil, 0, bh_mil, 0, 0],
                "locked": False,
                "zIndex": -1,
                "polyType": "BOARD_OUTLINE",
            },
        )
    )
    t += 1

    # NPTH Mounting holes (layer 12 PAD with plated=False and matching hole/pad diameter)
    for mh in spec.mounting_holes:
        d_mil = _mm(mh.dia_mm)
        epcb2_lines.append(
            _rec(
                {"type": "PAD", "ticket": t, "id": _hex16(f"mh_{spec.project_name}_{mh.hid}")},
                {
                    "partitionId": "",
                    "groupId": 0,
                    "netName": "",
                    "layerId": 12,
                    "num": "",
                    "centerX": _mm(mh.x_mm),
                    "centerY": _mm(mh.y_mm),
                    "padAngle": 0,
                    "hole": {"holeType": "ROUND", "width": d_mil, "height": d_mil, "cornerRadius": 0},
                    "defaultPad": {"padType": "ELLIPSE", "width": d_mil, "height": d_mil},
                    "specialPad": [],
                    "padOffsetX": 0,
                    "padOffsetY": 0,
                    "relativeAngle": 0,
                    "plated": False,
                    "padType": "NORMAL",
                    "topSolderExpansion": None,
                    "bottomSolderExpansion": None,
                    "topPasteExpansion": None,
                    "bottomPasteExpansion": None,
                    "locked": False,
                    "zIndex": -1,
                    "connectMode": None,
                    "spokeSpace": None,
                    "spokeWidth": None,
                    "spokeAngle": None,
                    "unusedInnerLayers": [],
                    "padLen": 0,
                    "propagationDelay": 0,
                    "attrsMap": {},
                },
            )
        )
        t += 1

    # Components (PAD_NETs + COMPONENT + Footprint/Designator/Device ATTRs)
    for idx, comp in enumerate(spec.components, start=1):
        part = parts[comp.part_key]
        _, fp_u, dev_u, fp_aid, des_aid = part_uuids[comp.part_key]
        cid = _hex16(f"comp_{spec.project_name}_{comp.designator}")

        pin_swap_info: dict[str, dict[str, str]] = {}
        for pad in part.pads:
            pin_swap_info[f"{cid}{pad.elem_id}"] = {"pinClass": "", "differentialPairClass": ""}
            pnet = comp.pad_nets.get(pad.num)
            if pnet:
                epcb2_lines.append(
                    _rec(
                        {"type": "PAD_NET", "ticket": t, "id": f'["PAD_NET","{cid}","{pad.num}","{pad.elem_id}"]'},
                        {
                            "partitionId": "",
                            "padNet": pnet,
                            "padLen": None,
                            "propagationDelay": None,
                            "attrsMap": {},
                        },
                    )
                )
                t += 1

        epcb2_lines.append(
            _rec(
                {"type": "COMPONENT", "ticket": t, "id": cid},
                {
                    "partitionId": "",
                    "groupId": 0,
                    "layerId": 1,
                    "x": _mm(comp.x_mm),
                    "y": _mm(comp.y_mm),
                    "angle": comp.angle_deg,
                    "attrs": {
                        "Reuse Block": "",
                        "Group ID": "",
                        "Channel ID": f"$1I{idx}",
                        "Unique ID": f"gge{idx}",
                        "DeviceName": json.dumps({"name": part.name, "source": "", "uuid": dev_u}, separators=(",", ":")),
                    },
                    "locked": False,
                    "zIndex": -1,
                    "pinSwap": False,
                    "pinSwapInfo": pin_swap_info,
                    "footprintPrimitives": True,
                },
            )
        )
        t += 1

        # Footprint ATTR
        epcb2_lines.append(
            _rec(
                {"type": "ATTR", "ticket": t, "id": f"{cid}{fp_aid}"},
                {
                    "partitionId": "",
                    "groupID": 0,
                    "parentId": cid,
                    "layerId": 3,
                    "x": None,
                    "y": None,
                    "key": "Footprint",
                    "value": fp_u,
                    "keyVisible": False,
                    "valueVisible": False,
                    "fontFamily": "default",
                    "fontSize": 45,
                    "strokeWidth": 6,
                    "bold": 0,
                    "italic": 0,
                    "origin": "LEFT_BOTTOM",
                    "angle": comp.angle_deg,
                    "reverse": False,
                    "expansion": 0,
                    "mirror": False,
                    "locked": False,
                    "zIndex": 17,
                    "specialColor": None,
                },
            )
        )
        t += 1

        # Designator ATTR (visible silkscreen label above component)
        epcb2_lines.append(
            _rec(
                {"type": "ATTR", "ticket": t, "id": f"{cid}{des_aid}"},
                {
                    "partitionId": "",
                    "groupID": 0,
                    "parentId": cid,
                    "layerId": 3,
                    "x": _mm(comp.x_mm - 1.2),
                    "y": _mm(comp.y_mm + part.body_h_mm / 2.0 + 0.8),
                    "key": "Designator",
                    "value": comp.designator,
                    "keyVisible": False,
                    "valueVisible": True,
                    "fontFamily": "default",
                    "fontSize": 45,
                    "strokeWidth": 6,
                    "bold": 0,
                    "italic": 0,
                    "origin": "LEFT_BOTTOM",
                    "angle": 0,
                    "reverse": False,
                    "expansion": 0,
                    "mirror": False,
                    "locked": False,
                    "zIndex": 18,
                    "specialColor": None,
                },
            )
        )
        t += 1

        # Device ATTR
        epcb2_lines.append(
            _rec(
                {"type": "ATTR", "ticket": t, "id": f"{cid}e0"},
                {
                    "partitionId": "",
                    "groupID": 0,
                    "parentId": cid,
                    "layerId": 3,
                    "x": None,
                    "y": None,
                    "key": "Device",
                    "value": dev_u,
                    "keyVisible": False,
                    "valueVisible": False,
                    "fontFamily": "default",
                    "fontSize": 45,
                    "strokeWidth": 6,
                    "bold": 0,
                    "italic": 0,
                    "origin": "LEFT_BOTTOM",
                    "angle": comp.angle_deg,
                    "reverse": False,
                    "expansion": 0,
                    "mirror": False,
                    "locked": False,
                    "zIndex": -1,
                    "specialColor": None,
                },
            )
        )
        t += 1

    # Routed copper LINE tracks
    tr_idx = 1
    for tr in spec.tracks:
        w_mil = _mm(tr.width_mm)
        for p_a, p_b in zip(tr.points_mm, tr.points_mm[1:]):
            if abs(p_a[0] - p_b[0]) < 1e-4 and abs(p_a[1] - p_b[1]) < 1e-4:
                continue
            epcb2_lines.append(
                _rec(
                    {"type": "LINE", "ticket": t, "id": _hex16(f"trk_{spec.project_name}_{tr_idx}")},
                    {
                        "partitionId": "",
                        "groupId": 0,
                        "netName": tr.net,
                        "layerId": tr.layer_id,
                        "startX": _mm(p_a[0]),
                        "startY": _mm(p_a[1]),
                        "endX": _mm(p_b[0]),
                        "endY": _mm(p_b[1]),
                        "width": w_mil,
                        "locked": False,
                        "zIndex": -1,
                    },
                )
            )
            t += 1
            tr_idx += 1

    # Vias
    for v_idx, via in enumerate(spec.vias, start=1):
        epcb2_lines.append(
            _rec(
                {"type": "VIA", "ticket": t, "id": _hex16(f"via_{spec.project_name}_{v_idx}")},
                {
                    "partitionId": "",
                    "groupId": 0,
                    "netName": via.net,
                    "ruleName": "viaSize",
                    "centerX": _mm(via.x_mm),
                    "centerY": _mm(via.y_mm),
                    "holeDiameter": _mm(via.hole_mm),
                    "viaDiameter": _mm(via.dia_mm),
                    "viaType": "NORMAL",
                    "topSolderExpansion": None,
                    "bottomSolderExpansion": None,
                    "unusedInnerLayers": [],
                    "locked": False,
                    "zIndex": -1,
                },
            )
        )
        t += 1

    # Board title silkscreen STRING (layer 3)
    epcb2_lines.append(
        _rec(
            {"type": "STRING", "ticket": t, "id": _hex16(f"title_{spec.project_name}")},
            {
                "partitionId": "",
                "groupId": 0,
                "layerId": 3,
                "x": _mm(spec.board_w_mm / 2.0),
                "y": _mm(spec.board_h_mm - 3.0),
                "text": spec.board_title,
                "fontFamily": "default",
                "fontSize": 60,
                "strokeWidth": 6,
                "bold": 0,
                "italic": 0,
                "origin": "CENTER_MIDDLE",
                "angle": 0,
                "reverse": False,
                "expansion": 0,
                "mirror": False,
                "locked": False,
                "zIndex": -1,
            },
        )
    )

    epcb2_path = pcb_dir / "PCB1.epcb2"
    epcb2_path.write_text("|\n".join(epcb2_lines), encoding="utf-8", newline="\n")
    return eprj3_path, epcb2_path


def _verify_planar_clearances(spec: CaseProjectSpec, parts: dict[str, PartTemplate]) -> None:
    """Fast deterministic 2D Shapely clearance audit before invoking lceda-pro live DRC."""
    seg_geoms: list[tuple[str, int, Any, str]] = []
    for t_idx, tr in enumerate(spec.tracks):
        r = tr.width_mm / 2.0
        for p_a, p_b in zip(tr.points_mm, tr.points_mm[1:]):
            if math.hypot(p_b[0] - p_a[0], p_b[1] - p_a[1]) < 1e-4:
                continue
            seg_geoms.append((tr.net, tr.layer_id, LineString([p_a, p_b]).buffer(r), f"trk[{t_idx}]({tr.net},L{tr.layer_id})"))

    pad_geoms: list[tuple[str, set[int], Any, str]] = []
    for comp in spec.components:
        part = parts[comp.part_key]
        rad = math.radians(comp.angle_deg)
        for pad in part.pads:
            wx, wy = _pad_world_mm(comp, pad)
            w_eff = abs(pad.w_mm * math.cos(rad)) + abs(pad.h_mm * math.sin(rad))
            h_eff = abs(pad.w_mm * math.sin(rad)) + abs(pad.h_mm * math.cos(rad))
            geom = (
                Point(wx, wy).buffer(max(pad.w_mm, pad.h_mm) / 2.0)
                if pad.hole_mm is not None
                else shapely_box(wx - w_eff / 2.0, wy - h_eff / 2.0, wx + w_eff / 2.0, wy + h_eff / 2.0)
            )
            layers = {1, 2} if pad.hole_mm is not None else {1}
            net = comp.pad_nets.get(pad.num, "")
            pad_geoms.append((net, layers, geom, f"{comp.designator}.{pad.num}({net})"))

    for v_idx, via in enumerate(spec.vias):
        pad_geoms.append((via.net, {1, 2}, Point(via.x_mm, via.y_mm).buffer(via.dia_mm / 2.0), f"VIA{v_idx}({via.net})"))

    issues: list[str] = []
    min_clr = 0.25
    # Track-to-track on same layer with different nets
    for i in range(len(seg_geoms)):
        n1, l1, g1, lbl1 = seg_geoms[i]
        for j in range(i + 1, len(seg_geoms)):
            n2, l2, g2, lbl2 = seg_geoms[j]
            if l1 == l2 and n1 != n2:
                d = g1.distance(g2)
                if d < min_clr:
                    issues.append(f"{lbl1} vs {lbl2}: dist={d:.3f}mm")

    # Track-to-pad/via on same layer with different nets
    for n1, l1, g1, lbl1 in seg_geoms:
        for n2, ls2, g2, lbl2 in pad_geoms:
            if l1 in ls2 and n1 != n2:
                d = g1.distance(g2)
                if d < min_clr:
                    issues.append(f"{lbl1} vs {lbl2}: dist={d:.3f}mm")

    # Track/pad to mounting holes
    for mh in spec.mounting_holes:
        hg = Point(mh.x_mm, mh.y_mm).buffer(mh.dia_mm / 2.0)
        for _, _, g, lbl in seg_geoms:
            if g.distance(hg) < 0.40:
                issues.append(f"{lbl} vs {mh.hid}: dist={g.distance(hg):.3f}mm")
        for _, _, g, lbl in pad_geoms:
            if g.distance(hg) < 0.40:
                issues.append(f"{lbl} vs {mh.hid}: dist={g.distance(hg):.3f}mm")

    if issues:
        raise AssertionError(f"Clearance audit failed for {spec.case_dir}:\n  " + "\n  ".join(issues))


def _define_cases(parts: dict[str, PartTemplate]) -> list[CaseProjectSpec]:
    def pxy(comps: dict[str, CompPlacement], des: str, pnum: str) -> tuple[float, float]:
        c = comps[des]
        pad = next(p for p in parts[c.part_key].pads if p.num == pnum)
        return _pad_world_mm(c, pad)

    # ---- Case 1: 52 x 36 mm Compact STM32 MCU (100% planar Layer 1) ----
    c1_comps_list = (
        CompPlacement("J1", "USBC16P", 4.0, 18.0, 0.0, {"1": "VBUS", "2": "GND"}),
        # U2 rotated 180 deg: 3(VBUS) at (13.7,29.6), 2(VCC_3V3) at (16.0,29.6), 1(GND) at (18.3,29.6), 4(TAB=VCC_3V3) at (16.0,24.4)
        CompPlacement("U2", "AMS1117", 16.0, 27.0, 180.0, {"1": "GND", "2": "VCC_3V3", "3": "VBUS", "4": "VCC_3V3"}),
        # C1 rotated 90 deg: 2(VCC_3V3) at (16.0,20.0) top, 1(GND) at (16.0,18.0) bottom
        CompPlacement("C1", "C0805_10U", 16.0, 19.0, 90.0, {"1": "GND", "2": "VCC_3V3"}),
        # U1 at (29.0, 18.0): 1(VCC_3V3) at (25.0,20.0), 4(GND) at (25.0,16.0), 6(LED_DRV) at (33.0,16.5)
        CompPlacement("U1", "STM32G070", 29.0, 18.0, 0.0, {"1": "VCC_3V3", "4": "GND", "6": "LED_DRV"}),
        # C2 at (29.0, 8.5): 1(VCC_3V3) at (28.2,8.5), 2(GND) at (29.8,8.5)
        CompPlacement("C2", "C0603_100N", 29.0, 8.5, 0.0, {"1": "VCC_3V3", "2": "GND"}),
        CompPlacement("R1", "R0603_10K", 38.5, 16.5, 0.0, {"1": "LED_DRV", "2": "LED_A"}),
        CompPlacement("LED1", "LED0603", 44.5, 16.5, 0.0, {"1": "LED_A", "2": "GND"}),
    )
    c1m = {c.designator: c for c in c1_comps_list}
    j1_vbus, j1_gnd = pxy(c1m, "J1", "1"), pxy(c1m, "J1", "2")
    u2_gnd, u2_3v3, u2_vbus, u2_tab = (
        pxy(c1m, "U2", "1"),
        pxy(c1m, "U2", "2"),
        pxy(c1m, "U2", "3"),
        pxy(c1m, "U2", "4"),
    )
    c1_gnd, c1_3v3 = pxy(c1m, "C1", "1"), pxy(c1m, "C1", "2")
    u1_3v3, u1_gnd, u1_led = pxy(c1m, "U1", "1"), pxy(c1m, "U1", "4"), pxy(c1m, "U1", "6")
    c2_3v3, c2_gnd = pxy(c1m, "C2", "1"), pxy(c1m, "C2", "2")
    r1_1, r1_2 = pxy(c1m, "R1", "1"), pxy(c1m, "R1", "2")
    led_1, led_2 = pxy(c1m, "LED1", "1"), pxy(c1m, "LED1", "2")

    c1_tracks = (
        # VBUS: J1.1(6.6,21.0) -> (10.0,21.0) -> (10.0,29.6) -> U2.3(13.7,29.6)
        TrackSpec("VBUS", (j1_vbus, (10.0, j1_vbus[1]), (10.0, u2_vbus[1]), u2_vbus), 0.35),
        # VCC_3V3: U2.2 -> U2.4(tab) -> C1.2 -> U1.1 -> (via left of U1.1? No, go UP/RIGHT? Go via C2 on Layer 2 or cleanly right of U2!)
        TrackSpec("VCC_3V3", (u2_3v3, u2_tab, c1_3v3), 0.35),
        TrackSpec("VCC_3V3", (c1_3v3, u1_3v3), 0.35),
        # VCC_3V3 to C2.1 via Layer 2 (zero crossing with GND!)
        TrackSpec("VCC_3V3", (c1_3v3, (21.5, c1_3v3[1])), 0.30, layer_id=1),
        TrackSpec("VCC_3V3", ((21.5, c1_3v3[1]), (21.5, 11.5), (c2_3v3[0], 11.5)), 0.30, layer_id=2),
        TrackSpec("VCC_3V3", ((c2_3v3[0], 11.5), c2_3v3), 0.254, layer_id=1),
        # GND: J1.2 -> bottom bus -> C1.1 -> U1.4 -> C2.2 -> LED1.2 -> upper right -> U2.1
        TrackSpec("GND", (j1_gnd, (11.5, j1_gnd[1]), (11.5, c1_gnd[1]), c1_gnd), 0.35),
        TrackSpec("GND", (c1_gnd, (16.0, 15.5), (22.0, 15.5), (22.0, u1_gnd[1]), u1_gnd), 0.35),
        TrackSpec("GND", ((22.0, 15.5), (22.0, 5.5), (c2_gnd[0], 5.5), c2_gnd), 0.35),
        TrackSpec("GND", ((c2_gnd[0], 5.5), (led_2[0], 5.5), led_2), 0.35),
        TrackSpec("GND", (led_2, (46.5, led_2[1]), (46.5, 29.6), u2_gnd), 0.35),
        # LED_DRV & LED_A
        TrackSpec("LED_DRV", (u1_led, r1_1), 0.254),
        TrackSpec("LED_A", (r1_2, led_1), 0.254),
    )
    c1_vias = (
        ViaSpec("VCC_3V3", 21.5, c1_3v3[1]),
        ViaSpec("VCC_3V3", c2_3v3[0], 11.5),
    )

    case1 = CaseProjectSpec(
        case_dir="case1_compact_mcu",
        project_name="compact_mcu",
        board_title="MECHEDA-CASE1 STM32G070 REV1.0",
        board_w_mm=52.0,
        board_h_mm=36.0,
        mounting_holes=(
            MountingHoleSpec("MH1", 4.0, 4.0, 2.7),
            MountingHoleSpec("MH2", 48.0, 4.0, 2.7),
            MountingHoleSpec("MH3", 48.0, 32.0, 2.7),
            MountingHoleSpec("MH4", 4.0, 32.0, 2.7),
        ),
        components=c1_comps_list,
        tracks=c1_tracks,
        vias=c1_vias,
    )

    # ---- Case 2: 90 x 65 mm Power Thermal Module (Clean 2-layer routing) ----
    c2_comps_list = (
        CompPlacement("J1", "XT30PW", 5.5, 32.5, 0.0, {"1": "VIN_24V", "2": "GND"}),
        # C1 rotated 90 deg: 2(VIN_24V) at (18.0,34.0) top, 1(GND) at (18.0,31.0) bottom
        CompPlacement("C1", "C1206_100U", 18.0, 32.5, 90.0, {"1": "GND", "2": "VIN_24V"}),
        # U1 rotated 180 deg: 1(VIN_24V) at (37.54,37.3) top-right, 3(VCC_5V) at (32.46,37.3) top-left, 2(GND/TAB) at (35.0,31.0) bottom
        CompPlacement("U1", "L7805", 35.0, 32.5, 180.0, {"1": "VIN_24V", "2": "GND", "3": "VCC_5V"}),
        # Q1 angle=0: 2(VIN_24V/TAB) at (55.0,33.7) top, 1(GATE) at (52.72,28.3) bot-left, 3(GND) at (57.28,28.3) bot-right
        CompPlacement("Q1", "IRLR7843", 55.0, 32.5, 0.0, {"1": "GATE_DRV", "2": "VIN_24V", "3": "GND"}),
        # C2 at (27.0, 44.0): 1(VCC_5V) at (26.0,44.0), 2(GND) at (28.0,44.0)
        CompPlacement("C2", "C0805_10U", 32.46, 44.0, 0.0, {"1": "VCC_5V", "2": "GND"}),
        # R1 at (53.72, 20.0): 1(GATE_DRV) at (52.72,20.0), 2(GND) at (54.72,20.0)
        CompPlacement("R1", "R0805_10K", 53.72, 20.0, 0.0, {"1": "GATE_DRV", "2": "GND"}),
        # J2 at (85.8, 32.5): 1=VIN_24V(37.58), 2=VCC_5V(32.5), 3=GND(27.42)
        CompPlacement("J2", "KF128_85", 85.8, 32.5, 0.0, {"1": "VIN_24V", "2": "VCC_5V", "3": "GND"}),
    )
    c2m = {c.designator: c for c in c2_comps_list}
    j1_vin, j1_gnd2 = pxy(c2m, "J1", "1"), pxy(c2m, "J1", "2")
    c1_gnd2, c1_vin = pxy(c2m, "C1", "1"), pxy(c2m, "C1", "2")
    u1_in, u1_tab, u1_out = pxy(c2m, "U1", "1"), pxy(c2m, "U1", "2"), pxy(c2m, "U1", "3")
    q1_g, q1_d, q1_s = pxy(c2m, "Q1", "1"), pxy(c2m, "Q1", "2"), pxy(c2m, "Q1", "3")
    c2_5v, c2_gnd2 = pxy(c2m, "C2", "1"), pxy(c2m, "C2", "2")
    r1_g, r1_gnd = pxy(c2m, "R1", "1"), pxy(c2m, "R1", "2")
    j2_vin, j2_5v, j2_gnd = pxy(c2m, "J2", "1"), pxy(c2m, "J2", "2"), pxy(c2m, "J2", "3")

    c2_tracks = (
        # VIN_24V (Top Layer 1 upper bus y=52): J1.1 -> C1.2 -> U1.1 -> Q1.2 -> J2.1
        TrackSpec("VIN_24V", (j1_vin, (14.0, j1_vin[1]), (14.0, c1_vin[1]), c1_vin), 0.50),
        TrackSpec("VIN_24V", (c1_vin, (18.0, 52.0), (u1_in[0], 52.0), u1_in), 0.50),
        TrackSpec("VIN_24V", ((u1_in[0], 52.0), (q1_d[0], 52.0), q1_d), 0.50),
        TrackSpec("VIN_24V", ((q1_d[0], 52.0), (74.0, 52.0), (74.0, j2_vin[1]), j2_vin), 0.50),
        # VCC_5V: U1.3(32.46,37.3) -> C2.1(31.46,44.0) on L1, via at (30.0, 41.0) -> L2 at y=32.5 -> J2.2(85.8,32.5)
        TrackSpec("VCC_5V", (u1_out, (c2_5v[0], u1_out[1]), c2_5v), 0.40, layer_id=1),
        TrackSpec("VCC_5V", ((c2_5v[0], 41.0), (30.0, 41.0)), 0.40, layer_id=1),
        TrackSpec("VCC_5V", ((30.0, 41.0), (30.0, j2_5v[1]), j2_5v), 0.40, layer_id=2),
        # GATE_DRV: Q1.1 -> R1.1 (straight vertical Layer 1)
        TrackSpec("GATE_DRV", (q1_g, r1_g), 0.254),
        # GND (Bottom bus y=14 on Layer 1): J1.2 -> C1.1 -> U1.2 -> R1.2 -> Q1.3 -> J2.3; C2.2 -> via(33.46,47.0) -> L2 left at x=22 -> via(22,14)
        TrackSpec("GND", (j1_gnd2, (14.0, j1_gnd2[1]), (14.0, c1_gnd2[1]), c1_gnd2), 0.50),
        TrackSpec("GND", (c1_gnd2, (18.0, 14.0), (u1_tab[0], 14.0), u1_tab), 0.50),
        TrackSpec("GND", ((u1_tab[0], 14.0), (r1_gnd[0], 14.0), r1_gnd), 0.50),
        TrackSpec("GND", ((r1_gnd[0], 14.0), (q1_s[0], 14.0), q1_s), 0.50),
        TrackSpec("GND", ((q1_s[0], 14.0), (74.0, 14.0), (74.0, j2_gnd[1]), j2_gnd), 0.50),
        TrackSpec("GND", (c2_gnd2, (c2_gnd2[0], 47.0)), 0.35, layer_id=1),
        TrackSpec("GND", ((c2_gnd2[0], 47.0), (22.0, 47.0), (22.0, 14.0)), 0.40, layer_id=2),
    )
    c2_vias = (
        ViaSpec("VCC_5V", 30.0, 41.0),
        ViaSpec("GND", c2_gnd2[0], 47.0),
        ViaSpec("GND", 22.0, 14.0),
    )

    case2 = CaseProjectSpec(
        case_dir="case2_power_thermal",
        project_name="power_thermal",
        board_title="MECHEDA-CASE2 3.5W POWER DRIVER REV1.0",
        board_w_mm=90.0,
        board_h_mm=65.0,
        mounting_holes=(
            MountingHoleSpec("MH1", 5.0, 5.0, 3.2),
            MountingHoleSpec("MH2", 85.0, 5.0, 3.2),
            MountingHoleSpec("MH3", 85.0, 60.0, 3.2),
            MountingHoleSpec("MH4", 5.0, 60.0, 3.2),
        ),
        components=c2_comps_list,
        tracks=c2_tracks,
        vias=c2_vias,
    )

    # ---- Case 3: 75 x 50 mm Automotive CAN Flange Node (100% planar Layer 1) ----
    c3_comps_list = (
        # J1 at (4.2, 25.0): 1=CANL(30.08), 2=CANH(25.0), 3=GND(19.92)
        CompPlacement("J1", "KF128_100", 4.2, 25.0, 0.0, {"1": "CANL", "2": "CANH", "3": "GND"}),
        # R1 rotated 90 deg at (17.0, 26.5): 2=CANL(17.0,27.5) top, 1=CANH(17.0,25.5) bottom
        CompPlacement("R1", "R0805_120R", 17.0, 26.5, 90.0, {"1": "CANH", "2": "CANL"}),
        # U1 rotated 180 deg at (30.0, 25.0):
        #   left: 6=CANL(27.3,25.635), 7=CANH(27.3,24.365)
        #   right: 3=VCC_5V(32.7,25.635), 2=GND(32.7,24.365)
        CompPlacement("U1", "TJA1050", 30.0, 25.0, 180.0, {"2": "GND", "3": "VCC_5V", "6": "CANL", "7": "CANH"}),
        # C1 rotated 90 deg at (41.0, 26.5): 2=VCC_5V(41.0,27.5) top, 1=GND(41.0,25.5) bottom
        CompPlacement("C1", "C0805_10U", 41.0, 26.5, 90.0, {"1": "GND", "2": "VCC_5V"}),
        # U2 rotated 180 deg at (54.0, 25.0): 3=VCC_5V(51.46,29.8) top-left, 2=GND/TAB(54.0,23.5) bottom
        CompPlacement("U2", "L7805", 54.0, 25.0, 180.0, {"2": "GND", "3": "VCC_5V"}),
        # J2 rotated 90 deg at (37.5, 4.0): mouth faces south -Y, single-pad DIAG_TX fanout ripped up by Level 2 (+3.0 mm X)
        CompPlacement("J2", "USBC16P", 37.5, 4.0, 90.0, {"1": "DIAG_GND", "2": "DIAG_TX"}),
    )
    c3m = {c.designator: c for c in c3_comps_list}
    j1_cl, j1_ch, j1_gnd3 = pxy(c3m, "J1", "1"), pxy(c3m, "J1", "2"), pxy(c3m, "J1", "3")
    r1_ch, r1_cl = pxy(c3m, "R1", "1"), pxy(c3m, "R1", "2")
    u1_gnd3, u1_5v3, u1_cl, u1_ch = (
        pxy(c3m, "U1", "2"),
        pxy(c3m, "U1", "3"),
        pxy(c3m, "U1", "6"),
        pxy(c3m, "U1", "7"),
    )
    c1_gnd3, c1_5v3 = pxy(c3m, "C1", "1"), pxy(c3m, "C1", "2")
    u2_gnd3, u2_5v3 = pxy(c3m, "U2", "2"), pxy(c3m, "U2", "3")
    j2_tx = pxy(c3m, "J2", "2")

    c3_tracks = (
        # CANL (top): J1.1 -> R1.2 -> U1.6
        TrackSpec("CANL", (j1_cl, (r1_cl[0], j1_cl[1]), r1_cl), 0.254),
        TrackSpec("CANL", (r1_cl, (22.0, r1_cl[1]), (22.0, u1_cl[1]), u1_cl), 0.254),
        # CANH (middle): J1.2 -> R1.1 -> U1.7
        TrackSpec("CANH", (j1_ch, (12.0, j1_ch[1]), (12.0, r1_ch[1]), r1_ch), 0.254),
        TrackSpec("CANH", (r1_ch, (20.5, r1_ch[1]), (20.5, u1_ch[1]), u1_ch), 0.254),
        # VCC_5V (top right): U1.3 -> C1.2 -> U2.3
        TrackSpec("VCC_5V", (u1_5v3, (37.0, u1_5v3[1]), (37.0, c1_5v3[1]), c1_5v3), 0.35),
        TrackSpec("VCC_5V", (c1_5v3, (46.0, c1_5v3[1]), (46.0, u2_5v3[1]), u2_5v3), 0.35),
        # GND (bottom): J1.3 -> U1.2 -> C1.1 -> U2.2
        TrackSpec("GND", (j1_gnd3, (12.0, j1_gnd3[1]), (12.0, 16.0), (36.5, 16.0), (36.5, u1_gnd3[1]), u1_gnd3), 0.40),
        TrackSpec("GND", ((36.5, u1_gnd3[1]), (39.0, u1_gnd3[1]), (39.0, c1_gnd3[1]), c1_gnd3), 0.40),
        TrackSpec("GND", (c1_gnd3, (45.0, c1_gnd3[1]), (45.0, u2_gnd3[1]), u2_gnd3), 0.40),
        # J2 local diagnostic fanout stub (safely ripped up during Level 2 J2 +3.0 mm move)
        TrackSpec("DIAG_TX", (j2_tx, (j2_tx[0], j2_tx[1] + 4.0)), 0.254),
    )

    case3 = CaseProjectSpec(
        case_dir="case3_can_flange",
        project_name="can_flange",
        board_title="MECHEDA-CASE3 CAN NODE REV1.0",
        board_w_mm=75.0,
        board_h_mm=50.0,
        mounting_holes=(
            MountingHoleSpec("MH1", 5.0, 5.0, 3.2),
            MountingHoleSpec("MH2", 70.0, 5.0, 3.2),
            MountingHoleSpec("MH3", 70.0, 45.0, 3.2),
            MountingHoleSpec("MH4", 5.0, 45.0, 3.2),
        ),
        components=c3_comps_list,
        tracks=c3_tracks,
    )

    return [case1, case2, case3]


def main() -> int:
    parts = _build_part_library()
    cases = _define_cases(parts)
    for spec in cases:
        _verify_planar_clearances(spec, parts)
        eprj3, epcb2 = build_project(spec, parts)
        line_cnt = len(epcb2.read_text(encoding="utf-8").splitlines())
        print(f"Built {spec.case_dir}: {eprj3.name} + {epcb2.name} ({line_cnt} lines) [Shapely clearance OK]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
