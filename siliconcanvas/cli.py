"""Command line interface for SiliconCanvas."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from .cif import export_cif, import_cif, load_cif, save_cif
from .gdsii import export_gds, save_gds
from .drc import check_drc
from .extract import Netlist, extract_netlist
from .model import LAYERS, layer_info
from .msk import dumps_msk, load_msk, parse_msk, save_msk
from .rules import Technology, rules_for_layout
from .simulate import SimulationResult, export_spice, simulate

VERSION = "0.3.0"


def _spice_netlist(nl: Netlist) -> str:
    lines = [
        "* SiliconCanvas extracted netlist",
        f"* layout: {nl.layout_name}",
        "* format: name gate source drain bulk kind length_um width_um",
    ]
    for t in nl.transistors:
        lines.append(
            f"{t.name} {t.gate} {t.source} {t.drain} {t.bulk} {t.kind} "
            f"L={t.channel_length_um:g} W={t.channel_width_um:g}"
        )
    for p in nl.passives:
        lines.append(f"* passive {p.name} {p.kind} {p.value} on {p.net} @ {p.x},{p.y}")
    if nl.floating_nwells:
        lines.append("* warning: floating n-wells: " + ", ".join(nl.floating_nwells))
    return "\n".join(lines) + "\n"


def _load_input(path: Path, rules: str | None) -> tuple:
    tech = rules_for_layout(path, rules)
    suffix = path.suffix.lower()
    if suffix == ".cif":
        layout = load_cif(path, tech)
    elif suffix in (".msk", ""):
        layout = load_msk(path)
    else:
        raise SystemExit(f"unsupported input format: {path.suffix}")
    return layout, tech


def cmd_info(args: argparse.Namespace) -> int:
    path = Path(args.file)
    layout = load_msk(path) if path.suffix.lower() != ".cif" else load_cif(path, rules_for_layout(path, args.rules))
    by_layer = Counter(r.layer for r in layout.rects)
    data = {
        "file": str(path),
        "name": layout.name,
        "rects": len(layout.rects),
        "bounds": list(layout.bounds()),
        "layers": dict(sorted(by_layer.items())),
        "labels": len(layout.labels),
        "components": len(layout.components),
        "simu_ns": layout.simu_ns,
        "version": layout.version,
    }
    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    print(f"File:       {path}")
    print(f"Name:       {layout.name}")
    print(f"Rectangles: {len(layout.rects)}")
    print(f"Bounds:     {layout.bounds()} (lambda)")
    print(f"Layers:     " + ", ".join(f"{k}={v}" for k, v in sorted(by_layer.items())))
    print(f"Labels:     {len(layout.labels)}")
    print(f"Passives:   {len(layout.components)}")
    print(f"Sim time:   {layout.simu_ns:g} ns")
    return 0


def cmd_drc(args: argparse.Namespace) -> int:
    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    violations = check_drc(layout, tech)
    if args.json:
        print(json.dumps([v.to_dict() for v in violations], indent=2))
        return 0
    counts = Counter(v.rule for v in violations)
    print(f"Technology: {tech.name}")
    print(f"Violations: {len(violations)}")
    for rule, count in sorted(counts.items()):
        print(f"  {rule}: {count}")
    for v in violations[:args.limit]:
        print(f"{v.rule} [{v.layer}] ({v.x},{v.y},{v.w},{v.h}): {v.message}")
    if len(violations) > args.limit:
        print(f"... {len(violations) - args.limit} more (use --limit or --json)")
    return 0


def cmd_extract(args: argparse.Namespace) -> int:
    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    netlist = extract_netlist(layout, tech.lambda_um)
    if args.json:
        print(json.dumps(netlist.to_dict(), indent=2))
        return 0
    print(_spice_netlist(netlist), end="")
    return 0


def cmd_simulate(args: argparse.Namespace) -> int:
    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    dt_ns = args.dt_ps / 1000.0 if args.dt_ps is not None else None
    result = simulate(layout, tech, dt_ns=dt_ns, max_steps=args.max_steps)
    if args.out:
        if Path(args.out).suffix.lower() == ".csv":
            result.write_csv(args.out)
        else:
            result.write_dat(args.out, f"SiliconCanvas simulation of {layout.name}")
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
        return 0
    print(f"Layout:      {layout.name}")
    print(f"Converged:   {result.converged}")
    print(f"Time span:   {result.time_ns[0]:g}..{result.time_ns[-1]:g} ns ({len(result.time_ns) - 1} steps)")
    print(f"Time step:   {result.timestep_ns:g} ns")
    for w in result.warnings:
        print(f"warning: {w}")
    print("Plotted nets:")
    for name in result.plot_nets:
        volts = result.voltages.get(name)
        if volts is None:
            continue
        print(f"  {name}: final={volts[-1]:.4g} V min={volts.min():.4g} V max={volts.max():.4g} V")
    if args.out:
        print(f"Wrote waveform: {args.out}")
    return 0


def cmd_op(args: argparse.Namespace) -> int:
    from .analysis import dc_operating_point

    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    op = dc_operating_point(layout, tech, time_ns=args.time_ns)
    if args.json:
        print(json.dumps(op.to_dict(), indent=2))
        return 0
    print(f"Layout:     {layout.name}")
    print(f"Converged:  {op.converged}")
    for w in op.warnings:
        print(f"warning: {w}")
    print("Node voltages (V):")
    for name, value in op.voltages.items():
        print(f"  {name:16s} {value:.6g}")
    print("Device currents (A):")
    for name, value in op.currents.items():
        print(f"  {name:16s} {value:.6g}")
    return 0


def cmd_ac(args: argparse.Namespace) -> int:
    from .analysis import ac_analysis

    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    ac = ac_analysis(
        layout,
        tech,
        f_start_hz=args.f_start,
        f_stop_hz=args.f_stop,
        points=args.points,
        input_net=args.input,
        time_ns=args.time_ns,
    )
    if args.out:
        lines = ["frequency_hz," + ",".join(ac.plot_nets)]
        for i, freq in enumerate(ac.frequencies_hz):
            vals = ",".join(f"{ac.magnitudes[n][i]:.6g}" for n in ac.plot_nets)
            lines.append(f"{freq:.6g},{vals}")
        Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"Wrote AC magnitudes: {args.out}")
    if args.json:
        print(json.dumps(ac.to_dict(), indent=2))
        return 0
    print(f"AC analysis of {layout.name} (input: {args.input or 'auto'}, t={args.time_ns:g} ns)")
    header = "freq(Hz)      " + "".join(f"{n:>14s}" for n in ac.plot_nets)
    print(header)
    for i, freq in enumerate(ac.frequencies_hz):
        row = f"{freq:12.4g}  " + "".join(f"{ac.magnitudes[n][i]:14.5g}" for n in ac.plot_nets)
        print(row)
    for w in ac.warnings:
        print(f"warning: {w}")
    return 0


def cmd_measure(args: argparse.Namespace) -> int:
    from .analysis import measure_waveform

    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    dt_ns = args.dt_ps / 1000.0 if args.dt_ps is not None else None
    result = simulate(layout, tech, dt_ns=dt_ns, max_steps=args.max_steps)
    signals = [args.signal] if args.signal else result.plot_nets
    data = {}
    for sig in signals:
        data[sig] = measure_waveform(result, sig, threshold_ratio=args.threshold).to_dict()
    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    print(f"Measurements for {layout.name} (converged={result.converged})")
    for sig, values in data.items():
        print(f"  {sig}:")
        for key, value in values.items():
            print(f"    {key:14s} {value if value is not None else 'n/a'}")
    return 0


def cmd_fft(args: argparse.Namespace) -> int:
    from .analysis import fft_spectrum

    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    dt_ns = args.dt_ps / 1000.0 if args.dt_ps is not None else None
    result = simulate(layout, tech, dt_ns=dt_ns, max_steps=args.max_steps)
    signals = [args.signal] if args.signal else result.plot_nets
    data = {sig: fft_spectrum(result, sig, top_n=args.top) for sig in signals}
    if args.json:
        print(json.dumps({k: {"dominant": v["dominant"]} for k, v in data.items()}, indent=2))
        return 0
    print(f"FFT of {layout.name} (converged={result.converged})")
    for sig, spectrum in data.items():
        print(f"  {sig}:")
        for item in spectrum["dominant"]:
            print(f"    {item['frequency_hz']:14.6g} Hz  magnitude={item['magnitude']:.6g}")
    return 0


def cmd_parasitics(args: argparse.Namespace) -> int:
    from .analysis import estimate_parasitics

    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    data = estimate_parasitics(layout, tech)
    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    print(f"Estimated parasitics for {layout.name}")
    for layer, entry in data.items():
        print(f"  {layer:4s} resistance={entry['squares_resistance_ohm']:g} ohm  cap={entry['cap_f']:g} F")
    return 0


def cmd_spice(args: argparse.Namespace) -> int:
    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    deck = export_spice(layout, tech)
    if args.out:
        Path(args.out).write_text(deck, encoding="utf-8")
        print(f"Wrote SPICE deck: {args.out}")
    else:
        print(deck, end="")
    return 0


def cmd_gds(args: argparse.Namespace) -> int:
    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    out = Path(args.out) if args.out else path.with_suffix(".gds")
    save_gds(layout, tech, out, name=out.stem)
    print(f"Wrote GDSII: {out} ({len(export_gds(layout, tech, name=out.stem))} bytes)")
    return 0


def cmd_convert(args: argparse.Namespace) -> int:
    src = Path(args.input)
    dst = Path(args.output)
    tech = rules_for_layout(src, args.rules)
    if src.suffix.lower() == ".cif":
        layout = import_cif(src.read_bytes(), tech, name=dst.stem if dst.suffix.lower() not in (".cif",) else src.stem)
    else:
        layout = load_msk(src)
    if dst.suffix.lower() == ".cif":
        dst.write_text(export_cif(layout, tech), encoding="latin-1", errors="replace")
    elif dst.suffix.lower() in (".gds", ".gds2", ".gdsii"):
        save_gds(layout, tech, dst, name=dst.stem)
    elif dst.suffix.lower() in (".msk", ""):
        layout.name = dst.stem
        layout.path = dst
        layout.fig_path = str(dst)
        layout.ffig_path = str(dst)
        save_msk(layout, dst)
    else:
        raise SystemExit(f"unsupported output format: {dst.suffix}")
    print(f"Wrote {dst} ({len(layout.rects)} rectangles)")
    return 0


def cmd_compile_verilog(args: argparse.Namespace) -> int:
    from .verilog import compile_verilog, parse_verilog

    text = Path(args.input).read_text(encoding="latin-1")
    module, errors = parse_verilog(text)
    if errors:
        for err in errors:
            print(f"error: {err}", file=sys.stderr)
        return 1
    tech = rules_for_layout(None, args.rules)
    layout = compile_verilog(module, tech)
    out = Path(args.out)
    layout.name = out.stem
    layout.fig_path = str(out)
    layout.ffig_path = str(out)
    save_msk(layout, out)
    print(f"Compiled {len(module.instances)} gates into {len(layout.rects)} rectangles: {out}")
    return 0


def cmd_gui(args: argparse.Namespace) -> int:
    from .gui import run_gui

    return run_gui(args.file)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="siliconcanvas", description="SiliconCanvas layout editor and simulator")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("gui", help="open the desktop editor")
    p.add_argument("file", nargs="?")
    p.set_defaults(func=cmd_gui)

    p = sub.add_parser("info", help="show layout metadata")
    p.add_argument("file")
    p.add_argument("--rules")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("drc", help="run design rule checks")
    p.add_argument("file")
    p.add_argument("--rules")
    p.add_argument("--json", action="store_true")
    p.add_argument("--limit", type=int, default=40)
    p.set_defaults(func=cmd_drc)

    p = sub.add_parser("extract", help="extract a transistor netlist")
    p.add_argument("file")
    p.add_argument("--rules")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_extract)

    p = sub.add_parser("simulate", help="run transient simulation")
    p.add_argument("file")
    p.add_argument("--rules")
    p.add_argument("--out", help="write a .dat waveform table")
    p.add_argument("--dt-ps", type=float)
    p.add_argument("--max-steps", type=int, default=1500)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_simulate)

    p = sub.add_parser("convert", help="convert between .MSK and .CIF")
    p.add_argument("input")
    p.add_argument("output")
    p.add_argument("--rules")
    p.set_defaults(func=cmd_convert)

    p = sub.add_parser("gds", help="export a GDSII stream")
    p.add_argument("file")
    p.add_argument("--rules")
    p.add_argument("-o", "--out")
    p.set_defaults(func=cmd_gds)

    p = sub.add_parser("spice", help="export a SPICE deck for ngspice")
    p.add_argument("file")
    p.add_argument("--rules")
    p.add_argument("-o", "--out", help="write deck to file instead of stdout")
    p.set_defaults(func=cmd_spice)

    p = sub.add_parser("op", help="DC operating point")
    p.add_argument("file")
    p.add_argument("--rules")
    p.add_argument("--time-ns", type=float, default=0.0)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_op)

    p = sub.add_parser("ac", help="small-signal AC analysis")
    p.add_argument("file")
    p.add_argument("--rules")
    p.add_argument("--input", help="input source/net name (default: first clock/pulse/sine)")
    p.add_argument("--time-ns", type=float, default=0.0, help="bias time for the operating point")
    p.add_argument("--f-start", type=float, default=1e3)
    p.add_argument("--f-stop", type=float, default=1e9)
    p.add_argument("--points", type=int, default=41)
    p.add_argument("--out", help="write magnitude CSV")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_ac)

    p = sub.add_parser("measure", help="waveform measurements (delay, rise/fall, min/max)")
    p.add_argument("file")
    p.add_argument("--rules")
    p.add_argument("--signal")
    p.add_argument("--threshold", type=float, default=0.5)
    p.add_argument("--dt-ps", type=float)
    p.add_argument("--max-steps", type=int, default=1500)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_measure)

    p = sub.add_parser("fft", help="FFT spectrum of simulated signals")
    p.add_argument("file")
    p.add_argument("--rules")
    p.add_argument("--signal")
    p.add_argument("--top", type=int, default=5)
    p.add_argument("--dt-ps", type=float)
    p.add_argument("--max-steps", type=int, default=1500)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_fft)

    p = sub.add_parser("parasitics", help="estimate metal resistance and capacitance")
    p.add_argument("file")
    p.add_argument("--rules")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_parasitics)

    p = sub.add_parser("compile-verilog", help="compile a DSCH-style Verilog netlist to .MSK")
    p.add_argument("input")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--rules")
    p.set_defaults(func=cmd_compile_verilog)

    p = sub.add_parser("version", help="print version")
    p.set_defaults(func=lambda a: (print(f"siliconcanvas {VERSION}"), 0)[1])
    return parser


COMMANDS = {"gui", "info", "drc", "extract", "simulate", "convert", "gds", "spice", "op", "ac", "measure", "fft", "parasitics", "compile-verilog", "version"}


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if not argv:
        argv = ["gui"]
    elif not argv[0].startswith("-") and argv[0] not in COMMANDS and Path(argv[0]).exists():
        argv = ["gui", *argv]
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
