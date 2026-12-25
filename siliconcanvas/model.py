"""Core layout model shared by the editor, CLI, DRC, extraction, and simulation."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class LayerDef:
    code: str
    name: str
    color: str
    category: str
    z: int


# Codes and ordering follow the legacy .MSK layer set.
LAYER_DEFS: tuple[LayerDef, ...] = (
    LayerDef("NW", "N Well", "#d8b56a", "well", 0),
    LayerDef("DN", "N+ Diffusion", "#45a049", "diffusion", 1),
    LayerDef("DP", "P+ Diffusion", "#b87333", "diffusion", 1),
    LayerDef("OP", "Option", "#9e9e9e", "option", 1),
    LayerDef("PO", "Polysilicon", "#e53935", "poly", 2),
    LayerDef("P2", "Polysilicon 2", "#ad1457", "poly", 2),
    LayerDef("LI", "Local Interconnect", "#6d4c41", "metal", 3),
    LayerDef("CO", "Contact", "#212121", "contact", 4),
    LayerDef("ME", "Metal 1", "#1e88e5", "metal", 5),
    LayerDef("VI", "Via 1", "#0d47a1", "via", 6),
    LayerDef("M2", "Metal 2", "#8e24aa", "metal", 7),
    LayerDef("V2", "Via 2", "#4a148c", "via", 8),
    LayerDef("M3", "Metal 3", "#00897b", "metal", 9),
    LayerDef("V3", "Via 3", "#004d40", "via", 10),
    LayerDef("M4", "Metal 4", "#7cb342", "metal", 11),
    LayerDef("V4", "Via 4", "#33691e", "via", 12),
    LayerDef("M5", "Metal 5", "#fb8c00", "metal", 13),
    LayerDef("V5", "Via 5", "#e65100", "via", 14),
    LayerDef("M6", "Metal 6", "#6d4c9e", "metal", 15),
    LayerDef("PA", "Pad / Passivation", "#c0a020", "pad", 16),
)

LAYERS: dict[str, LayerDef] = {layer.code: layer for layer in LAYER_DEFS}
LAYER_CODES: tuple[str, ...] = tuple(layer.code for layer in LAYER_DEFS)

# Palette order shown in the editor, grouped like the original layer bar.
PALETTE_ORDER: tuple[str, ...] = (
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
    "OP",
)

CONDUCTIVE_LAYERS: tuple[str, ...] = (
    "NW",
    "DN",
    "DP",
    "PO",
    "LI",
    "ME",
    "M2",
    "M3",
    "M4",
    "M5",
    "M6",
)
METAL_LAYERS: tuple[str, ...] = ("ME", "M2", "M3", "M4", "M5", "M6")
VIA_TO_METALS: dict[str, tuple[str, str]] = {
    "VI": ("ME", "M2"),
    "V2": ("M2", "M3"),
    "V3": ("M3", "M4"),
    "V4": ("M4", "M5"),
    "V5": ("M5", "M6"),
}

UNKNOWN_LAYER = LayerDef("??", "Unknown", "#9e9e9e", "unknown", 8)


def layer_info(code: str) -> LayerDef:
    return LAYERS.get(code.upper(), UNKNOWN_LAYER)


@dataclass
class Rect:
    x: int
    y: int
    w: int
    h: int
    layer: str
    option: int | None = None

    def __post_init__(self) -> None:
        self.layer = str(self.layer).upper()
        if self.w < 0:
            self.x += self.w
            self.w = -self.w
        if self.h < 0:
            self.y += self.h
            self.h = -self.h

    @property
    def x2(self) -> int:
        return self.x + self.w

    @property
    def y2(self) -> int:
        return self.y + self.h

    @property
    def area(self) -> int:
        return self.w * self.h

    def bounds(self) -> tuple[int, int, int, int]:
        return self.x, self.y, self.x2, self.y2

    def contains_point(self, x: float, y: float) -> bool:
        return self.x <= x < self.x2 and self.y <= y < self.y2

    def contains_rect(self, other: Rect, margin: int = 0) -> bool:
        return (
            other.x >= self.x + margin
            and other.y >= self.y + margin
            and other.x2 <= self.x2 - margin
            and other.y2 <= self.y2 - margin
        )

    def intersects(self, other: Rect) -> bool:
        return self.x < other.x2 and other.x < self.x2 and self.y < other.y2 and other.y < self.y2

    def ms_command(self) -> str:
        suffix = f",{self.option}" if self.option is not None else ""
        return f"REC({self.x},{self.y},{self.w},{self.h},{self.layer}{suffix})"


@dataclass
class Stimulus:
    """A saved `$...` directive. Arguments stay as text to preserve the file."""

    kind: str
    args: tuple[str, ...] = ()

    @property
    def visible(self) -> bool:
        return self.kind.lower() not in ("-", "")

    def numeric_args(self) -> tuple[float, ...]:
        out: list[float] = []
        for arg in self.args:
            try:
                out.append(float(arg))
            except ValueError:
                out.append(0.0)
        return tuple(out)

    def to_line(self) -> str:
        tail = " ".join(self.args)
        return f"${self.kind} {tail}" if tail else f"${self.kind}"


@dataclass
class Label:
    x: int
    y: int
    text: str = ""
    stimulus: Stimulus | None = None


@dataclass
class Component:
    """Virtual resistor, capacitor, or inductor marker (RST/CAPA/SELF)."""

    kind: str
    x: int
    y: int
    spec: str = ""

    def to_line(self) -> str:
        return f"{self.kind} {self.x} {self.y} #{self.spec}"


@dataclass
class Layout:
    rects: list[Rect] = field(default_factory=list)
    labels: list[Label] = field(default_factory=list)
    components: list[Component] = field(default_factory=list)
    help_lines: list[str] = field(default_factory=list)
    extras: list[str] = field(default_factory=list)
    version: str = ""
    fig_path: str = ""
    ffig_path: str = ""
    bbox: tuple[int, int, int, int] | None = None
    simu_ns: float = 2.0
    path: Path | None = field(default=None, compare=False)
    name: str = "example"

    def __post_init__(self) -> None:
        if self.path is not None and self.name == "example":
            self.name = self.path.stem

    def clone(self) -> Layout:
        return copy.deepcopy(self)

    def bounds(self) -> tuple[int, int, int, int]:
        xs: list[int] = []
        ys: list[int] = []
        for r in self.rects:
            xs.extend((r.x, r.x2))
            ys.extend((r.y, r.y2))
        if self.bbox is not None:
            bx, by, bw, bh = self.bbox
            xs.extend((bx, bx + bw))
            ys.extend((by, by + bh))
        if not xs:
            return 0, 0, 1, 1
        return min(xs), min(ys), max(xs), max(ys)

    def geometry_bounds(self) -> tuple[int, int, int, int] | None:
        if not self.rects:
            return None
        xs = [r.x for r in self.rects] + [r.x2 for r in self.rects]
        ys = [r.y for r in self.rects] + [r.y2 for r in self.rects]
        return min(xs), min(ys), max(xs), max(ys)

    def add_rect(self, rect: Rect) -> None:
        self.rects.append(rect)

    def rects_on(self, layer: str) -> list[Rect]:
        code = layer.upper()
        return [r for r in self.rects if r.layer == code]

    def label_named(self, text: str) -> Label | None:
        folded = text.casefold()
        for label in self.labels:
            if label.text.casefold() == folded:
                return label
        return None
