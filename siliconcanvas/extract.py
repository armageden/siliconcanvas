"""Connectivity extraction from MSK rectangles into a switch-level netlist."""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage

from .model import VIA_TO_METALS, Layout, Rect

_FOUR = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=np.uint8)

# Order used when deciding which shape owns a text label.
_LABEL_QUERY_ORDER = ("M6", "M5", "M4", "M3", "M2", "ME", "LI", "PO", "DN", "DP", "NW")
_LABEL_LAYER_KEYS = {
    "DN": "DN",
    "DP": "DP",
    "NW": "NW",
    "PO": "PO",
    "LI": "LI",
    "ME": "ME",
    "M2": "M2",
    "M3": "M3",
    "M4": "M4",
    "M5": "M5",
    "M6": "M6",
}

_SPEC_NUMBER_RE = re.compile(r"([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)")


@dataclass
class Transistor:
    name: str
    kind: str  # "nmos" or "pmos"
    gate: str
    source: str
    drain: str
    bulk: str
    layer: str
    x: int
    y: int
    w: int
    h: int
    length: int
    width: int
    lambda_um: float = 0.1

    @property
    def channel_length_um(self) -> float:
        return self.length * self.lambda_um

    @property
    def channel_width_um(self) -> float:
        return self.width * self.lambda_um

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "kind": self.kind,
            "gate": self.gate,
            "source": self.source,
            "drain": self.drain,
            "bulk": self.bulk,
            "layer": self.layer,
            "bbox": [self.x, self.y, self.w, self.h],
            "length_lambda": self.length,
            "width_lambda": self.width,
            "length_um": round(self.channel_length_um, 4),
            "width_um": round(self.channel_width_um, 4),
        }


@dataclass
class Passive:
    name: str
    kind: str  # R, C, L
    value: float | None
    raw_spec: str
    net: str
    x: int
    y: int

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "kind": self.kind,
            "value": self.value,
            "raw_spec": self.raw_spec,
            "net": self.net,
            "location": [self.x, self.y],
        }


@dataclass
class Netlist:
    layout_name: str
    nets: list[str] = field(default_factory=list)
    transistors: list[Transistor] = field(default_factory=list)
    passives: list[Passive] = field(default_factory=list)
    label_bindings: dict[int, str] = field(default_factory=dict)
    net_aliases: dict[str, list[str]] = field(default_factory=dict)
    warning_messages: list[str] = field(default_factory=list)
    floating_nwells: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "layout": self.layout_name,
            "nets": self.nets,
            "transistors": [t.to_dict() for t in self.transistors],
            "passives": [p.to_dict() for p in self.passives],
            "label_bindings": {str(k): v for k, v in sorted(self.label_bindings.items())},
            "net_aliases": self.net_aliases,
            "floating_nwells": self.floating_nwells,
            "warnings": self.warning_messages,
        }


