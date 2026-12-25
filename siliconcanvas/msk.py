"""Reader and writer for the legacy ASCII .MSK layout format."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from .model import Component, Label, Layout, Rect, Stimulus

_VERSION_RE = re.compile(r"^VERSION\s+(.*\S)\s*$", re.I)
_FIG_RE = re.compile(r"^FIG\s+#?\s*(.*)$", re.I)
_FFIG_RE = re.compile(r"^FFIG\s+(.*)$", re.I)
_BB_RE = re.compile(
    r"^BB\(\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*\)\s*$",
    re.I,
)
_SIMU_RE = re.compile(r"^SIMU\s*#?\s*([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)", re.I)
_REC_RE = re.compile(r"^REC\((.*)\)\s*$", re.I)
_TITLE_RE = re.compile(r"^TITLE\s+(-?\d+)\s+(-?\d+)\s*(?:#(.*))?$", re.I)
_HELP_RE = re.compile(r"^HELP(?:\s(.*))?$", re.I)
_COMP_RE = re.compile(r"^(RST|CAPA|SELF)\s+(-?\d+)\s+(-?\d+)(?:\s+#(.*))?$", re.I)


def _parse_rec(line: str) -> Rect | None:
    match = _REC_RE.match(line)
    if not match:
        return None
    parts = [p.strip() for p in match.group(1).split(",")]
    if len(parts) not in (5, 6):
        return None
    try:
        x, y, w, h = (int(p) for p in parts[:4])
        layer = parts[4].upper()
        option = int(parts[5]) if len(parts) == 6 and parts[5] != "" else None
    except ValueError:
        return None
    if not layer:
        return None
    return Rect(x, y, w, h, layer, option)


def parse_msk(data: bytes | str, path: str | Path | None = None) -> Layout:
    """Parse .MSK text. Unknown commands are kept in ``layout.extras``."""
    if isinstance(data, bytes):
        text = data.decode("latin-1")
    else:
        text = data
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    layout = Layout(path=Path(path) if path is not None else None)
    last_label: Label | None = None

    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        upper = line.upper()

        if upper.startswith("VERSION") and (m := _VERSION_RE.match(line)):
            layout.version = m.group(1).strip()
            continue
        if upper.startswith("FIG") and (m := _FIG_RE.match(line)):
            layout.fig_path = m.group(1).strip()
            continue
        if upper.startswith("FFIG") and (m := _FFIG_RE.match(line)):
            layout.ffig_path = m.group(1).strip()
            continue
        if upper.startswith("BB(") and (m := _BB_RE.match(line)):
            bounds = [int(m.group(i)) for i in range(1, 5)]
            layout.bbox = (bounds[0], bounds[1], bounds[2], bounds[3])
            continue
        if upper.startswith("SIMU"):
            m = _SIMU_RE.match(line)
            if m:
                layout.simu_ns = float(m.group(1))
                continue
        if upper.startswith("REC("):
            rect = _parse_rec(line)
            if rect is not None:
                layout.rects.append(rect)
            else:
                layout.extras.append(line)
            continue
        if upper.startswith("TITLE"):
            m = _TITLE_RE.match(line)
            if m:
                label = Label(
                    int(m.group(1)),
                    int(m.group(2)),
                    (m.group(3) or "").strip(),
                )
                layout.labels.append(label)
                last_label = label
                continue
        if upper.startswith("HELP"):
            m = _HELP_RE.match(line)
            if m:
                layout.help_lines.append((m.group(1) or "").strip())
                continue
        if line.startswith("$"):
            body = line[1:]
            parts = body.split()
            if not parts:
                layout.extras.append(line)
                continue
            kind = parts[0]
            args = tuple(parts[1:])
            if last_label is not None and last_label.stimulus is None:
                last_label.stimulus = Stimulus(kind, args)
            else:
                layout.extras.append(line)
            continue
        m = _COMP_RE.match(line)
        if m:
            layout.components.append(
                Component(m.group(1).upper(), int(m.group(2)), int(m.group(3)), (m.group(4) or "").strip())
            )
            continue

        layout.extras.append(line)

    return layout


def load_msk(path: str | Path) -> Layout:
    path = Path(path)
    layout = parse_msk(path.read_bytes(), path)
    layout.path = path
    layout.name = path.stem
    return layout


def _fmt_num(value: float, digits: int = 2) -> str:
    text = f"{value:.{digits}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _default_bbox(layout: Layout) -> tuple[int, int, int, int] | None:
    if layout.bbox is not None:
        return layout.bbox
    bounds = layout.geometry_bounds()
    if bounds is None:
        return None
    x0, y0, x1, y1 = bounds
    return x0, y0, x1 - x0, y1 - y0


def dumps_msk(layout: Layout, path: str | Path | None = None) -> str:
    lines: list[str] = []
    version = layout.version.strip() if layout.version else datetime.now().strftime("%d/%m/%y %H:%M:%S")
    lines.append(f"VERSION {version}")

    fallback_path = str(path) if path is not None else (str(layout.path) if layout.path else "")
    fig_path = layout.fig_path or fallback_path
    ffig_path = layout.ffig_path or fig_path
    if fig_path:
        lines.append(f"FIG #{fig_path}")
    bbox = _default_bbox(layout)
    if bbox is not None:
        lines.append(f"BB({bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]})")
    lines.append(f"SIMU #{layout.simu_ns:.2f}")

    for rect in layout.rects:
        lines.append(rect.ms_command())
    for comp in layout.components:
        lines.append(comp.to_line())
    for help_line in layout.help_lines:
        lines.append(f"HELP {help_line}".rstrip())
    for label in layout.labels:
        lines.append(f"TITLE {label.x} {label.y}  #{label.text}")
        if label.stimulus is not None:
            lines.append(label.stimulus.to_line())
    lines.extend(layout.extras)
    if ffig_path:
        lines.append(f"FFIG {ffig_path}")
    return "\n".join(lines) + "\n"


def save_msk(layout: Layout, path: str | Path) -> None:
    path = Path(path)
    path.write_bytes(dumps_msk(layout, path).encode("latin-1", "replace"))
