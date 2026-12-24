"""Parser for legacy .rul technology and design-rule files."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class CifLayer:
    name: str
    cif_layer: str
    gds_layer: str
    overetch: float = 0.0


@dataclass
class RuleSection:
    name: str
    params: dict[str, str] = field(default_factory=dict)


@dataclass
class Technology:
    name: str = "Untitled technology"
    params: dict[str, str] = field(default_factory=dict)
    comments: dict[str, str] = field(default_factory=dict)
    sections: list[RuleSection] = field(default_factory=list)
    cif_layers: dict[str, CifLayer] = field(default_factory=dict)
    flavors: list[str] = field(default_factory=list)
    header: str = ""
    path: Path | None = field(default=None, compare=False)
    raw_text: str = ""

    @property
    def lambda_um(self) -> float:
        return self.number("lambda", 0.1)

    @property
    def metal_layers(self) -> int:
        return int(self.number("metallayers", 6))

    @property
    def vdd(self) -> float:
        return self.number("vdd", 1.0)

    @property
    def delta_t_ps(self) -> float:
        return self.number("deltat", 0.3e-12) * 1e12

    @property
    def temperature(self) -> float:
        return self.number("temperature", 27.0)

    def sections_named(self, name: str) -> list[RuleSection]:
        wanted = name.upper()
        return [s for s in self.sections if s.name.upper() == wanted]

    def model_params(self, kind: str, which: str = "first") -> dict[str, float]:
        """Return the first or last NMOS/PMOS parameter block as floats."""
        blocks = self.sections_named(kind)
        if not blocks:
            return {}
        block = blocks[-1] if which == "last" else blocks[0]
        out: dict[str, float] = {}
        for key, raw in block.params.items():
            try:
                out[key] = float(raw.split()[0].split(",")[0])
            except (ValueError, IndexError):
                continue
        return out

    def cif(self, semantic_name: str) -> CifLayer | None:
        return self.cif_layers.get(semantic_name.lower())

    def get(self, key: str, default: str = "") -> str:
        return self.params.get(key.lower(), default)

    def number(self, key: str, default: float = 0.0) -> float:
        raw = self.params.get(key.lower())
        if raw is None:
            return default
        try:
            return float(raw.split()[0].split(",")[0])
        except (ValueError, IndexError):
            return default

    def rule_value(self, code: str, default: float = 0.0) -> float:
        return self.number(code.lower(), default)

    def rule_value_for_width(self, code: str, width: float, default: float = 0.0) -> float:
        """Return a width-dependent rule value.

        Metal spacing rules may be written as ``4,10 6,15 10,100``: each
        ``spacing,width_limit`` pair applies when the wider shape is narrower
        than the limit. A plain value applies to every width.
        """
        raw = self.params.get(code.lower())
        if raw is None:
            return default
        tokens = raw.replace(",", " ").split()
        if not tokens:
            return default
        try:
            first = float(tokens[0])
        except ValueError:
            return default
        if len(tokens) < 4 and not (len(tokens) == 2 and "," in raw):
            return first
        pairs: list[tuple[float, float]] = []
        try:
            nums = [float(t) for t in tokens]
        except ValueError:
            return first
        for i in range(0, len(nums) - 1, 2):
            pairs.append((nums[i], nums[i + 1]))
        if not pairs:
            return first
        for spacing, limit in pairs:
            if width < limit:
                return spacing
        return pairs[-1][0]


_COMMENT_RE = re.compile(r"\([^)]*\)")
_KEY_RE = re.compile(r"^([A-Za-z0-9_.\-]+)\s*=\s*(.+)$")


def parse_rul(data: bytes | str, path: str | Path | None = None) -> Technology:
    text = data.decode("latin-1") if isinstance(data, bytes) else data
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    tech = Technology(path=Path(path) if path is not None else None, raw_text=text)
    current: RuleSection | None = None

    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("*"):
            continue
        lower = line.lower()
        if lower.startswith("siliconcanvas"):
            tech.header = line
            continue
        if lower.startswith("name "):
            tech.name = line[5:].strip()
            continue
        if lower.startswith("cif "):
            parts = line.split()
            if len(parts) >= 4:
                over = 0.0
                if len(parts) >= 5:
                    try:
                        over = float(parts[4])
                    except ValueError:
                        over = 0.0
                cif_layer = CifLayer(parts[1].lower(), parts[2], parts[3], over)
                tech.cif_layers[cif_layer.name] = cif_layer
            continue

        comment_match = _COMMENT_RE.search(line)
        comment = comment_match.group(0)[1:-1].strip() if comment_match else ""
        clean = _COMMENT_RE.sub("", line).strip()
        if not clean:
            continue
        if "=" in clean:
            match = _KEY_RE.match(clean)
            if not match:
                continue
            key = match.group(1).lower()
            value = match.group(2).strip()
            if current is None:
                tech.params[key] = value
                if comment and key not in tech.comments:
                    tech.comments[key] = comment
            else:
                current.params[key] = value
            continue

        # Section headers and informational lines.
        upper = clean.upper()
        if upper in ("NMOS", "PMOS"):
            current = RuleSection(upper)
            tech.sections.append(current)
            continue
        if upper.startswith("MOS") and " " in clean:
            tech.flavors.append(clean)
            continue
        # Unknown non-key lines are informational (for example "soi").

    return tech


def load_rul(path: str | Path) -> Technology:
    path = Path(path)
    return parse_rul(path.read_bytes(), path)


def default_rules_path() -> Path:
    return Path(__file__).resolve().parent / "data" / "default.rul"


def rules_for_layout(layout_path: str | Path | None = None, rules_path: str | Path | None = None) -> Technology:
    """Load an explicit rule file, a sibling default.rul, or the packaged one."""
    if rules_path:
        return load_rul(rules_path)
    if layout_path is not None:
        sibling = Path(layout_path).resolve().parent / "default.rul"
        if sibling.is_file():
            return load_rul(sibling)
    return load_rul(default_rules_path())