class _DSU:
    def __init__(self) -> None:
        self.parent = [0]
        self.size = [1]

    def new_node(self) -> int:
        idx = len(self.parent)
        self.parent.append(idx)
        self.size.append(1)
        return idx

    def add_component_block(self, count: int) -> int:
        """Reserve local ids 0..count; returns offset for local id lookup."""
        offset = len(self.parent)
        self.parent.extend(range(offset, offset + count + 1))
        self.size.extend([1] * (count + 1))
        return offset

    def find(self, x: int) -> int:
        parent = self.parent
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.size[ra] < self.size[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        self.size[ra] += self.size[rb]


class _Grid:
    def __init__(self, layout: Layout) -> None:
        bounds = layout.geometry_bounds()
        if bounds is None:
            raise ValueError("layout has no rectangles")
        self.x0, self.y0, self.x1, self.y1 = bounds
        xs = {self.x0, self.x1}
        ys = {self.y0, self.y1}
        for r in layout.rects:
            xs.add(r.x)
            xs.add(r.x2)
            ys.add(r.y)
            ys.add(r.y2)
        self.xs = sorted(xs)
        self.ys = sorted(ys)
        self.nx = len(self.xs) - 1
        self.ny = len(self.ys) - 1
        self.x_index = {v: i for i, v in enumerate(self.xs)}
        self.y_index = {v: i for i, v in enumerate(self.ys)}

    def mask(self, rects: list[Rect]) -> np.ndarray:
        m = np.zeros((self.ny, self.nx), dtype=bool)
        for r in rects:
            ix0, ix1 = self.x_index[r.x], self.x_index[r.x2]
            iy0, iy1 = self.y_index[r.y], self.y_index[r.y2]
            if ix0 < ix1 and iy0 < iy1:
                m[iy0:iy1, ix0:ix1] = True
        return m

    def slice_indices(self, x0: int, y0: int, x1: int, y1: int) -> tuple[slice, slice]:
        ix0, ix1 = self.x_index[x0], self.x_index[x1]
        iy0, iy1 = self.y_index[y0], self.y_index[y1]
        return slice(iy0, iy1), slice(ix0, ix1)

    def cell_at(self, x: float, y: float) -> tuple[int, int] | None:
        ix = bisect.bisect_right(self.xs, x) - 1
        iy = bisect.bisect_right(self.ys, y) - 1
        if ix < 0 or iy < 0 or ix >= self.nx or iy >= self.ny:
            return None
        return iy, ix


def _parse_value(spec: str) -> float | None:
    matches = _SPEC_NUMBER_RE.findall(spec.replace(",", " "))
    if not matches:
        return None
    try:
        return float(matches[-1])
    except ValueError:
        return None


def extract_netlist(layout: Layout, lambda_um: float = 0.1) -> Netlist:
    """Extract devices and named nets from a layout using exact rectilinear cells."""
    by_layer: dict[str, list[Rect]] = {}
    for rect in layout.rects:
        by_layer.setdefault(rect.layer, []).append(rect)

    grid = _Grid(layout)
    dsu = _DSU()
    layer_labels: dict[str, np.ndarray] = {}
    layer_offsets: dict[str, int] = {}
    masks: dict[str, np.ndarray] = {}

    def add_mask(name: str, mask: np.ndarray) -> None:
        masks[name] = mask
        if not mask.any():
            return
        labels, count = ndimage.label(mask, structure=_FOUR)
        if count == 0:
            return
        offset = dsu.add_component_block(int(count))
        layer_labels[name] = labels.astype(np.int32, copy=False)
        layer_offsets[name] = offset

    # Masks for conductive layers. Diffusion is split by poly gates.
    po_mask = grid.mask(by_layer.get("PO", []))
    masks["PO"] = po_mask
    add_mask("PO", po_mask)

    dn_raw = grid.mask(by_layer.get("DN", []))
    dp_raw = grid.mask(by_layer.get("DP", []))
    dn_mask = dn_raw & ~po_mask
    dp_mask = dp_raw & ~po_mask
    add_mask("DN", dn_mask)
    add_mask("DP", dp_mask)

    nw_mask = grid.mask(by_layer.get("NW", []))
    add_mask("NW", nw_mask)

    for name in ("LI", "ME", "M2", "M3", "M4", "M5", "M6"):
        add_mask(name, grid.mask(by_layer.get(name, [])))

    substrate_id = dsu.new_node()

    def offset_of(name: str) -> int | None:
        return layer_offsets.get(name)

    def labels_in_rect(name: str, r: Rect) -> list[int]:
        labels = layer_labels.get(name)
        offset = offset_of(name)
        if labels is None or offset is None:
            return []
        rows, cols = grid.slice_indices(r.x, r.y, r.x2, r.y2)
        sub = labels[rows, cols]
        if sub.size == 0:
            return []
        vals = np.unique(sub)
        return [offset + int(v) for v in vals if int(v) > 0]

    def labels_at_point(x: float, y: float, names: tuple[str, ...]) -> list[int]:
        cell = grid.cell_at(x, y)
        if cell is None:
            return []
        iy, ix = cell
        out: list[int] = []
        for name in names:
            labels = layer_labels.get(name)
            offset = offset_of(name)
            if labels is None or offset is None:
                continue
            val = int(labels[iy, ix])
            if val > 0:
                out.append(offset + val)
        return out

    def first_component_at(x: float, y: float, names: tuple[str, ...]) -> int | None:
        ids = labels_at_point(x, y, names)
        return ids[0] if ids else None

    def union_all(ids: list[int]) -> None:
        if len(ids) > 1:
            base = ids[0]
            for other in ids[1:]:
                dsu.union(base, other)

    # Contacts join metal1 to poly, poly2, local interconnect, or diffusion.
    for co in by_layer.get("CO", []):
        ids: list[int] = []
        for name in ("ME", "PO", "P2", "LI", "DN", "DP"):
            ids.extend(labels_in_rect(name, co))
        union_all(ids)

    # Local interconnect (LI) is a buried conductive strap that joins any poly or
    # diffusion it overlaps directly, without a contact hole. It is used by
    # layouts such as LilExplain.MSK.
    for li in by_layer.get("LI", []):
        ids = []
        for name in ("LI", "PO", "DN", "DP"):
            ids.extend(labels_in_rect(name, li))
        union_all(ids)

    # Vias join their two adjacent metal layers.
    for via_layer, (lower, upper) in VIA_TO_METALS.items():
        for via in by_layer.get(via_layer, []):
            ids = labels_in_rect(lower, via) + labels_in_rect(upper, via)
            union_all(ids)

    # N+ diffusion inside an N-well is an ohmic well tap.
    dn_labels = layer_labels.get("DN")
    nw_labels = layer_labels.get("NW")
    if dn_labels is not None and nw_labels is not None:
        dn_off, nw_off = layer_offsets["DN"], layer_offsets["NW"]
        cond = (dn_labels > 0) & (nw_labels > 0)
        if cond.any():
            pair_rows = np.column_stack((dn_labels[cond], nw_labels[cond]))
            for dn_local, nw_local in np.unique(pair_rows, axis=0):
                dsu.union(dn_off + int(dn_local), nw_off + int(nw_local))

    # P+ diffusion outside the N-well is a substrate tap.
    dp_labels = layer_labels.get("DP")
    if dp_labels is not None:
        dp_off = layer_offsets["DP"]
        outside_nw = dp_mask & ~nw_mask if nw_mask.size else dp_mask
        tap_ids = np.unique(dp_labels[outside_nw & (dp_labels > 0)])
        for local in tap_ids:
            if int(local) > 0:
                dsu.union(dp_off + int(local), substrate_id)

    # Shared text labels name one electrical node even when drawn in pieces.
    raw_label_ids: dict[int, int] = {}
    for idx, label in enumerate(layout.labels):
        cid = first_component_at(label.x, label.y, _LABEL_QUERY_ORDER)
        if cid is not None:
            raw_label_ids[idx] = dsu.find(cid)
    by_name: dict[str, int] = {}
    for idx, label in enumerate(layout.labels):
        if idx not in raw_label_ids or not label.text:
            continue
        if label.stimulus is not None and label.stimulus.kind == "-":
            continue
        label_key = label.text.strip().casefold()
        if not label_key:
            continue
        root = raw_label_ids[idx]
        if label_key in by_name:
            dsu.union(root, by_name[label_key])
        else:
            by_name[label_key] = root

    # Recompute roots after every union.
    for idx in list(raw_label_ids):
        raw_label_ids[idx] = dsu.find(raw_label_ids[idx])

    # Extract transistors from poly/active crossings.
    raw_transistors: list[dict] = []
    for diff_layer in ("DN", "DP"):
        diff_rects = by_layer.get(diff_layer, [])
        diff_labels = layer_labels.get(diff_layer)
        diff_off = offset_of(diff_layer)
        if not diff_rects or diff_labels is None or diff_off is None:
            continue
        for po in by_layer.get("PO", []):
            for diff in diff_rects:
                ix0 = max(po.x, diff.x)
                iy0 = max(po.y, diff.y)
                ix1 = min(po.x2, diff.x2)
                iy1 = min(po.y2, diff.y2)
                if ix1 <= ix0 or iy1 <= iy0:
                    continue
                iw, ih = ix1 - ix0, iy1 - iy0
                channel = Rect(ix0, iy0, iw, ih, "PO")
                gate_ids = labels_in_rect("PO", channel)
                if not gate_ids:
                    continue
                gate_id = gate_ids[0]
                union_all(gate_ids)
                gate_id = dsu.find(gate_id)

                # Locate active cells immediately beside the channel. Tiled
                # diffusion rectangles are already merged in ``diff_labels``.
                # Try horizontal current first, then vertical; this also
                # handles long-channel devices whose poly is wider than the
                # diffusion strip (for example MosDiode.MSK).
                rx0, rx1 = grid.x_index[ix0], grid.x_index[ix1]
                ry0, ry1 = grid.y_index[iy0], grid.y_index[iy1]
                h_src = _col_label_between(diff_labels, rx0 - 1, ry0, ry1)
                h_drn = _col_label_between(diff_labels, rx1, ry0, ry1)
                v_src = _row_label_between(diff_labels, ry0 - 1, rx0, rx1)
                v_drn = _row_label_between(diff_labels, ry1, rx0, rx1)
                if h_src > 0 and h_drn > 0:
                    horizontal = True
                    src_local, drn_local = h_src, h_drn
                elif v_src > 0 and v_drn > 0:
                    horizontal = False
                    src_local, drn_local = v_src, v_drn
                else:
                    continue
                length = iw if horizontal else ih
                width = ih if horizontal else iw
                src_id = diff_off + int(src_local)
                drn_id = diff_off + int(drn_local)

                if diff_layer == "DN":
                    kind = "nmos"
                    bulk_id = substrate_id
                else:
                    kind = "pmos"
                    nw_ids = labels_in_rect("NW", channel)
                    bulk_id = nw_ids[0] if nw_ids else 0

                raw_transistors.append(
                    {
                        "kind": kind,
                        "layer": diff_layer,
                        "gate": gate_id,
                        "source": src_id,
                        "drain": drn_id,
                        "bulk": bulk_id,
                        "bbox": (ix0, iy0, iw, ih),
                        "length": length,
                        "width": width,
                    }
                )

    # Resolve all roots before naming nets.
    for item in raw_transistors:
        for key in ("gate", "source", "drain", "bulk"):
            if item[key] > 0:
                item[key] = dsu.find(item[key])
    substrate_root = dsu.find(substrate_id)
    for idx in list(raw_label_ids):
        raw_label_ids[idx] = dsu.find(raw_label_ids[idx])

    # Collect roots needed by the netlist and assign readable names.
    used_roots: set[int] = {substrate_root}
    for item in raw_transistors:
        for key in ("gate", "source", "drain", "bulk"):
            if item[key] > 0:
                used_roots.add(item[key])

    label_by_root: dict[int, list[str]] = {}
    roots_with_electrical_label: set[int] = set()
    for idx, root in raw_label_ids.items():
        label = layout.labels[idx]
        if label.stimulus is not None and label.stimulus.kind == "-":
            continue
        if not label.text.strip():
            continue
        roots_with_electrical_label.add(root)
        used_roots.add(root)
        texts = label_by_root.setdefault(root, [])
        if label.text not in texts:
            texts.append(label.text)

    roots_sorted = sorted(used_roots)
    net_name_by_root: dict[int, str] = {}
    used_names: set[str] = set()
    auto_idx = 1
    for root in roots_sorted:
        texts = label_by_root.get(root, [])
        if texts:
            name = texts[0]
            if name in used_names:
                name = f"{name}_{root}"
        else:
            if root == substrate_root:
                name = "VSUB"
            else:
                name = f"net{auto_idx}"
            while name in used_names:
                auto_idx += 1
                name = f"net{auto_idx}"
            auto_idx += 1
        used_names.add(name)
        net_name_by_root[root] = name

    def name_of(cid: int) -> str:
        if cid <= 0:
            return "UNCONNECTED"
        return net_name_by_root.get(dsu.find(cid), "UNCONNECTED")

    # Build passives.
    passives: list[Passive] = []
    for idx, comp in enumerate(layout.components, 1):
        cid = first_component_at(comp.x, comp.y, _LABEL_QUERY_ORDER)
        net = name_of(cid) if cid is not None else "UNCONNECTED"
        kind = {"RST": "R", "CAPA": "C", "SELF": "L"}.get(comp.kind.upper(), comp.kind)
        passives.append(Passive(f"{kind}{idx}", kind, _parse_value(comp.spec), comp.spec, net, comp.x, comp.y))

    # Build transistors with deterministic names and deduplicate identical crossings.
    transistors: list[Transistor] = []
    seen: set[tuple] = set()
    t_idx = 0
    for item in sorted(raw_transistors, key=lambda d: (d["bbox"][1], d["bbox"][0], d["bbox"][2], d["bbox"][3])):
        x, y, w, h = item["bbox"]
        gate = name_of(item["gate"])
        source = name_of(item["source"])
        drain = name_of(item["drain"])
        bulk = name_of(item["bulk"]) if item["bulk"] > 0 else ("VSUB" if item["kind"] == "nmos" else "FLOATING_NWELL")
        transistor_key = (item["kind"], gate, source, drain, bulk, x, y, w, h)
        if transistor_key in seen:
            continue
        seen.add(transistor_key)
        t_idx += 1
        transistors.append(
            Transistor(
                name=f"M{t_idx}",
                kind=item["kind"],
                gate=gate,
                source=source,
                drain=drain,
                bulk=bulk,
                layer=item["layer"],
                x=x,
                y=y,
                w=w,
                h=h,
                length=item["length"],
                width=item["width"],
                lambda_um=lambda_um,
            )
        )

    # Label bindings for simulation and highlighting.
    label_bindings: dict[int, str] = {}
    for idx, root in raw_label_ids.items():
        label_bindings[idx] = name_of(root)

    nets = sorted(
        set(net_name_by_root.values())
        | {t.gate for t in transistors}
        | {t.source for t in transistors}
        | {t.drain for t in transistors}
        | {t.bulk for t in transistors}
        | {p.net for p in passives}
    )
    net_aliases: dict[str, list[str]] = {}
    for root, name in net_name_by_root.items():
        aliases = []
        for idx, r in raw_label_ids.items():
            if dsu.find(r) == root:
                text = layout.labels[idx].text
                if text and text not in aliases:
                    aliases.append(text)
        net_aliases[name] = aliases

    floating: list[str] = []
    warnings: list[str] = []
    for bulk_net in sorted({t.bulk for t in transistors if t.kind == "pmos"}):
        if bulk_net in ("UNCONNECTED", "FLOATING_NWELL"):
            floating.append(bulk_net)
            continue
        well_root = next((r for r, n in net_name_by_root.items() if n == bulk_net), None)
        if well_root is None or well_root not in roots_with_electrical_label:
            floating.append(bulk_net)
    for name in floating:
        warnings.append(f"Floating n-well ({name}): add an N+ well tap to VDD before simulation.")

    return Netlist(
        layout_name=layout.name,
        nets=nets,
        transistors=transistors,
        passives=passives,
        label_bindings=label_bindings,
        net_aliases=net_aliases,
        warning_messages=warnings,
        floating_nwells=floating,
    )


def _col_label_between(labels: np.ndarray, col: int, row0: int, row1: int) -> int:
    if col < 0 or col >= labels.shape[1]:
        return 0
    for row in range(row0, row1):
        v = int(labels[row, col])
        if v > 0:
            return v
    return 0


def _row_label_between(labels: np.ndarray, row: int, col0: int, col1: int) -> int:
    if row < 0 or row >= labels.shape[0]:
        return 0
    for col in range(col0, col1):
        v = int(labels[row, col])
        if v > 0:
            return v
    return 0
