"""GDSII stream export for SiliconCanvas layouts.

Writes a minimal but valid GDSII library: one structure per layout, boundary
elements for rectangles and text elements for labels. Layer numbers come from
the ``gds`` column of the ``cif`` mapping lines in the active ``.rul`` file.
"""

from __future__ import annotations

import struct
from datetime import datetime
from pathlib import Path

from .model import Layout
from .rules import Technology

# semantic name -> layout layer code (same mapping CIF import uses)
_SEMANTIC_TO_LAYER = {
    "nwell": "NW",
    "diffp": "DP",
    "diffn": "DN",
    "aarea": "DN",
    "poly": "PO",
    "poly2": "P2",
    "contact": "CO",
    "metal": "ME",
    "via": "VI",
    "metal2": "M2",
    "via2": "V2",
    "metal3": "M3",
    "via3": "V3",
    "metal4": "M4",
    "via4": "V4",
    "metal5": "M5",
    "via5": "V5",
    "metal6": "M6",
    "passiv": "PA",
    "option": "OP",
    "text": "TEXT",
}

# Fallback layer numbers when the rule file has no GDS mapping.
_DEFAULT_GDS_LAYERS: dict[str, int] = {
    "NW": 1, "DN": 16, "DP": 17, "PO": 13, "P2": 14, "CO": 19,
    "ME": 23, "VI": 25, "M2": 27, "V2": 32, "M3": 24, "V3": 35,
    "M4": 36, "V4": 52, "M5": 53, "V5": 54, "M6": 55, "PA": 31,
    "LI": 18, "OP": 60, "TEXT": 56,
}


def _real8(value: float) -> bytes:
    """Encode a float as the GDSII 8-byte excess-64 base-16 real."""
    if value == 0:
        return b"\x00" * 8
    sign = 0x80 if value < 0 else 0
    value = abs(value)
    exp = 0
    while value >= 1.0:
        value /= 16.0
        exp += 1
    while value < 1.0 / 16.0:
        value *= 16.0
        exp -= 1
    mantissa = int(value * (1 << 56) + 0.5)
    return bytes([sign | (exp + 64)]) + mantissa.to_bytes(7, "big")


def _record(rec_type: int, data_type: int, data: bytes = b"") -> bytes:
    return struct.pack(">HBB", 4 + len(data), rec_type, data_type) + data


def _int2(value: int) -> bytes:
    return struct.pack(">h", int(value))


def _int4(value: int) -> bytes:
    return struct.pack(">i", int(value))


def _string(text: str) -> bytes:
    raw = text.encode("ascii", "replace")
    if len(raw) % 2:
        raw += b"\x00"
    return raw


def gds_layer_numbers(tech: Technology) -> dict[str, int]:
    """Return a layer-code -> GDSII layer number map from a technology."""
    mapping = dict(_DEFAULT_GDS_LAYERS)
    # Prefer the explicit diffn/diffp mappings over the generic active-area
    # mapping; both map to DN in the CIF importer, but GDS keeps them separate.
    order = list(_SEMANTIC_TO_LAYER)
    if "aarea" in order:
        order.remove("aarea")
        order.insert(0, "aarea")
    for semantic in order:
        code = _SEMANTIC_TO_LAYER[semantic]
        cif = tech.cif(semantic)
        if cif is None:
            continue
        try:
            mapping[code] = int(float(cif.gds_layer))
        except (ValueError, TypeError):
            continue
    return mapping


