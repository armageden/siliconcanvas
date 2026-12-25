"""Persistent DRC waiver storage stored beside a layout file."""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .drc import Violation
from .fileio import atomic_write_text

LOGGER = logging.getLogger(__name__)
SCHEMA_VERSION = 1
SIDECAR_SUFFIX = ".drc-waivers.json"


def _round_optional(value: float | None) -> float | None:
    if value is None:
        return None
    return round(float(value), 6)


def violation_fingerprint(violation: Violation) -> str:
    """Stable identity derived from rule, layer, bbox, and measured/required values."""
    payload = {
        "rule": violation.rule,
        "layer": violation.layer,
        "bbox": [int(violation.x), int(violation.y), int(violation.w), int(violation.h)],
        "measured": _round_optional(violation.measured),
        "required": _round_optional(violation.required),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def sidecar_path(layout_path: str | Path | None) -> Path | None:
    if layout_path is None:
        return None
    return Path(f"{Path(layout_path)}{SIDECAR_SUFFIX}")


@dataclass
class Waiver:
    fingerprint: str
    rule: str
    layer: str
    bbox: tuple[int, int, int, int]
    measured: float | None = None
    required: float | None = None
    reason: str = ""
    created: str = ""

    def to_dict(self) -> dict:
        return {
            "fingerprint": self.fingerprint,
            "rule": self.rule,
            "layer": self.layer,
            "bbox": list(self.bbox),
            "measured": self.measured,
            "required": self.required,
            "reason": self.reason,
            "created": self.created,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Waiver:
        bbox_raw = data.get("bbox", [0, 0, 0, 0])
        if not isinstance(bbox_raw, (list, tuple)) or len(bbox_raw) != 4:
            raise ValueError("invalid waiver bbox")
        return cls(
            fingerprint=str(data["fingerprint"]),
            rule=str(data.get("rule", "")),
            layer=str(data.get("layer", "")),
            bbox=(int(bbox_raw[0]), int(bbox_raw[1]), int(bbox_raw[2]), int(bbox_raw[3])),
            measured=_round_optional(data.get("measured")),
            required=_round_optional(data.get("required")),
            reason=str(data.get("reason", "")),
            created=str(data.get("created", "")),
        )


class WaiverStore:
    """Waivers keyed by violation fingerprint; unmatched entries are retained."""

    def __init__(self, waivers: dict[str, Waiver] | None = None) -> None:
        self._waivers: dict[str, Waiver] = dict(waivers or {})

    def __len__(self) -> int:
        return len(self._waivers)

    def __bool__(self) -> bool:
        return bool(self._waivers)

    @property
    def waivers(self) -> list[Waiver]:
        return sorted(self._waivers.values(), key=lambda item: (item.rule, item.layer, item.bbox, item.fingerprint))

    def matches(self, violation: Violation) -> bool:
        return violation_fingerprint(violation) in self._waivers

    def statuses(self, violations: list[Violation]) -> list[str]:
        return ["waived" if self.matches(violation) else "open" for violation in violations]

    def reasons(self, violations: list[Violation]) -> list[str]:
        out: list[str] = []
        for violation in violations:
            waiver = self._waivers.get(violation_fingerprint(violation))
            out.append(waiver.reason if waiver is not None else "")
        return out

    def set_waiver(self, violation: Violation, reason: str = "") -> Waiver:
        waiver = Waiver(
            fingerprint=violation_fingerprint(violation),
            rule=violation.rule,
            layer=violation.layer,
            bbox=(violation.x, violation.y, violation.w, violation.h),
            measured=_round_optional(violation.measured),
            required=_round_optional(violation.required),
            reason=reason.strip(),
            created=datetime.now().astimezone().isoformat(timespec="seconds"),
        )
        self._waivers[waiver.fingerprint] = waiver
        return waiver

    def remove_waiver(self, violation: Violation) -> bool:
        return self._waivers.pop(violation_fingerprint(violation), None) is not None

    def stale(self, violations: list[Violation]) -> list[Waiver]:
        current = {violation_fingerprint(violation) for violation in violations}
        return [waiver for waiver in self.waivers if waiver.fingerprint not in current]

    @classmethod
    def load(cls, path: str | Path | None) -> WaiverStore:
        if path is None:
            return cls()
        target = Path(path)
        if not target.is_file():
            return cls()
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            LOGGER.warning("Could not read DRC waivers from %s: %s", target, exc)
            return cls()
        if not isinstance(data, dict) or int(data.get("schema", 0)) != SCHEMA_VERSION:
            LOGGER.warning("Ignoring DRC waiver file with unsupported schema: %s", target)
            return cls()
        entries = data.get("waivers", [])
        if not isinstance(entries, list):
            LOGGER.warning("Ignoring malformed DRC waiver list in %s", target)
            return cls()
        waivers: dict[str, Waiver] = {}
        for item in entries:
            if not isinstance(item, dict) or not item.get("fingerprint"):
                continue
            try:
                waiver = Waiver.from_dict(item)
            except (TypeError, ValueError):
                continue
            waivers[waiver.fingerprint] = waiver
        return cls(waivers)

    def save_atomic(self, path: str | Path) -> None:
        payload = {
            "schema": SCHEMA_VERSION,
            "waivers": [waiver.to_dict() for waiver in self.waivers],
        }
        atomic_write_text(path, json.dumps(payload, indent=2) + "\n")
