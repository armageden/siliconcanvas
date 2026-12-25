"""Minimal CIF import and export for layouts."""

from __future__ import annotations

import re
from pathlib import Path

from .model import LAYERS, Label, Layout, Rect
from .rules import Technology

# Legacy layer code -> semantic name used by the cif lines in .rul files.
LAYER_TO_CIF: dict[str, str] = {
    "NW": "nwell",
    "DP": "diffp",
    "DN": "diffn",
    "PO": "poly",
    "P2": "poly2",
    "CO": "contact",
    "ME": "metal",
    "VI": "via",
    "M2": "metal2",
    "V2": "via2",
    "M3": "metal3",
    "V3": "via3",
    "M4": "metal4",
    "V4": "via4",
    "M5": "metal5",
    "V5": "via5",
    "M6": "metal6",
    "PA": "passiv",
    "OP": "option",
}

CIF_TO_LAYER: dict[str, str] = {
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
}


def _cif_scale(tech: Technology) -> tuple[int, int]:
    lambda_um = tech.lambda_um
    for digits in range(1, 6):
        value = lambda_um * (10**digits)
        if abs(value - round(value)) < 1e-6:
            return digits, int(round(value))
    return 5, max(1, int(round(lambda_um * 100000)))


def _layer_token(tech: Technology, code: str) -> str:
    semantic = LAYER_TO_CIF.get(code)
    cif = tech.cif(semantic) if semantic else None
    if cif is not None:
        return cif.cif_layer
    return code


def export_cif(layout: Layout, tech: Technology) -> str:
    digits, scale = _cif_scale(tech)
    lines = [
        f"( SiliconCanvas CIF export of {layout.name} )",
        f"DS {digits} 1;",
    ]
    last_layer: str | None = None
    for rect in layout.rects:
        if rect.w <= 0 or rect.h <= 0:
            continue
        token = _layer_token(tech, rect.layer)
        if token != last_layer:
            lines.append(f"L {token};")
            last_layer = token
        x0, y0 = rect.x * scale, rect.y * scale
        x1, y1 = rect.x2 * scale, rect.y2 * scale
        lines.append(f"P 4 {x0} {y0} {x1} {y0} {x1} {y1} {x0} {y1};")
    text_semantic = tech.cif("text")
    if text_semantic is not None:
        token = text_semantic.cif_layer
        wrote_layer = False
        for label in layout.labels:
            if not label.text:
                continue
            if not wrote_layer:
                lines.append(f"L {token};")
                wrote_layer = True
            safe = label.text.replace('"', "'")
            lines.append(f'T {label.x * scale} {label.y * scale} "{safe}";')
    lines.append("E")
    return "\n".join(lines) + "\n"


def import_cif(data: bytes | str, tech: Technology, name: str = "imported") -> Layout:
    text = data.decode("latin-1") if isinstance(data, bytes) else data
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Strip CIF comments.
    text = re.sub(r"\([^)]*\)", " ", text)
    statements = [s.strip() for s in text.split(";") if s.strip()]
    layout = Layout(name=name)
    digits, unit = 1, 1.0
    lambda_um = tech.lambda_um
    layer_map: dict[str, str] = {}
    for semantic, code in CIF_TO_LAYER.items():
        cif = tech.cif(semantic)
        if cif is not None:
            layer_map[cif.cif_layer.upper()] = code
    current: str | None = None
    rects: list[Rect] = []

    for stmt in statements:
        parts = stmt.split()
        if not parts:
            continue
        op = parts[0].upper()
        if op in ("DS",):
            if len(parts) >= 3:
                digits = int(parts[1])
                unit = float(parts[2])
        elif op in ("L", "LAYER"):
            if len(parts) >= 2:
                token = parts[1].upper()
                current = (
                    layer_map.get(token) or CIF_TO_LAYER.get(parts[1].lower()) or (token if token in LAYERS else None)
                )
        elif op == "P" and current:
            if len(parts) < 6:
                continue
            count = int(parts[1])
            vals = [float(v) for v in parts[2 : 2 + 2 * count]]
            xs = vals[0::2]
            ys = vals[1::2]
            if not xs or not ys:
                continue
            rects.append(
                Rect(
                    int(round(min(xs) / max(1e-9, lambda_um * (10**digits) / unit))),
                    int(round(min(ys) / max(1e-9, lambda_um * (10**digits) / unit))),
                    max(1, int(round((max(xs) - min(xs)) / max(1e-9, lambda_um * (10**digits) / unit)))),
                    max(1, int(round((max(ys) - min(ys)) / max(1e-9, lambda_um * (10**digits) / unit)))),
                    current,
                )
            )
        elif op == "B" and current:
            if len(parts) < 5:
                continue
            w, h, x, y = (float(v) for v in parts[1:5])
            scale_um = max(1e-9, lambda_um * (10**digits) / unit)
            rects.append(
                Rect(
                    int(round(x / scale_um)),
                    int(round(y / scale_um)),
                    max(1, int(round(w / scale_um))),
                    max(1, int(round(h / scale_um))),
                    current,
                )
            )
        elif op == "T" and len(parts) >= 4:
            try:
                x = int(round(float(parts[1]) / max(1e-9, lambda_um * (10**digits) / unit)))
                y = int(round(float(parts[2]) / max(1e-9, lambda_um * (10**digits) / unit)))
            except ValueError:
                continue
            label_text = stmt.split('"')
            text_val = label_text[1] if len(label_text) >= 2 else ""
            layout.labels.append(Label(x, y, text_val))

    layout.rects = rects
    if rects:
        x0 = min([r.x for r in rects] + [r.x2 for r in rects])
        y0 = min([r.y for r in rects] + [r.y2 for r in rects])
        x1 = max([r.x for r in rects] + [r.x2 for r in rects])
        y1 = max([r.y for r in rects] + [r.y2 for r in rects])
        layout.bbox = (int(x0), int(y0), int(x1 - x0), int(y1 - y0))
    return layout


def load_cif(path: str | Path, tech: Technology) -> Layout:
    path = Path(path)
    layout = import_cif(path.read_bytes(), tech, name=path.stem)
    layout.path = path
    return layout


def save_cif(layout: Layout, tech: Technology, path: str | Path) -> None:
    Path(path).write_text(export_cif(layout, tech), encoding="latin-1", errors="replace")
