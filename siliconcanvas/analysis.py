"""DC operating point, AC small-signal, measurement, and FFT analysis.

All analyses reuse the same extracted netlist and MOS model parameters as the
transient simulator in :mod:`siliconcanvas.simulate`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .extract import Netlist, extract_netlist
from .model import Layout
from .rules import Technology
from .simulate import (
    SimulationResult,
    _device_family,
    _model_set,
    _mos_current,
    collect_sources,
    simulate,
)

SPECIAL_NETS = {"", "UNCONNECTED", "FLOATING_NWELL", "VSUB"}


@dataclass
class OperatingPoint:
    voltages: dict[str, float]
    currents: dict[str, float] = field(default_factory=dict)
    converged: bool = True
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "converged": self.converged,
            "voltages": {k: round(v, 6) for k, v in self.voltages.items()},
            "currents": {k: round(v, 9) for k, v in self.currents.items()},
            "warnings": self.warnings,
        }


@dataclass
class AcResult:
    frequencies_hz: np.ndarray
    magnitudes: dict[str, np.ndarray]
    phases_deg: dict[str, np.ndarray]
    plot_nets: list[str]
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "frequencies_hz": [float(f) for f in self.frequencies_hz],
            "plot_nets": self.plot_nets,
            "magnitudes": {k: [round(float(v), 6) for v in arr] for k, arr in self.magnitudes.items()},
            "phases_deg": {k: [round(float(v), 3) for v in arr] for k, arr in self.phases_deg.items()},
            "warnings": self.warnings,
        }


@dataclass
class Measurements:
    values: dict[str, float | None] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {k: (round(v, 6) if isinstance(v, float) else v) for k, v in self.values.items()}


def _prepare(layout: Layout, tech: Technology, netlist: Netlist | None, tie_floating_nwells: bool):
    if netlist is None:
        netlist = extract_netlist(layout, tech.lambda_um)
    sources, warnings, source_by_net = collect_sources(layout, netlist)
    warnings = list(netlist.warning_messages) + warnings
    core_nets = [n for n in netlist.nets if n not in SPECIAL_NETS]
    for t in netlist.transistors:
        for n in (t.gate, t.source, t.drain, t.bulk):
            if n not in SPECIAL_NETS and n not in core_nets:
                core_nets.append(n)
    for s in sources:
        if s.net not in SPECIAL_NETS and s.net not in core_nets:
            core_nets.append(s.net)
    idx = {name: i for i, name in enumerate(core_nets)}
    vdd_net = None
    best_v = -1.0
    for s in sources:
        if s.kind == "1":
            v = s.value(0.0)
            if v > best_v:
                best_v, vdd_net = v, s.net
    if vdd_net is None:
        for name in core_nets:
            if name.casefold() in ("vdd", "vcc", "avdd", "dvdd"):
                vdd_net = name
                break
    model = _model_set(tech)
    devices = []
    for tr in netlist.transistors:
        bulk = tr.bulk
        if tr.kind == "pmos" and tie_floating_nwells and bulk in netlist.floating_nwells and vdd_net:
            bulk = vdd_net
        family = _device_family(tr, layout)
        wl = max(tr.width, 1) / max(tr.length, 1)
        if tr.kind == "nmos":
            params = (
                model["nmodel"].get(f"l3v{family}to", model["vto_n"]),
                model["nmodel"].get(f"l3k{family}p", model["kp_n"]),
                model["gamma_n"],
                model["phi_n"],
                model["theta_n"],
            )
        else:
            params = (
                model["pmodel"].get(f"l3v{family}to", model["vto_p"]),
                model["pmodel"].get(f"l3k{family}p", model["kp_p"]),
                model["gamma_p"],
                model["phi_p"],
                model["theta_p"],
            )
        devices.append(
            (tr, idx.get(tr.drain, -1), idx.get(tr.source, -1), idx.get(tr.gate, -1), idx.get(bulk, -1), wl, params)
        )
    return {
        "netlist": netlist,
        "sources": sources,
        "source_by_net": source_by_net,
        "warnings": warnings,
        "core_nets": core_nets,
        "idx": idx,
        "devices": devices,
        "model": model,
    }


def _assemble_dc(prep: dict, vec: np.ndarray, src_vals: list[float]):
    """Return DC residual and Jacobian at ``vec``."""
    core_nets = prep["core_nets"]
    n_nodes = len(core_nets)
    sources = prep["sources"]
    n_vars = n_nodes + len(sources)
    F = np.zeros(n_vars)
    J = np.zeros((n_vars, n_vars))
    gmin = 1e-12
    for i in range(n_nodes):
        F[i] += gmin * vec[i]
        J[i, i] += gmin
    for j, _s in enumerate(sources):
        p = prep["idx"].get(sources[j].net, -1)
        b = n_nodes + j
        if p >= 0:
            F[p] += vec[b]
            J[p, b] += 1.0
        F[b] = (vec[p] if p >= 0 else 0.0) - src_vals[j]
        if p >= 0:
            J[b, p] += 1.0
    for _tr, dn, sn, gn, bn, wl, params in prep["devices"]:
        vd = vec[dn] if dn >= 0 else 0.0
        vs = vec[sn] if sn >= 0 else 0.0
        vg = vec[gn] if gn >= 0 else 0.0
        vb = vec[bn] if bn >= 0 else 0.0
        if vd >= vs:
            high_n, low_n, vh, vl = dn, sn, vd, vs
        else:
            high_n, low_n, vh, vl = sn, dn, vs, vd
        kind = _tr.kind
        vto, kp, gamma, phi, theta = params
        current, dIh, dIl, dIg, dIb = _mos_current(kind, vh, vl, vg, vb, wl, vto, kp, gamma, phi, theta=theta)
        if high_n >= 0:
            F[high_n] += current
        if low_n >= 0:
            F[low_n] -= current
        for row, sign in ((high_n, 1.0), (low_n, -1.0)):
            if row < 0:
                continue
            for col, deriv in ((high_n, dIh), (low_n, dIl), (gn, dIg), (bn, dIb)):
                if col >= 0 and deriv != 0.0:
                    J[row, col] += sign * deriv
    return F, J


def _newton(prep: dict, guess: np.ndarray, src_vals: list[float], max_iter: int = 100):
    vec = guess.copy()
    n_nodes = len(prep["core_nets"])
    for _ in range(max_iter):
        F, J = _assemble_dc(prep, vec, src_vals)
        try:
            delta = np.linalg.solve(J, -F)
        except np.linalg.LinAlgError:
            J += np.eye(len(F)) * 1e-9
            try:
                delta = np.linalg.solve(J, -F)
            except np.linalg.LinAlgError:
                return vec, False
        if not np.all(np.isfinite(delta)):
            return vec, False
        node_d = delta[:n_nodes]
        max_d = float(np.max(np.abs(node_d))) if n_nodes else 0.0
        if max_d < 1e-7:
            return vec + delta, True
        norm_f = float(np.dot(F, F))
        trial = vec + delta
        if n_nodes and float(np.max(np.abs(delta[:n_nodes]))) > 2.0:
            trial = vec + delta * (2.0 / float(np.max(np.abs(delta[:n_nodes]))))
        F_trial, _ = _assemble_dc(prep, trial, src_vals)
        if float(np.dot(F_trial, F_trial)) < norm_f:
            vec = trial
            continue
        alpha = 1.0
        accepted = False
        for _ in range(40):
            alpha *= 0.5
            trial = vec + alpha * delta
            F_trial, _ = _assemble_dc(prep, trial, src_vals)
            if float(np.dot(F_trial, F_trial)) < norm_f:
                accepted = True
                break
        if not accepted:
            vec = vec + alpha * delta
            break
        vec = trial
    return vec, False


def dc_operating_point(
    layout: Layout,
    tech: Technology,
    netlist: Netlist | None = None,
    time_ns: float = 0.0,
    tie_floating_nwells: bool = True,
) -> OperatingPoint:
    """Solve the DC operating point at ``time_ns``."""
    prep = _prepare(layout, tech, netlist, tie_floating_nwells)
    core = prep["core_nets"]
    if not core:
        return OperatingPoint({}, {}, True, prep["warnings"])
    src = [s.value(time_ns) for s in prep["sources"]]
    hi = max([0.0] + src)
    lo = min([0.0] + src)
    best = None
    best_violation = float("inf")
    best_ok = False
    for guess_level in (hi, 0.0, (hi + lo) / 2.0):
        guess = np.zeros(len(core) + len(prep["sources"]))
        guess[: len(core)] = guess_level
        for j, s in enumerate(prep["sources"]):
            n = prep["idx"].get(s.net, -1)
            if n >= 0:
                guess[n] = src[j]
        vec, ok = _newton(prep, guess, src)
        vals = vec[: len(core)]
        violation = max(0.0, lo - 0.25 - float(vals.min()), float(vals.max()) - (hi + 0.25))
        if ok and violation <= 0.0:
            best, best_ok = vec, True
            break
        if violation < best_violation:
            best, best_violation, best_ok = vec, violation, ok
    assert best is not None
    voltages = {name: float(best[i]) for i, name in enumerate(core)}
    # Source currents come from the augmented variables.
    currents: dict[str, float] = {}
    for j, s in enumerate(prep["sources"]):
        currents[f"I({s.net})"] = float(best[len(core) + j])
    # Device drain currents evaluated at the operating point.
    for tr, dn, sn, gn, bn, wl, params in prep["devices"]:
        vd = best[dn] if dn >= 0 else 0.0
        vs = best[sn] if sn >= 0 else 0.0
        vg = best[gn] if gn >= 0 else 0.0
        vb = best[bn] if bn >= 0 else 0.0
        if vd >= vs:
            vh, vl = vd, vs
        else:
            vh, vl = vs, vd
        vto, kp, gamma, phi, theta = params
        i_ds = _mos_current(tr.kind, vh, vl, vg, vb, wl, vto, kp, gamma, phi, theta=theta)[0]
        currents[f"I({tr.name})"] = float(i_ds)
    return OperatingPoint(voltages, currents, best_ok, prep["warnings"])


# ---------------------------------------------------------------------------
# AC small-signal analysis
# ---------------------------------------------------------------------------


def _solve_dc_for_ac(
    prep: dict, layout: Layout, tech: Technology, time_ns: float = 0.0
) -> tuple[np.ndarray, list[float]]:
    """DC operating point using the same solver as transient."""
    res = dc_operating_point(layout, tech, prep["netlist"], time_ns=time_ns)
    core = prep["core_nets"]
    vec = np.zeros(len(core) + len(prep["sources"]))
    for i, name in enumerate(core):
        vec[i] = res.voltages.get(name, 0.0)
    src = [s.value(0.0) for s in prep["sources"]]
    for j, s in enumerate(prep["sources"]):
        n = prep["idx"].get(s.net, -1)
        if n >= 0:
            vec[n] = src[j]
    return vec, src


def _device_linearization(prep: dict, vec: np.ndarray):
    """Return per-device small-signal Jacobian entries at the operating point.

    Uses the analytical derivatives from :func:`siliconcanvas.simulate._mos_current`.
    Each entry is ``(tr, dn, sn, gn, bn, row_d, row_s, i0)`` where ``row_d`` maps
    terminal node index to the derivative of the drain KCL entry.
    """
    out = []
    for tr, dn, sn, gn, bn, wl, params in prep["devices"]:
        vd = vec[dn] if dn >= 0 else 0.0
        vs = vec[sn] if sn >= 0 else 0.0
        vg = vec[gn] if gn >= 0 else 0.0
        vb = vec[bn] if bn >= 0 else 0.0
        vto, kp, gamma, phi, theta = params
        if vd >= vs:
            high_n, low_n, vh, vl = dn, sn, vd, vs
            flip = False
        else:
            high_n, low_n, vh, vl = sn, dn, vs, vd
            flip = True
        current, dIh, dIl, dIg, dIb = _mos_current(tr.kind, vh, vl, vg, vb, wl, vto, kp, gamma, phi, theta=theta)
        # High node KCL entry is +current; low node entry is -current.
        row_high = {high_n: dIh, low_n: dIl, gn: dIg, bn: dIb}
        row_low = {k: -v for k, v in row_high.items()}
        row_d = row_high if not flip else row_low
        row_s = row_low if not flip else row_high
        out.append((tr, dn, sn, gn, bn, row_d, row_s, current))
    return out


def ac_analysis(
    layout: Layout,
    tech: Technology,
    netlist: Netlist | None = None,
    f_start_hz: float = 1e3,
    f_stop_hz: float = 1e9,
    points: int = 41,
    input_net: str | None = None,
    amplitude_v: float = 1.0,
    tie_floating_nwells: bool = True,
    time_ns: float = 0.0,
) -> AcResult:
    """Small-signal AC analysis around the DC operating point.

    The selected input source (``input_net``, or the first clock/pulse/sine
    source) receives a unit small-signal excitation; all other independent
    voltage sources are treated as AC ground. Node capacitances use the same
    20 fF nodal capacitance as the transient simulator plus explicit CAPA
    elements.
    """
    prep = _prepare(layout, tech, netlist, tie_floating_nwells)
    core = prep["core_nets"]
    warnings = list(prep["warnings"])
    if not core:
        return AcResult(np.array([]), {}, {}, [], warnings)
    sources = prep["sources"]
    n_nodes = len(core)
    n_src = len(sources)
    n_vars = n_nodes + n_src
    vec, src_vals = _solve_dc_for_ac(prep, layout, tech, time_ns=time_ns)

    # Choose the AC input source.
    ac_index = None
    if input_net:
        for j, s in enumerate(sources):
            if s.net.casefold() == input_net.casefold() or s.label.casefold() == input_net.casefold():
                ac_index = j
                break
    if ac_index is None:
        for j, s in enumerate(sources):
            if s.kind.lower() in ("c", "s", "w"):
                ac_index = j
                break
    if ac_index is None:
        for j, s in enumerate(sources):
            if s.kind not in ("0",):
                ac_index = j
                break
    if ac_index is None:
        warnings.append("No AC input source found; results are zero.")
        ac_index = 0

    devices = _device_linearization(prep, vec)
    node_cap_f = 20.0
    # Explicit virtual capacitors from CAPA markers, referenced to ground.
    extra_caps = []
    for p in prep["netlist"].passives:
        if p.kind == "C" and p.value and p.value > 0:
            n = prep["idx"].get(p.net, -1)
            if n >= 0:
                extra_caps.append((n, p.value * 1e-15))

    freqs = np.geomspace(max(1e-6, f_start_hz), max(f_start_hz * 1.001, f_stop_hz), max(2, points))
    magnitudes: dict[str, np.ndarray] = {n: np.zeros(len(freqs)) for n in core}
    phases: dict[str, np.ndarray] = {n: np.zeros(len(freqs)) for n in core}

    for fi, freq in enumerate(freqs):
        omega = 2.0 * math.pi * freq
        # Build complex small-signal matrix (n_nodes x n_nodes after eliminating
        # ideal voltage sources by constraining their nodes).
        # For AC, sources with AC=0 are grounds; the AC input is 1 V.
        A = np.zeros((n_vars, n_vars), dtype=complex)
        rhs = np.zeros(n_vars, dtype=complex)
        for i in range(n_nodes):
            A[i, i] += 1e-12 + 1j * omega * node_cap_f * 1e-15
        for n, c in extra_caps:
            A[n, n] += 1j * omega * c
        for j, s in enumerate(sources):
            p = prep["idx"].get(s.net, -1)
            b = n_nodes + j
            if p >= 0:
                A[p, b] += 1.0
            if p >= 0:
                A[b, p] += 1.0
            if j == ac_index:
                rhs[b] = amplitude_v
            else:
                rhs[b] = 0.0
        for _tr, dn, sn, _gn, _bn, row_d, row_s, _i0 in devices:
            if dn >= 0:
                for col, deriv in row_d.items():
                    if col >= 0 and deriv != 0.0:
                        A[dn, col] += deriv
            if sn >= 0:
                for col, deriv in row_s.items():
                    if col >= 0 and deriv != 0.0:
                        A[sn, col] += deriv
        try:
            sol = np.linalg.solve(A, rhs)
        except np.linalg.LinAlgError:
            sol = np.zeros(n_vars, dtype=complex)
        for i, name in enumerate(core):
            val = sol[i]
            magnitudes[name][fi] = abs(val)
            phases[name][fi] = math.degrees(math.atan2(val.imag, val.real))

    plot = _label_nets(layout, prep["netlist"], core)
    return AcResult(freqs, magnitudes, phases, plot, warnings)


def _label_nets(layout: Layout, netlist: Netlist, core: list[str]) -> list[str]:
    plot: list[str] = []
    for idx, label in enumerate(layout.labels):
        if label.stimulus is not None and label.stimulus.kind == "-":
            continue
        if not label.text.strip():
            continue
        net = netlist.label_bindings.get(idx)
        if net and net not in plot:
            plot.append(net)
    return plot or list(core)


# ---------------------------------------------------------------------------
# Measurements and FFT
# ---------------------------------------------------------------------------


def measure_waveform(
    result: SimulationResult,
    signal: str,
    threshold_ratio: float = 0.5,
) -> Measurements:
    """Measure min, max, final, rise/fall time, and transition delays for a signal."""
    values: dict[str, float | None] = {}
    if signal not in result.voltages:
        return Measurements(values)
    arr = np.asarray(result.voltages[signal], dtype=float)
    times = np.asarray(result.time_ns, dtype=float)
    vmin, vmax = float(arr.min()), float(arr.max())
    values["min"] = vmin
    values["max"] = vmax
    values["final"] = float(arr[-1])
    values["pp"] = vmax - vmin
    values["rms"] = float(np.sqrt(np.mean(arr * arr)))
    if len(times) < 2:
        return Measurements(values)
    amp = vmax - vmin
    if amp < 1e-9:
        values["rise_ns"] = None
        values["fall_ns"] = None
        return Measurements(values)
    lo = vmin + 0.1 * amp
    hi = vmin + 0.9 * amp
    mid = vmin + threshold_ratio * amp

    def crossings(level: float) -> list[tuple[float, int]]:
        out = []
        for i in range(len(times) - 1):
            a, b = arr[i], arr[i + 1]
            if (a < level <= b) or (a > level >= b):
                frac = (level - a) / (b - a) if b != a else 0.0
                t = times[i] + frac * (times[i + 1] - times[i])
                out.append((float(t), 1 if b > a else -1))
        return out

    mid_cross = crossings(mid)
    first_rise = next((t for t, d in mid_cross if d > 0), None)
    first_fall = next((t for t, d in mid_cross if d < 0), None)
    values["delay_rise_ns"] = first_rise
    values["delay_fall_ns"] = first_fall
    # Rise/fall time: time between 10% and 90% on the first rising/falling edge.
    rise_ns = None
    for i in range(len(times) - 1):
        if arr[i] <= lo < arr[i + 1] or (arr[i] < lo <= arr[i + 1]):
            for j in range(i, len(times) - 1):
                if arr[j] <= hi < arr[j + 1] or (arr[j] < hi <= arr[j + 1]):
                    rise_ns = float(times[j] - times[i])
                    break
            if rise_ns is not None:
                break
    fall_ns = None
    for i in range(len(times) - 1):
        if arr[i] >= hi > arr[i + 1] or (arr[i] > hi >= arr[i + 1]):
            for j in range(i, len(times) - 1):
                if arr[j] >= lo > arr[j + 1] or (arr[j] > lo >= arr[j + 1]):
                    fall_ns = float(times[j] - times[i])
                    break
            if fall_ns is not None:
                break
    values["rise_ns"] = rise_ns
    values["fall_ns"] = fall_ns
    return Measurements(values)


def fft_spectrum(result: SimulationResult, signal: str, top_n: int = 5) -> dict:
    """Compute a one-sided FFT magnitude spectrum and dominant frequencies."""
    if signal not in result.voltages:
        return {"signal": signal, "frequencies_hz": [], "magnitudes": [], "dominant": []}
    times = np.asarray(result.time_ns, dtype=float) * 1e-9
    arr = np.asarray(result.voltages[signal], dtype=float)
    n = len(arr)
    if n < 2:
        return {"signal": signal, "frequencies_hz": [], "magnitudes": [], "dominant": []}
    dt = float(times[1] - times[0])
    freqs = np.fft.rfftfreq(n, d=dt)
    spec = np.abs(np.fft.rfft(arr - arr.mean())) * 2.0 / n
    dominant = []
    order: list[int] = [int(k) for k in (np.argsort(spec[1:])[::-1][:top_n] + 1)] if len(spec) > 1 else []
    for k in order:
        dominant.append({"frequency_hz": float(freqs[k]), "magnitude": float(spec[k])})
    return {
        "signal": signal,
        "frequencies_hz": [float(f) for f in freqs],
        "magnitudes": [float(m) for m in spec],
        "dominant": dominant,
    }


def estimate_parasitics(layout: Layout, tech: Technology, netlist: Netlist | None = None) -> dict:
    """Estimate per-net metal resistance and capacitance from technology data.

    Uses sheet resistance (``reme``..``rem6``), via resistances (``revi``..),
    and metal bulk capacitance (``cmebody``..) in the active ``.rul`` file.
    """
    if netlist is None:
        netlist = extract_netlist(layout, tech.lambda_um)
    lam = tech.lambda_um
    sheet = {
        "ME": tech.number("reme", 0.06),
        "M2": tech.number("rem2", 0.06),
        "M3": tech.number("rem3", 0.06),
        "M4": tech.number("rem4", 0.06),
        "M5": tech.number("rem5", 0.05),
        "M6": tech.number("rem6", 0.05),
    }
    cap_af = {
        "ME": tech.number("cmebody", 550),
        "M2": tech.number("cm2body", 550),
        "M3": tech.number("cm3body", 550),
        "M4": tech.number("cm4body", 550),
        "M5": tech.number("cm5body", 450),
        "M6": tech.number("cm6body", 450),
    }
    result: dict[str, dict] = {}
    for r in layout.rects:
        if r.layer not in sheet:
            continue
        area_um2 = r.area * lam * lam
        length_um = max(r.w, r.h) * lam
        width_um = max(1, min(r.w, r.h)) * lam
        resistance = sheet[r.layer] * length_um / max(width_um, 1e-9)
        cap_f = cap_af[r.layer] * 1e-18 * area_um2
        entry = result.setdefault(r.layer, {"squares_resistance_ohm": 0.0, "cap_f": 0.0})
        entry["squares_resistance_ohm"] += resistance
        entry["cap_f"] += cap_f
    for entry in result.values():
        entry["squares_resistance_ohm"] = round(entry["squares_resistance_ohm"], 4)
        entry["cap_f"] = float(f"{entry['cap_f']:.6g}")
    return result


def cross_validate_ngspice(
    layout: Layout,
    tech: Technology,
    netlist: Netlist | None = None,
    max_steps: int = 600,
    ngspice: str = "ngspice",
) -> dict:
    """Run the exported SPICE deck through ngspice and compare with our simulator.

    Compares the DC operating point and the transient waveform per plotted net.
    Logic levels are compared at a 0.5 V threshold; edge delays can differ by a
    few tens of picoseconds because the SiliconCanvas solver uses a lumped
    20 fF node capacitance while the exported deck has no junction capacitance.
    Requires the ``ngspice`` binary on PATH.
    """
    import shutil
    import subprocess
    import tempfile
    from pathlib import Path as _Path

    from .simulate import export_spice

    exe = shutil.which(ngspice)
    if exe is None:
        return {"available": False, "reason": "ngspice not found on PATH"}
    if netlist is None:
        netlist = extract_netlist(layout, tech.lambda_um)
    ours = simulate(layout, tech, netlist, max_steps=max_steps)
    op_ours = dc_operating_point(layout, tech, netlist, time_ns=0.0)
    plot = [n for n in (ours.plot_nets or list(ours.voltages)) if n in ours.voltages]
    deck = export_spice(layout, tech, netlist, node_cap_f=20.0)
    base = [line for line in deck.splitlines() if not line.startswith((".PROBE", ".TRAN", ".END"))]
    simu_ns = float(layout.simu_ns) if layout.simu_ns > 0 else 2.0
    step_ns = simu_ns / max(1, max_steps)
    with tempfile.TemporaryDirectory() as tmp:
        out_file = _Path(tmp) / "wave.txt"
        cir = _Path(tmp) / "deck.cir"
        lines = list(base) + [
            f".TRAN {step_ns:g}n {simu_ns:g}n",
            ".control",
            "run",
            # wrdata writes pairs: time, value for each vector.
            "wrdata " + str(out_file) + " " + " ".join(f"v({n})" for n in plot),
            ".endc",
            ".END",
        ]
        cir.write_text("\n".join(lines) + "\n", encoding="utf-8")
        proc = subprocess.run([exe, "-b", str(cir)], capture_output=True, text=True, timeout=180)
        raw = out_file.read_text() if out_file.is_file() else ""

        # DC operating point comparison via a second short run.
        op_cir = _Path(tmp) / "op.cir"
        op_lines = list(base) + [
            ".control",
            "op",
            "print " + " ".join(f"v({n})" for n in plot),
            ".endc",
            ".END",
        ]
        op_cir.write_text("\n".join(op_lines) + "\n", encoding="utf-8")
        op_proc = subprocess.run([exe, "-b", str(op_cir)], capture_output=True, text=True, timeout=120)
        op_ng: dict[str, float] = {}
        for line in op_proc.stdout.splitlines():
            # ngspice writes lines like "v(nA) = 1.000000e+00".
            if "=" in line:
                left, right = line.split("=", 1)
                key = left.strip().lower()
                if key.startswith("v(") and key.endswith(")"):
                    key = key[2:-1]
                if key in {n.lower() for n in plot}:
                    try:
                        op_ng[key] = float(right.strip())
                    except ValueError:
                        continue

    rows: list[list[float]] = []
    for line in raw.splitlines():
        parts = line.split()
        if len(parts) == 2 * len(plot) and parts:
            try:
                rows.append([float(v) for v in parts])
            except ValueError:
                continue
    if not rows:
        return {
            "available": True,
            "ok": False,
            "reason": "ngspice produced no data",
            "stderr": proc.stderr[-400:],
        }
    arr = np.array(rows)
    t_ng = arr[:, 0] * 1e9
    nets: dict[str, dict] = {}
    for k, name in enumerate(plot):
        v_ng = arr[:, 2 * k + 1]
        v_our = np.interp(t_ng, ours.time_ns, ours.voltages[name])
        err = np.abs(v_our - v_ng)
        corr = None
        if np.std(v_ng) > 1e-12 and np.std(v_our) > 1e-12:
            corr = float(np.corrcoef(v_our, v_ng)[0, 1])
        logic_match = float(np.mean((v_our > 0.5) == (v_ng > 0.5)))
        dc_err = None
        if name.lower() in op_ng:
            dc_err = abs(op_ng[name.lower()] - op_ours.voltages.get(name, 0.0))
        nets[name] = {
            "max_abs_error_v": float(err.max()),
            "mean_abs_error_v": float(err.mean()),
            "correlation": corr,
            "logic_match": logic_match,
            "dc_abs_error_v": dc_err,
        }
    return {"available": True, "ok": True, "nets": nets}