def export_gds(layout: Layout, tech: Technology, name: str | None = None,
                dbu_per_um: int = 1000) -> bytes:
    """Serialize ``layout`` as a GDSII stream and return the bytes."""
    lam_um = tech.lambda_um
    units_per_lambda = max(1, int(round(lam_um * dbu_per_um)))
    layer_map = gds_layer_numbers(tech)
    now = datetime.now()
    stamp = [
        now.year, now.month, now.day, now.hour, now.minute, now.second
    ] * 2

    chunks: list[bytes] = []
    chunks.append(_record(0x00, 0x02, _int2(600)))            # HEADER
    chunks.append(_record(0x01, 0x02, b"".join(_int2(v) for v in stamp)))  # BGNLIB
    chunks.append(_record(0x02, 0x06, _string(f"SiliconCanvas {name or layout.name}")))  # LIBNAME
    chunks.append(_record(0x03, 0x05, _real8(dbu_per_um * 1e-6)))       # UNITS (user unit)
    chunks.append(_record(0x03, 0x05, _real8(dbu_per_um * 1e-9)))       # UNITS (db unit, meters)
    chunks.append(_record(0x05, 0x02, b"".join(_int2(v) for v in stamp)))  # BGNSTR
    chunks.append(_record(0x06, 0x06, _string((name or layout.name)[:32] or "layout")))  # STRNAME

    for rect in layout.rects:
        if rect.w <= 0 or rect.h <= 0:
            continue
        layer = layer_map.get(rect.layer, 0)
        x0 = rect.x * units_per_lambda
        y0 = rect.y * units_per_lambda
        x1 = rect.x2 * units_per_lambda
        y1 = rect.y2 * units_per_lambda
        chunks.append(_record(0x08, 0x00))                   # BOUNDARY
        chunks.append(_record(0x0D, 0x02, _int2(layer)))      # LAYER
        chunks.append(_record(0x0E, 0x02, _int2(0)))          # DATATYPE
        xy = [x0, y0, x1, y0, x1, y1, x0, y1, x0, y0]
        chunks.append(_record(0x10, 0x03, b"".join(_int4(v) for v in xy)))  # XY
        chunks.append(_record(0x11, 0x00))                    # ENDEL

    text_layer = layer_map.get("TEXT", 56)
    for label in layout.labels:
        if not label.text:
            continue
        chunks.append(_record(0x0C, 0x00))                   # TEXT
        chunks.append(_record(0x0D, 0x02, _int2(text_layer)))  # LAYER
        chunks.append(_record(0x16, 0x02, _int2(0)))          # TEXTTYPE
        chunks.append(_record(0x17, 0x01, b"\x05"))           # PRESENTATION
        chunks.append(_record(0x1B, 0x05, _real8(0.1)))
        chunks.append(_record(0x10, 0x03, _int4(label.x * units_per_lambda) + _int4(label.y * units_per_lambda)))
        chunks.append(_record(0x19, 0x06, _string(label.text)))
        chunks.append(_record(0x11, 0x00))

    chunks.append(_record(0x07, 0x00))                        # ENDSTR
    chunks.append(_record(0x04, 0x00))                        # ENDLIB
    return b"".join(chunks)


def save_gds(layout: Layout, tech: Technology, path: str | Path, name: str | None = None) -> None:
    path = Path(path)
    path.write_bytes(export_gds(layout, tech, name=name or path.stem))


def read_gds_layers(data: bytes) -> list[dict]:
    """Minimal GDSII reader used by tests: returns boundary/text records."""
    pos = 0
    items: list[dict] = []
    current: dict = {}
    while pos + 4 <= len(data):
        length, rec, dtype = struct.unpack_from(">HBB", data, pos)
        if length < 4:
            break
        payload = data[pos + 4:pos + length]
        pos += length
        if rec == 0x08:  # BOUNDARY
            current = {"type": "boundary"}
        elif rec == 0x0C:
            current = {"type": "text"}
        elif rec == 0x0D:
            current["layer"] = struct.unpack_from(">h", payload, 0)[0]
        elif rec == 0x10:
            vals = [struct.unpack_from(">i", payload, i)[0] for i in range(0, len(payload), 4)]
            current["xy"] = list(zip(vals[0::2], vals[1::2]))
        elif rec == 0x19:
            current["text"] = payload.rstrip(b"\x00").decode("ascii", "replace")
        elif rec == 0x11:  # ENDEL
            if current:
                items.append(current)
            current = {}
    return items
