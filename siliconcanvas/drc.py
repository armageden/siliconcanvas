"""Rectangle-based design-rule checker for legacy .rul rule files."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .model import Layout, Rect
from .rules import Technology

# layer -> (width rule, width label)
WIDTH_RULES: dict[str, tuple[str, str]] = {
    "NW": ("r101", "N-well width"),
    "DN": ("r201", "Diffusion width"),
    "DP": ("r201", "Diffusion width"),
    "PO": ("r301", "Polysilicon width"),
    "P2": ("r311", "Polysilicon 2 width"),
    "CO": ("r401", "Contact width"),
    "ME": ("r501", "Metal 1 width"),
    "VI": ("r601", "Via 1 width"),
    "M2": ("r701", "Metal 2 width"),
    "V2": ("r801", "Via 2 width"),
    "M3": ("r901", "Metal 3 width"),
    "V3": ("ra01", "Via 3 width"),
    "M4": ("rb01", "Metal 4 width"),
    "V4": ("rc01", "Via 4 width"),
    "M5": ("rd01", "Metal 5 width"),
    "V5": ("re01", "Via 5 width"),
    "M6": ("rd01", "Metal 6 width"),
    "PA": ("rp01", "Pad width"),
}

SPACING_RULES: dict[str, tuple[str, str]] = {
    "NW": ("r102", "N-well spacing"),
    "DN": ("r202", "Diffusion spacing"),
    "DP": ("r202", "Diffusion spacing"),
    "PO": ("r304", "Polysilicon spacing"),
    "P2": ("r312", "Polysilicon 2 spacing"),
    "CO": ("r402", "Contact spacing"),
    "ME": ("r502", "Metal 1 spacing"),
    "VI": ("r602", "Via 1 spacing"),
    "M2": ("r702", "Metal 2 spacing"),
    "V2": ("r802", "Via 2 spacing"),
    "M3": ("r902", "Metal 3 spacing"),
    "V3": ("ra02", "Via 3 spacing"),
    "M4": ("rb02", "Metal 4 spacing"),
    "V4": ("rc02", "Via 4 spacing"),
    "M5": ("rd02", "Metal 5 spacing"),
    "V5": ("re02", "Via 5 spacing"),
    "M6": ("rd02", "Metal 6 spacing"),
    "PA": ("rp02", "Pad spacing"),
}

# via -> (lower metal, upper metal, enclosure rule)
VIA_ENCLOSURE: dict[str, tuple[str, str, str]] = {
    "VI": ("ME", "M2", "r604"),
    "V2": ("M2", "M3", "r804"),
    "V3": ("M3", "M4", "ra04"),
    "V4": ("M4", "M5", "rc04"),
    "V5": ("M5", "M6", "re04"),
}


@dataclass(frozen=True)
class Violation:
    rule: str
    message: str
    layer: str
    x: int
    y: int
    w: int
    h: int
    measured: float | None = None
    required: float | None = None
    hint: str = ""

    def to_dict(self) -> dict:
        return {
            "rule": self.rule,
            "message": self.message,
            "layer": self.layer,
            "bbox": [self.x, self.y, self.w, self.h],
            "measured": self.measured,
            "required": self.required,
            "hint": self.hint,
        }


def _lambda_delta(measured: float, required: float) -> int:
    return max(1, int(math.ceil(float(required) - float(measured) - 1e-9)))


def _spacing_hint(label: str, measured: float, required: float) -> str:
    delta = _lambda_delta(measured, required)
    label_text = label[:1].lower() + label[1:] if label else "spacing"
    return f"Increase {label_text} by {delta} lambda (minimum {required:g} lambda)"


def _union_bounds(a: Rect, b: Rect) -> tuple[int, int, int, int]:
    x0 = min(a.x, b.x)
    y0 = min(a.y, b.y)
    x1 = max(a.x2, b.x2)
    y1 = max(a.y2, b.y2)
    return x0, y0, x1 - x0, y1 - y0


def _gap(a: Rect, b: Rect) -> float:
    dx = max(a.x - b.x2, b.x - a.x2, 0)
    dy = max(a.y - b.y2, b.y - a.y2, 0)
    if dx == 0:
        return float(dy)
    if dy == 0:
        return float(dx)
    return math.hypot(dx, dy)


def _covers(rects: list[Rect], x0: int, y0: int, x1: int, y1: int) -> bool:
    """True when every lambda cell in the box is covered by the layer union."""
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0:
        return True
    if w * h > 4_000_000:
        # Large areas are only used by pad rules; area sampling is enough there.
        pts = [(x, y) for x in (x0, x0 + w // 2, x1 - 1) for y in (y0, y0 + h // 2, y1 - 1)]
        return all(any(r.contains_point(px, py) for r in rects) for px, py in pts)
    grid = bytearray(w * h)
    for r in rects:
        ix0, iy0 = max(x0, r.x), max(y0, r.y)
        ix1, iy1 = min(x1, r.x2), min(y1, r.y2)
        if ix0 >= ix1 or iy0 >= iy1:
            continue
        span = bytes([1]) * (ix1 - ix0)
        for yy in range(iy0, iy1):
            base = (yy - y0) * w + (ix0 - x0)
            grid[base : base + len(span)] = span
    return 0 not in grid


def _spacing_violations(rects: list[Rect], layer: str, rule: str, label: str, required: float) -> list[Violation]:
    if required <= 0 or len(rects) < 2:
        return []
    ordered = sorted(rects, key=lambda r: (r.x, r.y))
    out: list[Violation] = []
    n = len(ordered)
    for i in range(n):
        a = ordered[i]
        for j in range(i + 1, n):
            b = ordered[j]
            if b.x >= a.x2 + required:
                break
            # Disjoint or touching polygons are not spacing violations.
            if a.x < b.x2 and b.x < a.x2 and a.y < b.y2 and b.y < a.y2:
                continue
            gap = _gap(a, b)
            if 0.0 < gap < required - 1e-9:
                x, y, w, h = _union_bounds(a, b)
                out.append(
                    Violation(
                        rule,
                        f"{label} {gap:g} < {required:g} lambda",
                        layer,
                        x,
                        y,
                        w,
                        h,
                        gap,
                        required,
                        _spacing_hint(label, gap, required),
                    )
                )
    return out


def check_drc(layout: Layout, tech: Technology) -> list[Violation]:
    violations: list[Violation] = []
    by_layer: dict[str, list[Rect]] = {}
    for rect in layout.rects:
        by_layer.setdefault(rect.layer, []).append(rect)

    # Minimum width.
    for layer, (rule, label) in WIDTH_RULES.items():
        required = tech.rule_value(rule)
        if required <= 0:
            continue
        for r in by_layer.get(layer, ()):
            measured = min(r.w, r.h)
            if measured < required - 1e-9:
                delta = _lambda_delta(measured, required)
                violations.append(
                    Violation(
                        rule,
                        f"{label} {measured} < {required:g} lambda",
                        layer,
                        r.x,
                        r.y,
                        r.w,
                        r.h,
                        measured,
                        required,
                        f"Increase {layer} width by {delta} lambda (minimum {required:g} lambda)",
                    )
                )

    # Same-layer spacing. Metals may have width-dependent spacing rules such
    # as "4,10 6,15 10,100" (4 lambda below width 10, 6 below 15, 10 above).
    width_dependent = {"ME", "M2", "M3", "M4", "M5", "M6"}
    for layer, (rule, label) in SPACING_RULES.items():
        required = tech.rule_value(rule)
        if layer in ("DN", "DP"):
            continue
        if layer in width_dependent and _is_width_dependent(tech, rule):
            violations.extend(_width_dependent_spacing(by_layer.get(layer, []), layer, rule, label, tech))
            continue
        violations.extend(_spacing_violations(by_layer.get(layer, []), layer, rule, label, required))

    # Mixed diffusion spacing (N+ and P+ share the diffusion spacing rule).
    diff = by_layer.get("DN", []) + by_layer.get("DP", [])
    diff_spacing = tech.rule_value("r202")
    if diff_spacing > 0:
        violations.extend(_spacing_violations(diff, "DN/DP", "r202", "Diffusion spacing", diff_spacing))

    # N-well must enclose any P+ diffusion it contains.
    nw_rects = by_layer.get("NW", [])
    r203 = tech.rule_value("r203")
    if nw_rects and r203 > 0:
        for dp in by_layer.get("DP", []):
            if not any(dp.intersects(nw) for nw in nw_rects):
                continue
            margin = int(math.ceil(r203))
            required_box = (dp.x - margin, dp.y - margin, dp.w + 2 * margin, dp.h + 2 * margin)
            if not _covers(
                nw_rects,
                required_box[0],
                required_box[1],
                required_box[0] + required_box[2],
                required_box[1] + required_box[3],
            ):
                violations.append(
                    Violation(
                        "r203",
                        "N-well must enclose P+ diffusion",
                        "NW/DP",
                        required_box[0],
                        required_box[1],
                        required_box[2],
                        required_box[3],
                        None,
                        margin,
                        f"Enlarge NW enclosure of DP to at least {margin} lambda on every side",
                    )
                )

    # N-well to unrelated N+ diffusion spacing.
    r204 = tech.rule_value("r204")
    if r204 > 0 and nw_rects:
        violations.extend(
            _cross_spacing(nw_rects, by_layer.get("DN", []), "NW/DN", "r204", "N-well to N+ diffusion spacing", r204)
        )

    # N+ to P+ diffusion spacing (r205, "distance diffn/diffp").
    r205 = tech.rule_value("r205")
    if r205 > 0:
        violations.extend(
            _cross_spacing(
                by_layer.get("DN", []), by_layer.get("DP", []), "DN/DP", "r205", "N+ to P+ diffusion spacing", r205
            )
        )
        # Also apply r205 when it is stricter than r202 between same-type diffusions?
        # The legacy comment explicitly says diffn/diffp, so only cross-type here.

    # Poly rules: high-voltage gate length (r303), poly to unrelated diffusion
    # spacing (r305), diffusion width for drain/source (r306), and extra gate
    # poly beyond diffusion (r307).
    po_rects = by_layer.get("PO", [])
    dn_rects = by_layer.get("DN", [])
    dp_rects = by_layer.get("DP", [])
    active_all = dn_rects + dp_rects
    r305 = tech.rule_value("r305")
    if r305 > 0 and po_rects and active_all:
        violations.extend(
            _cross_spacing(po_rects, active_all, "PO/DN/DP", "r305", "Poly to unrelated diffusion spacing", r305)
        )
    r307 = tech.rule_value("r307")
    if r307 > 0 and po_rects and active_all:
        for po in po_rects:
            gate = [a for a in active_all if po.intersects(a)]
            if not gate:
                continue
            # Gate poly must extend at least r307 beyond the diffusion it crosses.
            # Only ends of the poly strip that lie past the diffusion count.
            ax0 = min(a.x for a in gate)
            ay0 = min(a.y for a in gate)
            ax1 = max(a.x2 for a in gate)
            ay1 = max(a.y2 for a in gate)
            horizontal = po.w >= po.h
            if horizontal:
                if not (po.y < ay1 and ay0 < po.y2):
                    continue
                left = ax0 - po.x
                right = po.x2 - ax1
            else:
                if not (po.x < ax1 and ax0 < po.x2):
                    continue
                left = ay0 - po.y
                right = po.y2 - ay1
            extensions = [v for v in (left, right) if v >= -1e-9]
            if extensions and min(extensions) < r307 - 1e-9:
                extra = min(extensions)
                delta = _lambda_delta(extra, r307)
                violations.append(
                    Violation(
                        "r307",
                        f"Extra gate poly {extra} < {r307:g} lambda",
                        "PO",
                        po.x,
                        po.y,
                        po.w,
                        po.h,
                        extra,
                        r307,
                        f"Extend gate poly by {delta} lambda beyond diffusion (minimum {r307:g} lambda)",
                    )
                )

    # High-voltage gate length (r303) applies to devices inside an OP option layer
    # (option 2 = high voltage in the legacy MOS options combo).
    r303 = tech.rule_value("r303")
    op_rects = [r for r in by_layer.get("OP", []) if r.option == 2]
    if r303 > 0 and po_rects and op_rects:
        for po in po_rects:
            if not any(po.intersects(op) for op in op_rects):
                continue
            for active in active_all:
                ix0, iy0 = max(po.x, active.x), max(po.y, active.y)
                ix1, iy1 = min(po.x2, active.x2), min(po.y2, active.y2)
                if ix1 <= ix0 or iy1 <= iy0:
                    continue
                # Channel length is the poly width over diffusion for horizontal
                # gates, or poly height for vertical gates.
                length = min(ix1 - ix0, iy1 - iy0)
                if length < r303 - 1e-9:
                    delta = _lambda_delta(length, r303)
                    violations.append(
                        Violation(
                            "r303",
                            f"High-voltage gate length {length} < {r303:g} lambda",
                            "PO",
                            ix0,
                            iy0,
                            ix1 - ix0,
                            iy1 - iy0,
                            length,
                            r303,
                            f"Increase high-voltage gate length by {delta} lambda (minimum {r303:g} lambda)",
                        )
                    )

    # Contact to gate spacing (r406). "Gate" means the channel poly that overlaps
    # diffusion; contacts on the same poly landing/interconnect are governed by
    # the contact enclosure rule r404 instead.
    co_rects = by_layer.get("CO", [])
    r406 = tech.rule_value("r406")
    if r406 > 0 and co_rects and po_rects and active_all:
        gate_poly = [po for po in po_rects if any(po.intersects(a) for a in active_all)]
        if gate_poly:
            violations.extend(_cross_spacing(co_rects, gate_poly, "CO/PO", "r406", "Contact to gate spacing", r406))

    # Via to unrelated contact (r603 for VI, r803 for V2) and via to poly (r605).
    for via_layer, rule, label in (
        ("VI", "r603", "Via 1 to unrelated contact"),
        ("V2", "r803", "Via 2 to unrelated contact"),
        ("V3", "ra03", "Via 3 to unrelated contact"),
        ("V4", "rc03", "Via 4 to unrelated contact"),
        ("V5", "re03", "Via 5 to unrelated contact"),
    ):
        required = tech.rule_value(rule)
        if required > 0 and by_layer.get(via_layer) and co_rects:
            violations.extend(_cross_spacing(by_layer[via_layer], co_rects, f"{via_layer}/CO", rule, label, required))
    r605 = tech.rule_value("r605")
    if r605 > 0 and po_rects:
        for via_layer in ("VI", "V2", "V3", "V4", "V5"):
            if by_layer.get(via_layer):
                violations.extend(
                    _cross_spacing(
                        by_layer[via_layer], po_rects, f"{via_layer}/PO", "r605", "Via to poly spacing", r605
                    )
                )

    # Metal 2 to contact spacing (r703 in legacy files).
    r703 = tech.rule_value("r703")
    if r703 > 0 and co_rects and by_layer.get("M2"):
        violations.extend(_cross_spacing(by_layer["M2"], co_rects, "M2/CO", "r703", "Metal 2 to contact spacing", r703))

    # Pad rules: rp03 border to vias, rp04 border to metal, rp05 to unrelated active.
    pa_rects = by_layer.get("PA", [])
    if pa_rects:
        rp03 = int(math.ceil(tech.rule_value("rp03")))
        rp04 = int(math.ceil(tech.rule_value("rp04")))
        rp05 = int(math.ceil(tech.rule_value("rp05")))
        if rp03 > 0:
            for pa in pa_rects:
                inner = (pa.x + rp03, pa.y + rp03, pa.x2 - rp03, pa.y2 - rp03)
                for via_layer in ("VI", "V2", "V3", "V4", "V5"):
                    for via in by_layer.get(via_layer, ()):
                        if via.x < inner[0] or via.y < inner[1] or via.x2 > inner[2] or via.y2 > inner[3]:
                            if via.x < pa.x2 and pa.x < via.x2 and via.y < pa.y2 and pa.y < via.y2:
                                violations.append(
                                    Violation(
                                        "rp03",
                                        "Via too close to pad border",
                                        f"PA/{via_layer}",
                                        via.x,
                                        via.y,
                                        via.w,
                                        via.h,
                                        None,
                                        rp03,
                                        f"Move via at least {rp03} lambda inside pad border",
                                    )
                                )
        if rp04 > 0:
            for pa in pa_rects:
                inner = (pa.x + rp04, pa.y + rp04, pa.x2 - rp04, pa.y2 - rp04)
                for layer in ("ME", "M2", "M3", "M4", "M5", "M6"):
                    for m in by_layer.get(layer, ()):
                        if m.x < inner[0] or m.y < inner[1] or m.x2 > inner[2] or m.y2 > inner[3]:
                            if m.x < pa.x2 and pa.x < m.x2 and m.y < pa.y2 and pa.y < m.y2:
                                violations.append(
                                    Violation(
                                        "rp04",
                                        "Metal too close to pad border",
                                        f"PA/{layer}",
                                        m.x,
                                        m.y,
                                        m.w,
                                        m.h,
                                        None,
                                        rp04,
                                        f"Move metal at least {rp04} lambda inside pad border",
                                    )
                                )
        if rp05 > 0:
            violations.extend(
                _cross_spacing(pa_rects, active_all, "PA/DN/DP", "rp05", "Pad to unrelated active spacing", rp05)
            )

    # Contact enclosure and connectivity checks.
    me_rects = by_layer.get("ME", [])
    poly_rects = by_layer.get("PO", [])
    active_rects = by_layer.get("DN", []) + by_layer.get("DP", [])
    r403, r404, r405 = (
        int(math.ceil(tech.rule_value("r403"))),
        int(math.ceil(tech.rule_value("r404"))),
        int(math.ceil(max(0.0, tech.rule_value("r405")))),
    )
    for co in by_layer.get("CO", []):
        if me_rects and r403 > 0:
            if not _covers(me_rects, co.x - r403, co.y - r403, co.x2 + r403, co.y2 + r403):
                violations.append(
                    Violation(
                        "r403",
                        "Metal 1 must enclose contact",
                        "CO/ME",
                        co.x - r403,
                        co.y - r403,
                        co.w + 2 * r403,
                        co.h + 2 * r403,
                        None,
                        r403,
                        f"Enlarge ME enclosure of contact to at least {r403} lambda on every side",
                    )
                )
        poly_ok = (
            bool(poly_rects) and r404 > 0 and _covers(poly_rects, co.x - r404, co.y - r404, co.x2 + r404, co.y2 + r404)
        )
        diff_ok = bool(active_rects) and _covers(active_rects, co.x - r405, co.y - r405, co.x2 + r405, co.y2 + r405)
        if not (poly_ok or diff_ok):
            margin = r404 if poly_rects else r405
            if margin > 0:
                landing_hint = f"Extend poly or diffusion to enclose contact by at least {margin} lambda"
            else:
                landing_hint = "Move contact onto poly or diffusion"
            violations.append(
                Violation(
                    "r404",
                    "Contact must land on poly or diffusion",
                    "CO/PO/DN/DP",
                    co.x - margin,
                    co.y - margin,
                    co.w + 2 * margin,
                    co.h + 2 * margin,
                    None,
                    margin,
                    landing_hint,
                )
            )

    # Via enclosure by the two adjacent metals.
    for via_layer, (lower, upper, rule) in VIA_ENCLOSURE.items():
        margin = int(math.ceil(tech.rule_value(rule)))
        lower_rects, upper_rects = by_layer.get(lower, []), by_layer.get(upper, [])
        for via in by_layer.get(via_layer, []):
            for metal, rects in ((lower, lower_rects), (upper, upper_rects)):
                if not rects or margin <= 0:
                    continue
                if not _covers(rects, via.x - margin, via.y - margin, via.x2 + margin, via.y2 + margin):
                    violations.append(
                        Violation(
                            rule,
                            f"{metal} must enclose {via_layer}",
                            f"{via_layer}/{metal}",
                            via.x - margin,
                            via.y - margin,
                            via.w + 2 * margin,
                            via.h + 2 * margin,
                            None,
                            margin,
                            f"Enlarge {metal} enclosure of {via_layer} to at least {margin} lambda on every side",
                        )
                    )

    return violations


def _cross_spacing(
    left: list[Rect], right: list[Rect], layer: str, rule: str, label: str, required: float
) -> list[Violation]:
    if not left or not right or required <= 0:
        return []
    left_sorted = sorted(left, key=lambda r: r.x)
    right_sorted = sorted(right, key=lambda r: r.x)
    out: list[Violation] = []
    for a in left_sorted:
        for b in right_sorted:
            if b.x >= a.x2 + required:
                break
            if a.x < b.x2 and b.x < a.x2 and a.y < b.y2 and b.y < a.y2:
                continue
            gap = _gap(a, b)
            if 0.0 < gap < required - 1e-9:
                x, y, w, h = _union_bounds(a, b)
                out.append(
                    Violation(
                        rule,
                        f"{label} {gap:g} < {required:g} lambda",
                        layer,
                        x,
                        y,
                        w,
                        h,
                        gap,
                        required,
                        _spacing_hint(label, gap, required),
                    )
                )
    return out


def _is_width_dependent(tech: Technology, rule: str) -> bool:
    raw = tech.params.get(rule.lower(), "")
    return "," in raw


def _max_rule_spacing(tech: Technology, rule: str) -> float:
    raw = tech.params.get(rule.lower(), "")
    nums: list[float] = []
    for token in raw.replace(",", " ").split():
        try:
            nums.append(float(token))
        except ValueError:
            continue
    # Spacing values are every even token (spacing, limit pairs).
    spacings = nums[0::2] or [0.0]
    return max(spacings)


def _width_dependent_spacing(rects: list[Rect], layer: str, rule: str, label: str, tech: Technology) -> list[Violation]:
    if len(rects) < 2:
        return []
    max_required = _max_rule_spacing(tech, rule)
    if max_required <= 0:
        return []
    ordered = sorted(rects, key=lambda r: (r.x, r.y))
    out: list[Violation] = []
    n = len(ordered)
    for i in range(n):
        a = ordered[i]
        wa = min(a.w, a.h)
        for j in range(i + 1, n):
            b = ordered[j]
            if b.x >= a.x2 + max_required:
                break
            if a.x < b.x2 and b.x < a.x2 and a.y < b.y2 and b.y < a.y2:
                continue
            gap = _gap(a, b)
            if gap <= 0.0:
                continue
            required = tech.rule_value_for_width(rule, max(wa, min(b.w, b.h)))
            if gap < required - 1e-9:
                x, y, w, h = _union_bounds(a, b)
                out.append(
                    Violation(
                        rule,
                        f"{label} {gap:g} < {required:g} lambda",
                        layer,
                        x,
                        y,
                        w,
                        h,
                        gap,
                        required,
                        _spacing_hint(label, gap, required),
                    )
                )
    return out


def _non_overlapping_pairs(left: list[Rect], right: list[Rect], required: float):
    """Yield (a, b, gap) for disjoint shape pairs closer than ``required``."""
    if not left or not right or required <= 0:
        return
    right_sorted = sorted(right, key=lambda r: r.x)
    for a in sorted(left, key=lambda r: r.x):
        for b in right_sorted:
            if b.x >= a.x2 + required:
                break
            if a.x < b.x2 and b.x < a.x2 and a.y < b.y2 and b.y < a.y2:
                continue
            gap = _gap(a, b)
            if 0.0 < gap < required - 1e-9:
                yield a, b, gap
