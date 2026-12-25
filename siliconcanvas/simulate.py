"""Small transient circuit simulator for extracted layouts.

The model is a compact, symmetric Shichman-Hodges MOSFET with body effect.
It is intentionally modest: it is aimed at teaching and at verifying extracted
connectivity, not at replacing a foundry-grade BSIM/SPICE simulator.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .extract import Netlist, extract_netlist
from .model import Layout
from .rules import Technology


class SimulationError(RuntimeError):
    pass


@dataclass
class Source:
    kind: str
    net: str
    args: tuple[float, ...]
    label: str = ""

    def value(self, t_ns: float) -> float:
        if self.kind == "1":
            return self.args[0] / 1000.0 if self.args else 1.0
        if self.kind == "0":
            return 0.0
        if self.kind == "2":
            # Arbitrary DC supply used by layouts such as VReg.MSK ($2 high low).
            return self.args[0] / 1000.0 if self.args else 0.0
        if self.kind.lower() == "c":
            high = self.args[0] / 1000.0 if len(self.args) > 0 else 1.0
            low = self.args[1] / 1000.0 if len(self.args) > 1 else 0.0
            times = list(self.args[2:6])
            if len(times) < 4:
                times += [0.5, 0.55, 1.05, 1.10][len(times) :]
            t1, t2, t3, t4 = times[:4]
            if not (0 <= t1 <= t2 <= t3 <= t4) or t4 <= 0:
                t1, t2, t3, t4 = 0.5, 0.55, 1.05, 1.10
            phase = t_ns % t4
            if phase < t1:
                return low
            if phase < t2:
                span = t2 - t1
                return low + (high - low) * ((phase - t1) / span if span > 0 else 1.0)
            if phase < t3:
                return high
            span = t4 - t3
            return high + (low - high) * ((phase - t3) / span if span > 0 else 1.0)
        if self.kind.lower() == "s":
            amp = self.args[0] / 1000.0 if len(self.args) > 0 else 0.0
            offset = self.args[1] / 1000.0 if len(self.args) > 1 else 0.0
            freq_mhz = self.args[2] if len(self.args) > 2 else 0.0
            phase_deg = self.args[3] if len(self.args) > 3 else 0.0
            return offset + amp * math.sin(2 * math.pi * freq_mhz * 1e6 * t_ns * 1e-9 + math.radians(phase_deg))
        if self.kind.lower() == "w":
            high = self.args[0] / 1000.0 if len(self.args) > 0 else 1.0
            low = self.args[1] / 1000.0 if len(self.args) > 1 else 0.0
            count = int(self.args[2]) if len(self.args) > 2 else 0
            pairs = self.args[3 : 3 + 2 * count]
            state = 0.0
            for i in range(0, len(pairs) - 1, 2):
                if t_ns >= pairs[i]:
                    state = pairs[i + 1]
                else:
                    break
            return high if state >= 0.5 else low
        return 0.0

    def visible(self) -> bool:
        return self.kind.lower() in ("c", "s", "w", "v", "1", "0", "2")


@dataclass
class SimulationResult:
    time_ns: np.ndarray
    voltages: dict[str, np.ndarray]
    plot_nets: list[str]
    warnings: list[str] = field(default_factory=list)
    converged: bool = True
    timestep_ns: float = 0.0
    source_nets: list[str] = field(default_factory=list)

    def to_dat(self, title: str = "SiliconCanvas simulation") -> str:
        names = self.plot_nets or list(self.voltages)
        lines = [
            f"* {title}",
            f"* time step: {self.timestep_ns:g} ns",
            "* Time(ns) " + " ".join(f"V({n})" for n in names),
        ]
        for i, t in enumerate(self.time_ns):
            vals = " ".join(f"{self.voltages[n][i]:.6g}" for n in names)
            lines.append(f"{t:.6g} {vals}")
        return "\n".join(lines) + "\n"

    def write_dat(self, path: str | Path, title: str = "SiliconCanvas simulation") -> None:
        Path(path).write_text(self.to_dat(title), encoding="utf-8")

    def to_csv(self) -> str:
        names = self.plot_nets or list(self.voltages)
        lines = ["time_ns," + ",".join(names)]
        for i, t in enumerate(self.time_ns):
            vals = ",".join(f"{self.voltages[n][i]:.6g}" for n in names)
            lines.append(f"{t:.6g},{vals}")
        return "\n".join(lines) + "\n"

    def write_csv(self, path: str | Path) -> None:
        Path(path).write_text(self.to_csv(), encoding="utf-8")

    def to_dict(self) -> dict:
        return {
            "time_ns": [round(float(v), 6) for v in self.time_ns],
            "plot_nets": self.plot_nets,
            "warnings": self.warnings,
            "converged": self.converged,
            "timestep_ns": self.timestep_ns,
            "voltages": {k: [round(float(x), 6) for x in v] for k, v in self.voltages.items()},
        }


def _source_from_label(kind: str, args_raw: tuple[str, ...]) -> Source | None:
    kind_l = kind.lower()
    if kind_l in ("-", "v", ""):
        return None
    nums: list[float] = []
    for raw in args_raw:
        try:
            nums.append(float(raw))
        except ValueError:
            break
    return Source(kind, "", tuple(nums))


def collect_sources(layout: Layout, netlist: Netlist) -> tuple[list[Source], list[str], dict[str, Source]]:
    sources: list[Source] = []
    warnings: list[str] = []
    by_net: dict[str, Source] = {}
    for idx, label in enumerate(layout.labels):
        if label.stimulus is None:
            continue
        src = _source_from_label(label.stimulus.kind, label.stimulus.args)
        if src is None:
            continue
        net = netlist.label_bindings.get(idx)
        if not net or net == "UNCONNECTED":
            warnings.append(f"Source on label '{label.text}' is not connected to a net.")
            continue
        src.net = net
        src.label = label.text
        if net in by_net and by_net[net].value(0.0) != src.value(0.0):
            warnings.append(f"Multiple sources on net '{net}'; using the later one.")
        by_net[net] = src
    # Preserve deterministic order by net name.
    for net in sorted(by_net):
        sources.append(by_net[net])
    return sources, warnings, by_net


def _model_params(tech: Technology) -> tuple[dict[str, float], dict[str, float]]:
    n = tech.model_params("NMOS", "first")
    p = tech.model_params("PMOS", "first")
    return n, p


def _model_set(tech: Technology) -> dict[str, Any]:
    """Resolve the active model parameters for a technology."""
    nmodel, pmodel = _model_params(tech)
    vto_n = nmodel.get("l3vto", nmodel.get("vto", nmodel.get("vtor", 0.35)))
    kp_n = nmodel.get("l3kp", nmodel.get("kp", nmodel.get("betsq", 150e-6)))
    gamma_n = nmodel.get("l3gamma", nmodel.get("gamma", nmodel.get("gamo", 0.2)))
    phi_n = nmodel.get("l3phi", nmodel.get("phi", 0.6))
    theta_n = nmodel.get("l3theta", 0.0)
    vto_p = pmodel.get("l3vto", pmodel.get("vto", pmodel.get("vtor", -0.35)))
    kp_p = pmodel.get("l3kp", pmodel.get("kp", pmodel.get("betsq", 80e-6)))
    gamma_p = pmodel.get("l3gamma", pmodel.get("gamma", pmodel.get("gamo", 0.2)))
    phi_p = pmodel.get("l3phi", pmodel.get("phi", 0.6))
    theta_p = pmodel.get("l3theta", 0.0)
    if vto_n <= 0:
        vto_n = 0.35
    if vto_p == 0:
        vto_p = -0.35
    return {
        "nmodel": nmodel,
        "pmodel": pmodel,
        "vto_n": vto_n,
        "kp_n": kp_n,
        "gamma_n": gamma_n,
        "phi_n": phi_n,
        "theta_n": theta_n,
        "vto_p": vto_p,
        "kp_p": kp_p,
        "gamma_p": gamma_p,
        "phi_p": phi_p,
        "theta_p": theta_p,
        "lam": 0.04,
    }


# The legacy MOS option combo lists "High speed MOS", "Low leakage MOS",
# "High voltage MOS", "Regular" (0..3). In the .rul files these correspond to
# model families 2, 1, 3, 4: l3k2p/l3v2to (high speed), l3kp/l3vto (low
# leakage), l3k3p/l3v3to (high voltage), l3k4p/l3v4to (regular).
MOS_OPTION_NAMES: dict[int, str] = {
    0: "high speed",
    1: "low leakage",
    2: "high voltage",
    3: "regular",
}
MOS_OPTION_FAMILY: dict[int, str] = {0: "2", 1: "", 2: "3", 3: "4"}


def _device_family(trans, layout: Layout) -> str:
    """Pick the model family suffix for a transistor from any covering OP rect."""
    cx = trans.x + trans.w / 2.0
    cy = trans.y + trans.h / 2.0
    for r in layout.rects:
        if r.layer != "OP":
            continue
        if r.x <= cx <= r.x2 and r.y <= cy <= r.y2 and r.option is not None:
            return MOS_OPTION_FAMILY.get(int(r.option), "")
    return ""


def _mos_current(
    kind: str,
    v_high: float,
    v_low: float,
    v_g: float,
    v_b: float,
    wl: float,
    vto: float,
    kp: float,
    gamma: float,
    phi: float,
    lam: float = 0.04,
    theta: float = 0.0,
) -> tuple[float, float, float, float, float]:
    """Return I(high->low) and partials wrt high, low, gate, bulk.

    ``theta`` is the Level 3 mobility degradation coefficient (per volt). The
    model keeps the source as the low-voltage terminal for NMOS and the
    high-voltage terminal for PMOS, which makes Vds non-negative for both.
    """
    vds = v_high - v_low
    # Guard the depletion sqrt against forward body bias; phi is normally 0.2-0.7 V.
    min_root_arg = max(0.05, phi * 0.25)
    if kind == "nmos":
        vbs = v_b - v_low
        # Reverse body bias (vbs < 0) raises Vth: root = sqrt(phi - vbs).
        root = math.sqrt(max(phi - vbs, min_root_arg))
        vth = vto + gamma * (root - math.sqrt(max(phi, 1e-6)))
        vov = (v_g - v_low) - vth
        dth_dvb = -gamma / (2.0 * root)
        dvov_dvh = 0.0
        dvov_dvl = -1.0 + dth_dvb
        dvov_dvg = 1.0
        dvov_dvb = -dth_dvb
    else:
        vbs = v_b - v_high
        # For PMOS the body is normally at the positive rail, so v_b - v_high is
        # a reverse body bias and increases the depletion charge.
        root = math.sqrt(max(phi + vbs, min_root_arg))
        vth_abs = abs(vto) + gamma * (root - math.sqrt(max(phi, 1e-6)))
        vov = (v_high - v_g) - vth_abs
        dth_abs_dvb = gamma / (2.0 * root)
        dvov_dvh = 1.0 + dth_abs_dvb
        dvov_dvl = 0.0
        dvov_dvg = -1.0
        dvov_dvb = -dth_abs_dvb

    if vov <= 0.0 or vds < 0.0:
        return 0.0, 0.0, 0.0, 0.0, 0.0
    if theta > 0.0:
        denom = 1.0 + theta * vov
        inv = 1.0 / denom
        dinv = -theta * inv * inv
    else:
        inv, dinv = 1.0, 0.0

    k = kp * wl
    if vds < vov:
        raw = k * (vov * vds - 0.5 * vds * vds)
        draw_dvov = k * vds
        draw_dvds = k * (vov - vds)
    else:
        raw = 0.5 * k * vov * vov
        draw_dvov = k * vov
        draw_dvds = 0.0
    base = raw * inv
    dbase_dvov = draw_dvov * inv + raw * dinv
    i = base * (1.0 + lam * vds)
    f_vov = dbase_dvov * (1.0 + lam * vds)
    f_vds = draw_dvds * inv * (1.0 + lam * vds) + base * lam
    d_vh = f_vov * dvov_dvh + f_vds
    d_vl = f_vov * dvov_dvl - f_vds
    d_vg = f_vov * dvov_dvg
    d_vb = f_vov * dvov_dvb
    return i, d_vh, d_vl, d_vg, d_vb


def simulate(
    layout: Layout,
    tech: Technology,
    netlist: Netlist | None = None,
    dt_ns: float | None = None,
    max_steps: int = 1500,
    tie_floating_nwells: bool = True,
    node_cap_f: float = 20.0,
    progress: Callable[[int, int], None] | None = None,
    tstop_ns: float | None = None,
) -> SimulationResult:
    if netlist is None:
        netlist = extract_netlist(layout, tech.lambda_um)
    sources, warnings, source_by_net = collect_sources(layout, netlist)
    warnings = list(netlist.warning_messages) + warnings

    special = {"", "UNCONNECTED", "FLOATING_NWELL", "VSUB"}
    core_nets = [net_name for net_name in netlist.nets if net_name not in special]
    # Make sure every referenced terminal/source exists in the variable list.
    for t in netlist.transistors:
        for terminal in (t.gate, t.source, t.drain, t.bulk):
            if terminal not in special and terminal not in core_nets:
                core_nets.append(terminal)
    for s in sources:
        if s.net not in special and s.net not in core_nets:
            core_nets.append(s.net)
    idx = {name: i for i, name in enumerate(core_nets)}
    n_nodes = len(core_nets)
    n_sources = len(sources)
    n_vars = n_nodes + n_sources
    if n_nodes == 0:
        return SimulationResult(np.array([0.0]), {}, [], warnings, True, 0.0, [])

    # Choose the highest DC supply for floating n-wells.
    vdd_net = None
    best_v = -1.0
    for s in sources:
        if s.kind == "1":
            v = s.value(0.0)
            if v > best_v:
                best_v, vdd_net = v, s.net
    if vdd_net is None:
        for candidate in core_nets:
            if candidate.casefold() in ("vdd", "vcc", "avdd", "dvdd"):
                vdd_net = candidate
                break
    if tie_floating_nwells and netlist.floating_nwells:
        for floating_net in netlist.floating_nwells:
            warnings.append(
                f"Tying floating n-well '{floating_net}' to {vdd_net or 'the highest supply'} for simulation."
            )

    model = _model_set(tech)
    nmodel, pmodel = model["nmodel"], model["pmodel"]
    vto_n, kp_n, gamma_n, phi_n, theta_n = (
        model["vto_n"],
        model["kp_n"],
        model["gamma_n"],
        model["phi_n"],
        model["theta_n"],
    )
    vto_p, kp_p, gamma_p, phi_p, theta_p = (
        model["vto_p"],
        model["kp_p"],
        model["gamma_p"],
        model["phi_p"],
        model["theta_p"],
    )
    # Per-device MOS option families from the technology file (MOS1..MOS4).
    # The option layer attached to a device selects a family by index. The
    # binary exports these as N1..N4/P1..P4 (see docs/REVERSE_ENGINEERING.md).

    def node_of(name: str) -> int:
        return idx.get(name, -1)

    def bulk_node(trans) -> int:
        bulk = trans.bulk
        if trans.kind == "pmos" and tie_floating_nwells and bulk in netlist.floating_nwells and vdd_net:
            bulk = vdd_net
        return node_of(bulk)

    passive_nodes = {net_name: node_of(net_name) for net_name in core_nets}

    simu_ns = (
        float(tstop_ns)
        if tstop_ns is not None and tstop_ns > 0
        else (float(layout.simu_ns) if layout.simu_ns > 0 else 2.0)
    )
    default_dt_ps = max(tech.delta_t_ps, 1.0)
    if dt_ns is None:
        dt_from_rule = simu_ns * 1000.0 / default_dt_ps
        if dt_from_rule > max_steps:
            dt_ns = simu_ns / max_steps
        else:
            # Keep enough resolution for the fastest clock edge.
            dt_ns = simu_ns / max(1, min(max_steps, int(math.ceil(dt_from_rule))))
    if dt_ns <= 0:
        dt_ns = simu_ns / max(1, max_steps)
    steps = max(1, min(max_steps, int(math.ceil(simu_ns / dt_ns))))
    times = np.linspace(0.0, simu_ns, steps + 1)
    dt_s = (times[1] - times[0]) * 1e-9 if len(times) > 1 else 1e-12

    # Build linear passive contributions as (n1, n2, G) with n2=-1 for ground.
    passives: list[tuple[int, int, float]] = []
    for passive in netlist.passives:
        passive_node = passive_nodes.get(passive.net, -1)
        if passive_node < 0 or passive.value is None:
            continue
        if passive.kind == "R" and passive.value > 0:
            passives.append((passive_node, -1, 1.0 / passive.value))
        elif passive.kind == "C" and passive.value > 0:
            # CAPA values in MSK are in femtofarads.
            passives.append((passive_node, -1, passive.value * 1e-15 / dt_s))
        # Inductors are intentionally omitted; see README limitations.

    # Nodal parasitic capacitance (fF). 20 fF is on the order of a gate plus
    # junction capacitance for 0.12 um CMOS and keeps the Newton iteration well
    # conditioned; smaller values can make positive-feedback nodes diverge.
    gmin = 1e-12
    g_cap = node_cap_f * 1e-15 / dt_s

    # Per-transistor node indices and model selection.
    devices = []
    for tr in netlist.transistors:
        dn = node_of(tr.drain)
        sn = node_of(tr.source)
        gn = node_of(tr.gate)
        bn = bulk_node(tr)
        wl = max(tr.width, 1) / max(tr.length, 1)
        family = _device_family(tr, layout)
        if tr.kind == "nmos":
            params = (
                nmodel.get(f"l3v{family}to", vto_n),
                nmodel.get(f"l3k{family}p", kp_n),
                gamma_n,
                phi_n,
                theta_n,
            )
        else:
            params = (
                pmodel.get(f"l3v{family}to", vto_p),
                pmodel.get(f"l3k{family}p", kp_p),
                gamma_p,
                phi_p,
                theta_p,
            )
        devices.append((tr.kind, dn, sn, gn, bn, wl, params))

    def assemble(
        vec: np.ndarray, src_vals: list[float], prev: np.ndarray, want_jac: bool = True, include_cap: bool = True
    ):
        F = np.zeros(n_vars, dtype=float)
        J = np.zeros((n_vars, n_vars), dtype=float) if want_jac else np.zeros((1, 1), dtype=float)
        for i in range(n_nodes):
            F[i] += gmin * vec[i]
            if include_cap:
                F[i] += g_cap * (vec[i] - prev[i])
            if want_jac:
                J[i, i] += gmin + (g_cap if include_cap else 0.0)
        for n1, n2, G in passives:
            if n1 >= 0:
                F[n1] += G * (vec[n1] - (prev[n1] if n2 < 0 else 0.0))
                if want_jac:
                    J[n1, n1] += G
            if n2 >= 0:
                F[n2] += G * (vec[n2] - prev[n2])
                if want_jac:
                    J[n2, n2] += G
        for j, s in enumerate(sources):
            source_node = node_of(s.net)
            b = n_nodes + j
            if source_node >= 0:
                F[source_node] += vec[b]
                if want_jac:
                    J[source_node, b] += 1.0
            F[b] = (vec[source_node] if source_node >= 0 else 0.0) - src_vals[j]
            if want_jac and source_node >= 0:
                J[b, source_node] += 1.0
        for kind, dn, sn, gn, bn, wl, params in devices:
            vd = vec[dn] if dn >= 0 else 0.0
            vs = vec[sn] if sn >= 0 else 0.0
            vg = vec[gn] if gn >= 0 else 0.0
            vb = vec[bn] if bn >= 0 else 0.0
            if vd >= vs:
                high_n, low_n, vh, vl = dn, sn, vd, vs
            else:
                high_n, low_n, vh, vl = sn, dn, vs, vd
            vto, kp, gamma, phi, theta = params
            current, dIh, dIl, dIg, dIb = _mos_current(kind, vh, vl, vg, vb, wl, vto, kp, gamma, phi, theta=theta)
            if high_n >= 0:
                F[high_n] += current
            if low_n >= 0:
                F[low_n] -= current
            if want_jac:
                terms = ((high_n, dIh), (low_n, dIl), (gn, dIg), (bn, dIb))
                for row, sign in ((high_n, 1.0), (low_n, -1.0)):
                    if row < 0:
                        continue
                    for col, deriv in terms:
                        if col >= 0 and deriv != 0.0:
                            J[row, col] += sign * deriv
        return F, J

    def newton_solve(
        guess: np.ndarray, src_vals: list[float], prev: np.ndarray, include_cap: bool = True, max_iter: int = 100
    ) -> tuple[np.ndarray, bool]:
        vec = guess.copy()
        for _ in range(max_iter):
            F, J = assemble(vec, src_vals, prev, want_jac=True, include_cap=include_cap)
            try:
                delta = np.linalg.solve(J, -F)
            except np.linalg.LinAlgError:
                J += np.eye(n_vars) * 1e-9
                try:
                    delta = np.linalg.solve(J, -F)
                except np.linalg.LinAlgError:
                    return vec, False
            if not np.all(np.isfinite(delta)):
                return vec, False
            node_d = delta[:n_nodes]
            max_d = float(np.max(np.abs(node_d))) if n_nodes else 0.0
            if max_d < 1e-7:
                vec += delta
                return vec, True
            norm_f = float(np.dot(F, F))
            # Fast path: accept the full Newton step when it lowers the residual.
            # The scale tolerance keeps floating-point noise from rejecting a
            # step that has already reached the numerical floor.
            trial = vec + delta
            F_trial, _ = assemble(trial, src_vals, prev, want_jac=False, include_cap=include_cap)
            norm_trial = float(np.dot(F_trial, F_trial))
            if norm_trial < norm_f or norm_trial <= 1e-24:
                vec = trial
                if norm_trial <= 1e-24 and max_d < 1e-4:
                    return vec, True
                continue
            # Backtracking line search on the residual norm. This keeps the
            # iteration monotone across switching edges and in latches where
            # a plain step can cycle between two states.
            alpha = 1.0
            accepted = False
            for _ in range(40):
                alpha *= 0.5
                trial = vec + alpha * delta
                F_trial, _ = assemble(trial, src_vals, prev, want_jac=False, include_cap=include_cap)
                norm_trial = float(np.dot(F_trial, F_trial))
                if norm_trial < norm_f or norm_trial <= 1e-24:
                    accepted = True
                    break
            if not accepted:
                vec = vec + alpha * delta
                break
            vec = trial
            if norm_trial <= 1e-24 and max_d * alpha < 1e-4:
                return vec, True
        return vec, False

    x = np.zeros(n_vars, dtype=float)
    voltages = np.zeros((n_nodes, len(times)), dtype=float)
    converged = True
    failed_steps: list[float] = []

    # DC operating point at t=0 gives a stable starting state for the first
    # transient step, which avoids the stiff jump from all-zero nodes. Some
    # circuits (cross-coupled latches, negative-resistance structures) have
    # non-physical roots when started from 0 V, so try a few initial guesses
    # and keep the first solution inside the supply range.
    src0 = [s.value(float(times[0])) for s in sources]
    dc_hi = max([0.0] + [v for v in src0])
    dc_lo = min([0.0] + [v for v in src0])
    margin = 0.25
    dc_ok = False
    best_fallback = None
    best_violation = float("inf")
    for guess_level in (dc_hi, 0.0, (dc_hi + dc_lo) / 2.0):
        trial_x = np.zeros(n_vars, dtype=float)
        trial_x[:n_nodes] = guess_level
        for j, s in enumerate(sources):
            node = node_of(s.net)
            if node >= 0:
                trial_x[node] = src0[j]
        cand, ok = newton_solve(trial_x, src0, trial_x, include_cap=False)
        vals = cand[:n_nodes]
        violation = 0.0
        if n_nodes:
            violation = max(
                0.0,
                dc_lo - margin - float(vals.min()),
                float(vals.max()) - (dc_hi + margin),
            )
        if ok and violation <= 0.0:
            x = cand
            dc_ok = True
            break
        if np.all(np.isfinite(cand)) and violation < best_violation:
            best_violation = violation
            best_fallback = cand
    if not dc_ok:
        # No valid DC root found; start transient from the clamped fallback that
        # was closest to the supply range so the capacitance term stabilizes
        # the first step.
        if best_fallback is not None:
            cand = best_fallback.copy()
            if n_nodes:
                cand[:n_nodes] = np.clip(cand[:n_nodes], dc_lo - margin, dc_hi + margin)
            x = cand
        for j, s in enumerate(sources):
            node = node_of(s.net)
            if node >= 0:
                x[node] = src0[j]
    prev_x = x.copy()

    def solve_span(
        x_start: np.ndarray, x_prev: np.ndarray, t0: float, t1: float, depth: int = 0
    ) -> tuple[np.ndarray, bool]:
        """Solve one time step, subdividing when Newton fails.

        A failed step is retried as two half steps (up to a small recursion
        depth) so stiff switching events converge without changing the output
        time grid.
        """
        nonlocal g_cap
        src_vals = [s.value(float(t1)) for s in sources]
        guess = x_start.copy()
        for j, s in enumerate(sources):
            node = node_of(s.net)
            if node >= 0:
                guess[node] = src_vals[j]
        saved = g_cap
        g_cap = node_cap_f * 1e-15 / max(1e-30, (t1 - t0) * 1e-9)
        x_new, ok = newton_solve(guess, src_vals, x_prev, include_cap=True)
        g_cap = saved
        if ok or depth >= 3:
            return x_new, ok
        mid = 0.5 * (t0 + t1)
        x_mid, ok1 = solve_span(x_start, x_prev, t0, mid, depth + 1)
        x_end, ok2 = solve_span(x_mid, x_mid, mid, t1, depth + 1)
        return x_end, ok1 and ok2

    for step, t_ns in enumerate(times):
        t_prev = float(times[step - 1]) if step > 0 else float(t_ns)
        x_new, step_conv = solve_span(x, prev_x, t_prev, float(t_ns))
        x = x_new
        if not step_conv:
            converged = False
            failed_steps.append(float(t_ns))
        voltages[:, step] = x[:n_nodes]
        prev_x = x.copy()
        if progress is not None:
            progress(step + 1, len(times))

    if failed_steps:
        first = failed_steps[0]
        last = failed_steps[-1]
        warnings.append(
            f"Newton iteration did not fully converge at {len(failed_steps)} step(s) "
            f"(first t={first:.4g} ns, last t={last:.4g} ns)."
        )
    out_voltages = {name: voltages[i, :].copy() for i, name in enumerate(core_nets)}

    # Plot labeled nets (probes, sources, and plain named outputs), else all nets.
    plot: list[str] = []
    for lab_idx, label in enumerate(layout.labels):
        if label.stimulus is not None and label.stimulus.kind == "-":
            continue
        if not label.text.strip():
            continue
        net = netlist.label_bindings.get(lab_idx)
        if net and net in out_voltages and net not in plot:
            plot.append(net)
    if not plot:
        plot = list(core_nets)

    return SimulationResult(
        time_ns=times,
        voltages=out_voltages,
        plot_nets=plot,
        warnings=warnings,
        converged=converged,
        timestep_ns=float(times[1] - times[0]) if len(times) > 1 else 0.0,
        source_nets=sorted(source_by_net),
    )


def export_spice(
    layout: Layout,
    tech: Technology,
    netlist: Netlist | None = None,
    title: str | None = None,
    node_cap_f: float = 0.0,
) -> str:
    """Export an extracted layout as a SPICE deck using Level 3 MOS models.

    The model families and parameter names mirror the deck the legacy
    application exports: N1..N4 for NMOS and P1..P4 for PMOS, selected by the
    option layer (MOS1 low leakage, MOS2 high speed, MOS3 high voltage,
    MOS4 regular). The deck format is plain SPICE and can be run with ngspice.
    """
    if netlist is None:
        netlist = extract_netlist(layout, tech.lambda_um)
    sources, _, _ = collect_sources(layout, netlist)
    nmodel, pmodel = _model_params(tech)
    lines: list[str] = [
        f"* SiliconCanvas SPICE export of {layout.name}",
        "* " + (title or "IC Technology: " + tech.name),
    ]

    def model_line(kind: str, family: int) -> str:
        suffix = {1: "", 2: "2", 3: "3", 4: "4"}[family]
        mod = nmodel if kind == "nmos" else pmodel
        vto = mod.get(f"l3v{suffix}to", mod.get("l3vto", mod.get("vto", 0.35 if kind == "nmos" else -0.35)))
        kp = mod.get(f"l3k{suffix}p", mod.get("l3kp", mod.get("kp", 200e-6 if kind == "nmos" else 100e-6)))
        gamma = mod.get("l3gamma", mod.get("gamma", 0.2))
        phi = mod.get("l3phi", mod.get("phi", 0.6))
        theta = mod.get("l3theta", 0.0)
        kappa = mod.get("l3kappa", 0.0)
        ld = mod.get("l3ld", 0.0)
        vmax = mod.get("l3vmax", 0.0)
        prefix = "N" if kind == "nmos" else "P"
        # The .rul l3ld value is in micrometers; SPICE expects meters. Clamp it
        # so 2*LD stays well below the 0.12 um channel length.
        safe_ld_m = min(max(ld, 0.0) * 1e-6, 0.02e-6)
        return (
            f".MODEL {prefix}{family} {kind.upper()} LEVEL=3 VTO={vto:g} KP={kp:g} "
            f"GAMMA={gamma:g} PHI={phi:g} THETA={theta:g} KAPPA={kappa:g} "
            f"LD={safe_ld_m:g} VMAX={vmax:g}"
        )

    for family in range(1, 5):
        lines.append(model_line("nmos", family))
    for family in range(1, 5):
        lines.append(model_line("pmos", family))

    # Sources.
    used_names: set[str] = set()
    for j, s in enumerate(sources):
        name = "V" + (s.net if s.net and s.net[0].isalpha() else f"n{j}")
        while name.lower() in used_names:
            name += "_"
        used_names.add(name.lower())
        if s.kind == "1":
            lines.append(f"{name} {s.net} 0 DC {s.value(0.0):g}")
        elif s.kind == "0":
            lines.append(f"{name} {s.net} 0 DC 0")
        elif s.kind == "2":
            lines.append(f"{name} {s.net} 0 DC {s.value(0.0):g}")
        elif s.kind.lower() == "c":
            high = s.args[0] / 1000.0 if len(s.args) > 0 else 1.0
            low = s.args[1] / 1000.0 if len(s.args) > 1 else 0.0
            times = list(s.args[2:6])
            if len(times) < 4:
                times += [0.5, 0.55, 1.05, 1.10][len(times) :]
            t1, t2, t3, t4 = times[:4]
            if not (0 <= t1 <= t2 <= t3 <= t4) or t4 <= 0:
                t1, t2, t3, t4 = 0.5, 0.55, 1.05, 1.10
            delay, rise = t1 * 1e-9, max(1e-12, (t2 - t1) * 1e-9)
            fall = max(1e-12, (t4 - t3) * 1e-9)
            width = max(1e-12, (t3 - t2) * 1e-9)
            period = t4 * 1e-9
            lines.append(f"{name} {s.net} 0 PULSE({low:g} {high:g} {delay:g} {rise:g} {fall:g} {width:g} {period:g})")
        elif s.kind.lower() == "s":
            amp = s.args[0] / 1000.0 if len(s.args) > 0 else 0.0
            offset = s.args[1] / 1000.0 if len(s.args) > 1 else 0.0
            freq_mhz = s.args[2] if len(s.args) > 2 else 0.0
            phase = s.args[3] if len(s.args) > 3 else 0.0
            lines.append(f"{name} {s.net} 0 SIN({offset:g} {amp:g} {freq_mhz * 1e6:g} 0 0 {phase:g})")
        elif s.kind.lower() == "w":
            high = s.args[0] / 1000.0 if len(s.args) > 0 else 1.0
            low = s.args[1] / 1000.0 if len(s.args) > 1 else 0.0
            count = int(s.args[2]) if len(s.args) > 2 else 0
            pairs = s.args[3 : 3 + 2 * count]
            points: list[str] = [f"0 {low:g}"]
            for i in range(0, len(pairs) - 1, 2):
                edge_ns = pairs[i]
                v = high if pairs[i + 1] >= 0.5 else low
                points.append(f"{edge_ns:g} {v:g}")
            lines.append(f"{name} {s.net} 0 PWL(" + " ".join(points) + ")")

    # Devices. Floating n-wells are tied to the highest supply (as the
    # simulator does) and the implicit substrate node becomes ground.
    vdd_net = None
    best_v = -1.0
    for s in sources:
        if s.kind in ("1", "2"):
            v = s.value(0.0)
            if v > best_v:
                best_v, vdd_net = v, s.net
    tie_bulk = vdd_net or "0"
    for tr in netlist.transistors:
        op_family = _device_family(tr, layout)
        family = {"": 1, "2": 2, "3": 3, "4": 4}.get(op_family, 1)
        model = ("N" if tr.kind == "nmos" else "P") + str(family)
        if tr.bulk == "VSUB":
            bulk = "0"
        elif tr.bulk in ("", "UNCONNECTED", "FLOATING_NWELL") or tr.bulk in netlist.floating_nwells:
            bulk = tie_bulk
        else:
            bulk = tr.bulk
        lines.append(
            f"{tr.name} {tr.drain} {tr.gate} {tr.source} {bulk} {model} "
            f"W={tr.channel_width_um:g}u L={tr.channel_length_um:g}u"
        )

    # Passive elements.
    for p in netlist.passives:
        if p.value is None or p.value <= 0:
            continue
        net = p.net if p.net not in ("", "UNCONNECTED") else "0"
        if p.kind == "R":
            lines.append(f"{p.name} {net} 0 {p.value:g}")
        elif p.kind == "C":
            lines.append(f"{p.name} {net} 0 {p.value * 1e-15:g}")
        elif p.kind == "L":
            lines.append(f"* {p.name} {net} 0 {p.value:g} (virtual inductor, not simulated)")

    if node_cap_f > 0:
        # Optional per-node lumped capacitance matching the simulator's
        # transient stabilization capacitance.
        for net in sorted({pin for tr in netlist.transistors for pin in (tr.drain, tr.source, tr.gate)}):
            if net not in ("", "UNCONNECTED", "FLOATING_NWELL", "VSUB"):
                lines.append(f"Cnode_{net} {net} 0 {node_cap_f:g}f")
    simu_ns = float(layout.simu_ns) if layout.simu_ns > 0 else 2.0
    lines.append(".TEMP 27")
    lines.append(f".TRAN {simu_ns / 1500.0:g}n {simu_ns:g}n")
    probe = [probe_name for probe_name in (layout_label_names(layout, netlist)) if probe_name]
    if probe:
        lines.append(".PROBE V(" + ") V(".join(probe) + ")")
    lines.append(".END")
    return "\n".join(lines) + "\n"


def layout_label_names(layout: Layout, netlist: Netlist) -> list[str]:
    names: list[str] = []
    for idx, label in enumerate(layout.labels):
        if label.stimulus is not None and label.stimulus.kind == "-":
            continue
        if not label.text.strip():
            continue
        net = netlist.label_bindings.get(idx)
        if net and net not in names:
            names.append(net)
    return names
