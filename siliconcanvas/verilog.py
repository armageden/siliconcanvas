"""DSCH-style flat Verilog parsing and a small standard-cell layout compiler."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .model import Label, Layout, Rect
from .rules import Technology

GATE_TYPES = {"dreg", "inv", "not", "buf", "and", "nand", "or", "nor", "xor", "xnor", "nmos", "pmos"}

# DSCH writes `gate celltype instance(...)` for some primitives, for example
# `not not1 not11(nA,Clk);`. The type token is optional and ignored.
_GATE_RE = re.compile(
    r"\b(" + "|".join(sorted(GATE_TYPES, key=len, reverse=True)) + r")\s+"
    r"(?:([A-Za-z_]\w*)\s+)?([A-Za-z_]\w*)\s*\(([^;]*?)\)\s*;",
    re.I | re.S,
)


@dataclass
class Gate:
    gate: str
    name: str
    pins: list[str]


@dataclass
class VerilogModule:
    name: str = ""
    ports: list[str] = field(default_factory=list)
    inputs: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    wires: list[str] = field(default_factory=list)
    instances: list[Gate] = field(default_factory=list)


def _split_names(text: str) -> list[str]:
    return [p.strip() for p in text.replace("\n", " ").split(",") if p.strip()]


def parse_verilog(text: str) -> tuple[VerilogModule, list[str]]:
    module = VerilogModule()
    errors: list[str] = []
    clean_lines = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        clean_lines.append(raw.split("//", 1)[0])
    clean = "\n".join(clean_lines)

    header = re.search(r"\bmodule\s+([^\s(]+)\s*\((.*?)\)\s*;", clean, re.S | re.I)
    if not header:
        errors.append("missing module header")
        return module, errors
    module.name = header.group(1)
    module.ports = _split_names(header.group(2))

    for match in re.finditer(r"\b(input|output|wire)\s+([^;]+);", clean, re.I):
        kind = match.group(1).lower()
        names = _split_names(match.group(2))
        target = {"input": module.inputs, "output": module.outputs, "wire": module.wires}[kind]
        target.extend(names)

    expected_pins = {
        "inv": (2, 2),
        "not": (2, 2),
        "buf": (2, 2),
        "and": (3, 5),
        "nand": (3, 5),
        "or": (3, 5),
        "nor": (3, 5),
        "xor": (3, 3),
        "xnor": (3, 3),
        "dreg": (5, 5),
        "nmos": (3, 3),
        "pmos": (3, 3),
    }
    used_spans: list[tuple[int, int]] = []
    for match in _GATE_RE.finditer(clean):
        gate = match.group(1).lower()
        name = match.group(3)
        raw_pins = match.group(4)
        pins = [p.strip() for p in raw_pins.split(",")]
        if not pins:
            pins = [""]
        if any(p == "" for p in pins):
            errors.append(f"{gate} {name}: empty pin name")
        bad = [p for p in pins if p and not re.fullmatch(r"[A-Za-z_]\w*", p)]
        if bad:
            errors.append(f"{gate} {name}: invalid node name {bad[0]!r}")
        low, high = expected_pins[gate]
        if len(pins) < low or len(pins) > high:
            errors.append(f"{gate} {name}: expected {low}..{high} pins, got {len(pins)}")
        module.instances.append(Gate(gate, name, pins))
        used_spans.append(match.span())

    # Reject anything that looks like an unknown primitive instance.
    remainder = clean
    for start, end in sorted(used_spans, reverse=True):
        remainder = remainder[:start] + " " * (end - start) + remainder[end:]
    for match in re.finditer(r"\b([A-Za-z_]\w*)\s+([A-Za-z_]\w*)\s*\(([^;]*)\)\s*;", remainder):
        word = match.group(1).lower()
        if word not in ("module", "input", "output", "wire", "endmodule"):
            errors.append(f"unknown primitive {match.group(1)!r} for instance {match.group(2)}")
    return module, errors


def inverter_cell(tech: Technology) -> tuple[list[Rect], list[Label]]:
    """Return local geometry and labels for a DRC-clean CMOS inverter."""
    lam = tech.lambda_um
    # Template units are lambda. M1 straps are 4 wide and spacing is 4.
    rects = [
        Rect(0, 0, 42, 4, "ME"),
        Rect(0, 50, 42, 4, "ME"),
        Rect(4, 22, 40, 28, "NW"),
        Rect(10, 8, 16, 8, "DN"),
        Rect(10, 28, 16, 16, "DP"),
        Rect(17, 6, 2, 40, "PO"),
        Rect(1, 19, 10, 8, "PO"),
        Rect(9, 22, 10, 2, "PO"),
        Rect(5, 22, 2, 2, "CO"),
        Rect(3, 20, 6, 6, "ME"),
        Rect(12, 11, 2, 2, "CO"),
        Rect(22, 11, 2, 2, "CO"),
        Rect(12, 35, 2, 2, "CO"),
        Rect(22, 35, 2, 2, "CO"),
        Rect(10, 4, 6, 11, "ME"),
        Rect(10, 33, 6, 21, "ME"),
        Rect(20, 9, 6, 30, "ME"),
        # N+ well tap inside the N-well, tied to the VDD rail.
        Rect(32, 40, 6, 8, "DN"),
        Rect(34, 43, 2, 2, "CO"),
        Rect(32, 41, 6, 13, "ME"),
    ]
    labels = [
        Label(6, 23, "in"),
        Label(23, 24, "out"),
        Label(32, 52, "vdd"),
        Label(16, 2, "vss"),
    ]
    _ = lam  # kept in the signature because future templates scale parameters
    return rects, labels


def gate_stack_cell(n: int, inverted: bool, tech: Technology) -> tuple[list[Rect], list[Label]]:
    """Parametric 2..4 input NAND (inverted=True) or NOR layout.

    Inputs are labelled ``in0``..``in{n-1}`` and the output ``out``.
    """
    if n < 2 or n > 4:
        raise ValueError(f"gate input count must be 2..4, got {n}")
    w = 52 + 10 * (n - 2)
    dr = 18 + 10 * n
    rects = [
        Rect(0, 0, w, 4, "ME"),
        Rect(0, 50, w, 4, "ME"),
        Rect(4, 22, w - 4, 28, "NW"),
        Rect(10, 8, dr - 10, 8, "DN"),
        Rect(10, 28, dr - 10, 16, "DP"),
        # N+ well tap tied to VDD.
        Rect(w - 10, 40, 6, 8, "DN"),
        Rect(w - 8, 43, 2, 2, "CO"),
        Rect(w - 10, 41, 6, 13, "ME"),
    ]
    labels = [Label(w // 2, 52, "vdd"), Label(16, 2, "vss")]
    for i in range(n):
        gx = 17 + 10 * i
        row = 58 + 16 * (i % 2)
        rects.append(Rect(gx, 6, 2, row + 8 - 6, "PO"))
        rects.append(Rect(gx - 5, row, 10, 8, "PO"))
        rects.append(Rect(gx - 1, row + 3, 2, 2, "CO"))
        rects.append(Rect(gx - 3, row + 1, 6, 6, "ME"))
        labels.append(Label(gx, row + 4, f"in{i}"))
    if inverted:
        # NAND: NMOS in series, PMOS in parallel.
        rects += [
            Rect(12, 11, 2, 2, "CO"),
            Rect(10, 4, 6, 11, "ME"),
            Rect(dr - 6, 11, 2, 2, "CO"),
            Rect(dr - 8, 9, 6, 6, "ME"),
        ]
        labels.append(Label(dr - 6, 10, "out"))
        for r in range(n + 1):
            cx = 12 + 10 * r
            if r == n:
                cx = dr - 6
            rects.append(Rect(cx, 35, 2, 2, "CO"))
            if r % 2 == 0:
                rects.append(Rect(cx - 2, 33, 6, 21, "ME"))
            else:
                rects.append(Rect(cx - 2, 33, 6, 6, "ME"))
                labels.append(Label(cx - 1, 34, "out"))
    else:
        # NOR: PMOS in series, NMOS in parallel.
        rects += [
            Rect(12, 35, 2, 2, "CO"),
            Rect(10, 33, 6, 21, "ME"),
            Rect(dr - 6, 35, 2, 2, "CO"),
            Rect(dr - 8, 33, 6, 6, "ME"),
        ]
        labels.append(Label(dr - 6, 34, "out"))
        for r in range(n + 1):
            cx = 12 + 10 * r
            if r == n:
                cx = dr - 6
            rects.append(Rect(cx, 11, 2, 2, "CO"))
            if r % 2 == 0:
                rects.append(Rect(cx - 2, 4, 6, 11, "ME"))
            else:
                rects.append(Rect(cx - 2, 9, 6, 6, "ME"))
                labels.append(Label(cx - 1, 10, "out"))
    _ = tech
    return rects, labels


def nand2_cell(tech: Technology) -> tuple[list[Rect], list[Label]]:
    """Local geometry for a 2-input CMOS NAND with a well tap."""
    return gate_stack_cell(2, True, tech)


def nor2_cell(tech: Technology) -> tuple[list[Rect], list[Label]]:
    """Local geometry for a 2-input CMOS NOR with a well tap."""
    return gate_stack_cell(2, False, tech)


def nmos_cell(tech: Technology) -> tuple[list[Rect], list[Label]]:
    """Single nMOS device. Ports: gate, drain, source."""
    rects = [
        Rect(10, 8, 16, 8, "DN"),
        Rect(17, 6, 2, 40, "PO"),
        Rect(1, 19, 10, 8, "PO"),
        Rect(5, 22, 2, 2, "CO"),
        Rect(3, 20, 6, 6, "ME"),
        Rect(12, 11, 2, 2, "CO"),
        Rect(22, 11, 2, 2, "CO"),
        Rect(10, 9, 6, 6, "ME"),
        Rect(20, 9, 6, 6, "ME"),
    ]
    labels = [
        Label(5, 23, "gate"),
        Label(13, 12, "drain"),
        Label(23, 12, "source"),
    ]
    _ = tech
    return rects, labels


def pmos_cell(tech: Technology) -> tuple[list[Rect], list[Label]]:
    """Single pMOS device with an N+ well tap tied to VDD. Ports: gate, drain, source."""
    rects = [
        Rect(4, 22, 40, 28, "NW"),
        Rect(10, 28, 16, 16, "DP"),
        Rect(17, 6, 2, 60, "PO"),
        Rect(1, 19, 10, 8, "PO"),
        Rect(5, 22, 2, 2, "CO"),
        Rect(3, 20, 6, 6, "ME"),
        Rect(12, 35, 2, 2, "CO"),
        Rect(22, 35, 2, 2, "CO"),
        Rect(10, 33, 6, 6, "ME"),
        Rect(20, 33, 6, 6, "ME"),
        Rect(32, 40, 6, 8, "DN"),
        Rect(34, 43, 2, 2, "CO"),
        Rect(32, 41, 6, 13, "ME"),
        Rect(24, 50, 20, 4, "ME"),
    ]
    labels = [
        Label(5, 23, "gate"),
        Label(13, 36, "drain"),
        Label(23, 36, "source"),
        Label(34, 52, "vdd"),
    ]
    _ = tech
    return rects, labels


def _place_block(
    rects: list[Rect],
    labels: list[Label],
    block_rects: list[Rect],
    block_labels: list[Label],
    ox: int,
    oy: int,
    port_names: dict[str, str],
) -> None:
    for r in block_rects:
        rects.append(Rect(r.x + ox, r.y + oy, r.w, r.h, r.layer, r.option))
    for lab in block_labels:
        name = lab.text
        if name in port_names:
            name = port_names[name]
        labels.append(Label(lab.x + ox, lab.y + oy, name))


def _expand_gate(gate: str, name: str, pins: list[str]) -> list[tuple[str, dict[str, str]]]:
    """Expand a parsed gate into primitive blocks supported by the compiler."""
    out = pins[0] if pins else ""
    internal = f"__{name}_n"
    if gate in ("inv", "not"):
        return [("inv", {"in": pins[1], "out": out})]
    if gate == "buf":
        return [
            ("inv", {"in": pins[1], "out": internal}),
            ("inv", {"in": internal, "out": out}),
        ]
    if gate == "nmos":
        return [("nmos", {"drain": pins[0], "source": pins[1], "gate": pins[2]})]
    if gate == "pmos":
        return [("pmos", {"drain": pins[0], "source": pins[1], "gate": pins[2]})]
    if gate in ("nand", "nor", "and", "or"):
        inputs = pins[1:]
        if len(inputs) < 2 or len(inputs) > 4:
            raise ValueError(f"{gate} {name}: expected 2..4 inputs, got {len(inputs)}")
        primitive = "nand" if gate in ("nand", "and") else "nor"
        mapping = {"out": internal if gate in ("and", "or") else out}
        for i, pin in enumerate(inputs):
            mapping[f"in{i}"] = pin
        blocks = [(f"{primitive}{len(inputs)}", mapping)]
        if gate in ("and", "or"):
            blocks.append(("inv", {"in": internal, "out": out}))
        return blocks
    if gate in ("xor", "xnor"):
        if len(pins) != 3:
            raise ValueError(f"{gate} {name}: only 2-input gates are implemented")
        a, b = pins[1], pins[2]
        n1, n2, n3 = f"__{name}_n1", f"__{name}_n2", f"__{name}_n3"
        blocks = [
            ("nand2", {"in0": a, "in1": b, "out": n1}),
            ("nand2", {"in0": a, "in1": n1, "out": n2}),
            ("nand2", {"in0": b, "in1": n1, "out": n3}),
            ("nand2", {"in0": n2, "in1": n3, "out": out if gate == "xor" else internal}),
        ]
        if gate == "xnor":
            blocks.append(("inv", {"in": internal, "out": out}))
        return blocks
    if gate == "dreg":
        # dreg instance(data, reset, clock, q, nq) is a master-slave NAND
        # flip-flop with asynchronous active-high reset. q/nq are cross-coupled
        # feedback nets resolved by the extractor's shared-label rule.
        data, reset, clock, q, nq = pins[0], pins[1], pins[2], pins[3], pins[4]
        nets: dict[str, str] = {}
        for suffix in (
            "nd",
            "nclk",
            "nrst",
            "d1",
            "d2",
            "nd1",
            "d1e",
            "d2e_n",
            "d2e",
            "qm",
            "qmb",
            "s1",
            "s2",
            "ns1",
            "s1e",
            "s2e_n",
            "s2e",
        ):
            nets[suffix] = f"__{name}_{suffix}"
        return [
            ("inv", {"in": data, "out": nets["nd"]}),
            ("inv", {"in": clock, "out": nets["nclk"]}),
            ("inv", {"in": reset, "out": nets["nrst"]}),
            ("nand2", {"in0": data, "in1": nets["nclk"], "out": nets["d1"]}),
            ("nand2", {"in0": nets["nd"], "in1": nets["nclk"], "out": nets["d2"]}),
            ("inv", {"in": nets["d1"], "out": nets["nd1"]}),
            ("nand2", {"in0": nets["nd1"], "in1": nets["nrst"], "out": nets["d1e"]}),
            ("nand2", {"in0": nets["d2"], "in1": nets["nrst"], "out": nets["d2e_n"]}),
            ("inv", {"in": nets["d2e_n"], "out": nets["d2e"]}),
            ("nand2", {"in0": nets["d1e"], "in1": nets["qmb"], "out": nets["qm"]}),
            ("nand2", {"in0": nets["d2e"], "in1": nets["qm"], "out": nets["qmb"]}),
            ("nand2", {"in0": nets["qm"], "in1": clock, "out": nets["s1"]}),
            ("nand2", {"in0": nets["qmb"], "in1": clock, "out": nets["s2"]}),
            ("inv", {"in": nets["s1"], "out": nets["ns1"]}),
            ("nand2", {"in0": nets["ns1"], "in1": nets["nrst"], "out": nets["s1e"]}),
            ("nand2", {"in0": nets["s2"], "in1": nets["nrst"], "out": nets["s2e_n"]}),
            ("inv", {"in": nets["s2e_n"], "out": nets["s2e"]}),
            ("nand2", {"in0": nets["s2e"], "in1": q, "out": nq}),
            ("nand2", {"in0": nets["s1e"], "in1": nq, "out": q}),
        ]
    raise ValueError(f"layout synthesis for gate '{gate}' is not implemented yet")


def _synthesize(inst: Gate) -> list[tuple[str, dict[str, str]]]:
    return _expand_gate(inst.gate, inst.name, inst.pins)


def compile_verilog(module: VerilogModule, tech: Technology) -> Layout:
    """Synthesize primitive gates into a padded row-major layout.

    Each gate block carries net-name labels for its ports. Same-name labels are
    resolved as one electrical net by the extractor, which keeps this compiler
    small; full channel routing remains future work.
    """
    layout = Layout(name=module.name or "compiled", simu_ns=10.0)
    if not module.instances:
        raise ValueError("Verilog module has no primitive instances")

    templates = {
        "inv": inverter_cell(tech),
        "nmos": nmos_cell(tech),
        "pmos": pmos_cell(tech),
    }
    for n in (2, 3, 4):
        templates[f"nand{n}"] = gate_stack_cell(n, True, tech)
        templates[f"nor{n}"] = gate_stack_cell(n, False, tech)

    block_list: list[tuple[str, dict[str, str]]] = []
    for inst in module.instances:
        block_list.extend(_synthesize(inst))

    slot_w, slot_h = 84, 88
    cols = 4
    for i, (template, mapping) in enumerate(block_list):
        block_rects, block_labels = templates[template]
        col, row = i % cols, i // cols
        ox, oy = col * slot_w + 8, row * slot_h + 8
        _place_block(layout.rects, layout.labels, block_rects, block_labels, ox, oy, mapping)
    bounds = layout.geometry_bounds()
    if bounds:
        x0, y0, x1, y1 = bounds
        layout.bbox = (x0 - 4, y0 - 4, (x1 - x0) + 8, (y1 - y0) + 8)
    return layout


def _tokenize_formula(expr: str) -> list[str]:
    tokens: list[str] = []
    i = 0
    while i < len(expr):
        ch = expr[i]
        if ch.isspace():
            i += 1
            continue
        if ch in "().+/=.":
            if ch == ".":
                tokens.append(".")
            else:
                tokens.append(ch)
            i += 1
            continue
        if ch in "'!~":
            tokens.append("'")
            i += 1
            continue
        m = re.match(r"[A-Za-z_]\w*", expr[i:])
        if not m:
            raise ValueError(f"unexpected character {ch!r} in expression")
        tokens.append(m.group(0))
        i += len(m.group(0))
    return tokens


class _FormulaParser:
    """Boolean formula parser for the one-line compiler.

    Grammar (highest to lowest precedence): NOT (``/`` prefix or ``'``
    suffix), AND (``.`` or adjacency), OR (``+``). Parentheses group terms.
    """

    def __init__(self, tokens: list[str]) -> None:
        self.tokens = tokens
        self.pos = 0

    def peek(self) -> str | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self, expected: str | None = None) -> str:
        tok = self.peek()
        if tok is None:
            raise ValueError("unexpected end of expression")
        if expected is not None and tok != expected:
            raise ValueError(f"expected {expected!r}, got {tok!r}")
        self.pos += 1
        return tok

    def parse(self) -> str:
        node = self.parse_or()
        if self.peek() is not None:
            raise ValueError(f"unexpected token {self.peek()!r}")
        return node

    def parse_or(self) -> str:
        node = self.parse_and()
        while self.peek() == "+":
            self.take("+")
            right = self.parse_and()
            node = f"({node}+{right})"
        return node

    def parse_and(self) -> str:
        node = self.parse_unary()
        while True:
            tok = self.peek()
            if tok == ".":
                self.take(".")
                right = self.parse_unary()
                node = f"({node}.{right})"
            elif tok is not None and tok not in ("+", ")", "'"):
                # Implicit AND: `ab` means `a.b`.
                right = self.parse_unary()
                node = f"({node}.{right})"
            else:
                break
        return node

    def parse_unary(self) -> str:
        tok = self.peek()
        if tok in ("/", "'", "!", "~"):
            self.take()
            return f"not({self.parse_unary()})"
        node = self.parse_primary()
        while self.peek() == "'":
            self.take("'")
            node = f"not({node})"
        return node

    def parse_primary(self) -> str:
        tok = self.take()
        if tok == "(":
            node = self.parse_or()
            self.take(")")
            return node
        if tok in (".", "+", ")", "="):
            raise ValueError(f"unexpected token {tok!r}")
        return tok


def _parse_formula(text: str) -> tuple[str, str]:
    if "=" not in text:
        raise ValueError("expected NAME=EXPRESSION")
    name, expr = text.split("=", 1)
    name = name.strip()
    if not name:
        raise ValueError("missing output name")
    if not re.fullmatch(r"[A-Za-z_]\w*", name):
        raise ValueError(f"invalid output name {name!r}")
    expr = expr.strip()
    if not expr:
        raise ValueError("missing expression after '='")
    if expr.startswith("/"):
        expr = "/" + expr[1:]
    tokens = _tokenize_formula(expr)
    ast = _FormulaParser(tokens).parse()
    return name, ast


def _expr_to_layout(output: str, ast: str, tech: Technology) -> Layout:
    """Turn a parsed formula AST into a NAND/NOR/INV netlist and compile it."""
    instances: list[Gate] = []
    counter = [0]

    def new_wire(prefix: str = "w") -> str:
        counter[0] += 1
        return f"__{prefix}{counter[0]}"

    def add(gate: str, pins: list[str]) -> None:
        instances.append(Gate(gate, f"i{len(instances) + 1}", pins))

    def split_top(inner: str) -> tuple[str, int] | None:
        """Find the lowest-precedence top-level operator: OR before AND."""
        depth = 0
        and_pos = -1
        for i, ch in enumerate(inner):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            elif depth == 0 and ch == "+" and i > 0:
                return "+", i
            elif depth == 0 and ch == "." and i > 0 and and_pos < 0:
                and_pos = i
        return (".", and_pos) if and_pos >= 0 else None

    def build(node: str) -> str:
        """Return the net name that carries ``node``'s value."""
        node = node.strip()
        if node.startswith("not(") and node.endswith(")"):
            inner = build(node[4:-1])
            out = new_wire()
            add("not", [out, inner])
            return out
        if node.startswith("(") and node.endswith(")"):
            inner = node[1:-1]
            split = split_top(inner)
            if split is not None:
                op, pos = split
                left = build(inner[:pos])
                right = build(inner[pos + 1 :])
                raw = new_wire()
                add("nand" if op == "." else "nor", [raw, left, right])
                inv = new_wire()
                add("not", [inv, raw])
                return inv
            return build(inner)
        return node

    value = build(ast)
    if value != output:
        # Rename the root net to the requested output name.
        if not value.startswith("__"):
            add("buf", [output, value])
        else:
            for inst in instances:
                inst.pins = [output if p == value else p for p in inst.pins]
    module = VerilogModule(name="compiled", instances=instances)
    return compile_verilog(module, tech)


def compile_boolean(text: str, tech: Technology) -> Layout:
    """Compile a one-line boolean formula such as ``out=/(a.b)``.

    Supports AND (``.``), OR (``+``), NOT (prefix ``/`` or suffix ``'``),
    parentheses, and any nesting of those operators.
    """
    output, ast = _parse_formula(text)
    return _expr_to_layout(output, ast, tech)
