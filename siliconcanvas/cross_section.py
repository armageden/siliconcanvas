"""Process cross-section data derived from a layout and its .rul technology.

The legacy rule files describe layer thickness (``th*``) and elevation
(``he*``) in micrometers. This module maps those values onto layout rectangles
so the GUI and CLI can draw a vertical cut through the layout.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .model import Layout, Rect
from .rules import Technology

# layer -> (thickness key, elevation key, default thickness um, default elevation um)
LAYER_STACK: dict[str, tuple[str, str, float, float]] = {
    "DN": ("thdn", "", 0.4, -0.4),
    "DP": ("thdp", "", 0.4, -0.4),
    "NW": ("thnw", "", 1.0, -1.0),
    "PO": ("thpoly", "hepoly", 0.20, 0.01),
    "P2": ("thp2", "hep2", 0.2, 0.22),
    "LI": ("", "", 0.1, 0.3),
    "CO": ("thco", "heco", 0.5, 0.5),
    "ME": ("thme", "heme", 0.5, 1.2),
    "VI": ("thme", "heme", 0.5, 1.7),
    "M2": ("thm2", "hem2", 0.5, 2.2),
    "V2": ("thm2", "hem2", 0.5, 2.7),
    "M3": ("thm3", "hem3", 0.5, 3.2),
    "V3": ("thm3", "hem3", 0.5, 3.7),
    "M4": ("thm4", "hem4", 0.5, 4.2),
    "V4": ("thm4", "hem4", 0.5, 4.7),
    "M5": ("thm5", "hem5", 0.7, 5.4),
    "V5": ("thm5", "hem5", 0.7, 6.1),
    "M6": ("thm6", "hem6", 0.7, 6.6),
    "PA": ("thpass", "hepass", 0.5, 7.8),
}

# Draw order from substrate upwards.
STACK_ORDER: tuple[str, ...] = (
    "NW",
    "DN",
    "DP",
    "PO",
    "P2",
    "LI",
    "CO",
    "ME",
    "VI",
    "M2",
    "V2",
    "M3",
    "V3",
    "M4",
    "V4",
    "M5",
    "V5",
    "M6",
    "PA",
)


@dataclass
class SectionSegment:
    layer: str
    x0: float
    x1: float
    elevation: float
    thickness: float
    rect: Rect

    @property
    def top(self) -> float:
        return self.elevation + self.thickness

    def to_dict(self) -> dict:
        return {
            "layer": self.layer,
            "x0": self.x0,
            "x1": self.x1,
            "elevation_um": round(self.elevation, 4),
            "thickness_um": round(self.thickness, 4),
            "rect": [self.rect.x, self.rect.y, self.rect.w, self.rect.h],
        }


@dataclass
class CrossSection:
    axis: str
    position: float
    segments: list[SectionSegment] = field(default_factory=list)
    x_min: float = 0.0
    x_max: float = 1.0
    height_um: float = 8.0

    def to_dict(self) -> dict:
        return {
            "axis": self.axis,
            "position": self.position,
            "x_min": self.x_min,
            "x_max": self.x_max,
            "height_um": self.height_um,
            "segments": [s.to_dict() for s in self.segments],
        }


def layer_z(tech: Technology, layer: str) -> tuple[float, float]:
    """Return (elevation_um, thickness_um) for a layer from technology data."""
    code = layer.upper()
    th_key, he_key, th_def, he_def = LAYER_STACK.get(code, ("", "", 0.2, 0.0))
    thickness = tech.number(th_key, th_def) if th_key else th_def
    elevation = tech.number(he_key, he_def) if he_key else he_def
    return elevation, max(thickness, 0.01)


def cross_section(
    layout: Layout,
    tech: Technology,
    axis: str = "y",
    position: float | None = None,
) -> CrossSection:
    """Cut the layout at ``position`` (lambda) along ``y`` (horizontal cut) or ``x``."""
    lam = tech.lambda_um
    axis = axis.lower()
    if axis not in ("x", "y"):
        raise ValueError("axis must be 'x' or 'y'")
    bounds = layout.geometry_bounds()
    if bounds is None:
        return CrossSection(axis, 0.0 if position is None else position)
    x0, y0, x1, y1 = bounds
    if position is None:
        position = (y0 + y1) / 2.0 if axis == "y" else (x0 + x1) / 2.0
    segments: list[SectionSegment] = []
    for rect in layout.rects:
        if axis == "y":
            # Horizontal cut at y=position: keep rects spanning that y.
            if not (rect.y <= position < rect.y2 or (position == rect.y and rect.h > 0)):
                continue
            span0, span1 = rect.x, rect.x2
        else:
            # Vertical cut at x=position: keep rects spanning that x.
            if not (rect.x <= position < rect.x2 or (position == rect.x and rect.w > 0)):
                continue
            span0, span1 = rect.y, rect.y2
        elev, thick = layer_z(tech, rect.layer)
        segments.append(
            SectionSegment(
                layer=rect.layer,
                x0=span0 * lam,
                x1=span1 * lam,
                elevation=elev,
                thickness=thick,
                rect=rect,
            )
        )
    if axis == "y":
        span_min, span_max = x0 * lam, x1 * lam
    else:
        span_min, span_max = y0 * lam, y1 * lam
    height = max((s.top for s in segments), default=8.0) + 0.6
    segments.sort(key=lambda s: (s.elevation, STACK_ORDER.index(s.layer) if s.layer in STACK_ORDER else 99))
    return CrossSection(
        axis=axis,
        position=float(position),
        segments=segments,
        x_min=span_min,
        x_max=max(span_max, span_min + lam),
        height_um=height,
    )


def layer_legend(tech: Technology) -> list[dict]:
    """Return the layer stack with thickness, elevation, and technology color."""
    from .model import layer_info

    out = []
    for code in STACK_ORDER:
        elev, thick = layer_z(tech, code)
        info = layer_info(code)
        out.append(
            {
                "layer": code,
                "name": info.name,
                "color": info.color,
                "elevation_um": round(elev, 4),
                "thickness_um": round(thick, 4),
            }
        )
    return out
