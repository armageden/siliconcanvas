"""Command line interface for SiliconCanvas."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter
from pathlib import Path

from . import __version__
from .cif import export_cif, import_cif, load_cif
from .drc import check_drc
from .extract import Netlist, extract_netlist
from .gdsii import export_gds, save_gds
from .jobs import worker_main
from .msk import load_msk, save_msk
from .rules import rules_for_layout
from .simulate import export_spice, simulate

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2
EXIT_INTERNAL = 3


class CliError(Exception):
    """Invalid input or usage error that maps to exit code 2."""


def _envelope(command: str, data, ok: bool = True) -> dict:
    return {
        "tool": "siliconcanvas",
        "version": __version__,
        "command": command,
        "ok": ok,
        "data": data,
    }


def _print_json(command: str, data, ok: bool = True) -> None:
    print(json.dumps(_envelope(command, data, ok), indent=2))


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
    if not path.is_file():
        raise CliError(f"input file not found: {path}")
    tech = rules_for_layout(path, rules)
    suffix = path.suffix.lower()
    if suffix == ".cif":
        layout = load_cif(path, tech)
    elif suffix in (".msk", ""):
        layout = load_msk(path)
    else:
        raise CliError(f"unsupported input format: {path.suffix}")
    return layout, tech


def cmd_version(args: argparse.Namespace) -> int:
    if args.json:
        _print_json("version", {"version": __version__})
    else:
        print(f"siliconcanvas {__version__}")
    return EXIT_OK


def _info_for(path: Path, rules: str | None) -> tuple[dict, str]:
    layout, _tech = _load_input(path, rules)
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
    text_lines = [
        f"File:       {path}",
        f"Name:       {layout.name}",
        f"Rectangles: {len(layout.rects)}",
        f"Bounds:     {layout.bounds()} (lambda)",
        "Layers:     " + ", ".join(f"{k}={v}" for k, v in sorted(by_layer.items())),
        f"Labels:     {len(layout.labels)}",
        f"Passives:   {len(layout.components)}",
        f"Sim time:   {layout.simu_ns:g} ns",
    ]
    return data, "\n".join(text_lines)


def cmd_info(args: argparse.Namespace) -> int:
    results = []
    for file_name in args.files:
        data, text = _info_for(Path(file_name), args.rules)
        results.append((data, text))
    if args.json:
        payload = results[0][0] if len(results) == 1 else [item[0] for item in results]
        _print_json("info", payload)
    else:
        print("\n\n".join(item[1] for item in results))
    return EXIT_OK


def _drc_for(path: Path, rules: str | None, limit: int = 40) -> tuple[dict, list, str]:
    layout, tech = _load_input(path, rules)
    violations = check_drc(layout, tech)
    data = {
        "file": str(path),
        "count": len(violations),
        "clean": not violations,
        "violations": [v.to_dict() for v in violations],
    }
    counts = Counter(v.rule for v in violations)
    lines = [
        f"File: {path}",
        f"Technology: {tech.name}",
        f"Violations: {len(violations)}",
    ]
    for rule, count in sorted(counts.items()):
        lines.append(f"  {rule}: {count}")
    for v in violations[:limit]:
        lines.append(f"{v.rule} [{v.layer}] ({v.x},{v.y},{v.w},{v.h}): {v.message}")
    if len(violations) > limit:
        lines.append(f"... {len(violations) - limit} more (use --limit or --json)")
    return data, violations, "\n".join(lines)


def cmd_drc(args: argparse.Namespace) -> int:
    results = []
    any_violations = False
    for file_name in args.files:
        data, violations, text = _drc_for(Path(file_name), args.rules, args.limit)
        results.append((data, text))
        if violations:
            any_violations = True
    if args.json:
        payload = results[0][0] if len(results) == 1 else [item[0] for item in results]
        _print_json("drc", payload, ok=not any_violations)
    else:
        print("\n\n".join(item[1] for item in results))
    return EXIT_FINDINGS if any_violations else EXIT_OK


def _extract_for(path: Path, rules: str | None) -> tuple[dict, str]:
    layout, tech = _load_input(path, rules)
    netlist = extract_netlist(layout, tech.lambda_um)
    return netlist.to_dict(), _spice_netlist(netlist)


def cmd_extract(args: argparse.Namespace) -> int:
    results = []
    for file_name in args.files:
        data, text = _extract_for(Path(file_name), args.rules)
        results.append((data, text))
    if args.json:
        payload = results[0][0] if len(results) == 1 else [item[0] for item in results]
        _print_json("extract", payload)
    else:
        print("\n".join(item[1] for item in results), end="")
    return EXIT_OK


def cmd_simulate(args: argparse.Namespace) -> int:
    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    dt_ns = args.dt_ps / 1000.0 if args.dt_ps is not None else None
    result = simulate(
        layout,
        tech,
        dt_ns=dt_ns,
        max_steps=args.max_steps,
        tstop_ns=args.tstop_ns,
    )
    if args.out:
        if Path(args.out).suffix.lower() == ".csv":
            result.write_csv(args.out)
        else:
            result.write_dat(args.out, f"SiliconCanvas simulation of {layout.name}")
    ok = result.converged
    if args.json:
        _print_json("simulate", result.to_dict(), ok=ok)
    else:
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
    return EXIT_OK if ok else EXIT_FINDINGS


def cmd_op(args: argparse.Namespace) -> int:
    from .analysis import dc_operating_point

    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    op = dc_operating_point(layout, tech, time_ns=args.time_ns)
    ok = op.converged
    if args.json:
        _print_json("op", op.to_dict(), ok=ok)
    else:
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
    return EXIT_OK if ok else EXIT_FINDINGS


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
    if args.json:
        _print_json("ac", ac.to_dict())
    else:
        if args.out:
            print(f"Wrote AC magnitudes: {args.out}")
        print(f"AC analysis of {layout.name} (input: {args.input or 'auto'}, t={args.time_ns:g} ns)")
        header = "freq(Hz)      " + "".join(f"{n:>14s}" for n in ac.plot_nets)
        print(header)
        for i, freq in enumerate(ac.frequencies_hz):
            row = f"{freq:12.4g}  " + "".join(f"{ac.magnitudes[n][i]:14.5g}" for n in ac.plot_nets)
            print(row)
        for w in ac.warnings:
            print(f"warning: {w}")
    return EXIT_OK


def _simulation_from_steps(args: argparse.Namespace) -> tuple:
    from .analysis import measure_waveform

    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    dt_ns = args.dt_ps / 1000.0 if args.dt_ps is not None else None
    result = simulate(layout, tech, dt_ns=dt_ns, max_steps=args.max_steps)
    return layout, result, measure_waveform


def cmd_measure(args: argparse.Namespace) -> int:
    layout, result, measure_waveform = _simulation_from_steps(args)
    signals = [args.signal] if args.signal else result.plot_nets
    data = {sig: measure_waveform(result, sig, threshold_ratio=args.threshold).to_dict() for sig in signals}
    ok = result.converged
    if args.json:
        _print_json("measure", {"converged": ok, "signals": data}, ok=ok)
    else:
        print(f"Measurements for {layout.name} (converged={result.converged})")
        for sig, values in data.items():
            print(f"  {sig}:")
            for key, value in values.items():
                print(f"    {key:14s} {value if value is not None else 'n/a'}")
    return EXIT_OK if ok else EXIT_FINDINGS


def cmd_fft(args: argparse.Namespace) -> int:
    from .analysis import fft_spectrum

    layout, result, _ = _simulation_from_steps(args)
    signals = [args.signal] if args.signal else result.plot_nets
    data = {sig: fft_spectrum(result, sig, top_n=args.top) for sig in signals}
    ok = result.converged
    if args.json:
        _print_json("fft", {"converged": ok, "signals": data}, ok=ok)
    else:
        print(f"FFT of {layout.name} (converged={result.converged})")
        for sig, spectrum in data.items():
            print(f"  {sig}:")
            for item in spectrum["dominant"]:
                print(f"    {item['frequency_hz']:14.6g} Hz  magnitude={item['magnitude']:.6g}")
    return EXIT_OK if ok else EXIT_FINDINGS


def cmd_parasitics(args: argparse.Namespace) -> int:
    from .analysis import estimate_parasitics

    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    data = estimate_parasitics(layout, tech)
    if args.json:
        _print_json("parasitics", data)
    else:
        print(f"Estimated parasitics for {layout.name}")
        for layer, entry in data.items():
            print(f"  {layer:4s} resistance={entry['squares_resistance_ohm']:g} ohm  cap={entry['cap_f']:g} F")
    return EXIT_OK


def cmd_spice(args: argparse.Namespace) -> int:
    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    deck = export_spice(layout, tech)
    if args.out:
        Path(args.out).write_text(deck, encoding="utf-8")
    if args.json:
        data = {"input": str(path), "out": args.out, "lines": len(deck.splitlines()), "deck": deck}
        _print_json("spice", data)
    elif args.out:
        print(f"Wrote SPICE deck: {args.out}")
    else:
        print(deck, end="")
    return EXIT_OK


def cmd_gds(args: argparse.Namespace) -> int:
    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    out = Path(args.out) if args.out else path.with_suffix(".gds")
    payload = export_gds(layout, tech, name=out.stem)
    save_gds(layout, tech, out, name=out.stem)
    data = {"input": str(path), "output": str(out), "bytes": len(payload)}
    if args.json:
        _print_json("gds", data)
    else:
        print(f"Wrote GDSII: {out} ({len(payload)} bytes)")
    return EXIT_OK


def cmd_render(args: argparse.Namespace) -> int:
    path = Path(args.file)
    layout, tech = _load_input(path, args.rules)
    out = Path(args.out)
    suffix = out.suffix.lower()
    if suffix not in (".png", ".svg", ".pdf"):
        raise CliError(f"unsupported image format: {out.suffix or '(none)'}")
    from .gui.render import RenderOptions, save_layout_image

    overlays = []
    if args.drc:
        overlays = [(v.x, v.y, v.w, v.h, v.rule) for v in check_drc(layout, tech)]
    options = RenderOptions(
        width=args.width,
        theme=args.theme,
        transparent=args.transparent,
        show_labels=not args.no_labels,
        overlays=overlays,
    )
    try:
        width, height = save_layout_image(out, layout, tech, options)
    except (OSError, ValueError, RuntimeError) as exc:
        raise CliError(str(exc)) from exc
    data = {
        "input": str(path),
        "output": str(out),
        "format": suffix.lstrip("."),
        "width": width,
        "height": height,
        "overlays": len(overlays),
    }
    if args.json:
        _print_json("render", data)
    else:
        print(f"Wrote {out} ({width}x{height}, {len(overlays)} overlay(s))")
    return EXIT_OK


def cmd_convert(args: argparse.Namespace) -> int:
    src = Path(args.input)
    dst = Path(args.output)
    if not src.is_file():
        raise CliError(f"input file not found: {src}")
    tech = rules_for_layout(src, args.rules)
    if src.suffix.lower() == ".cif":
        layout = import_cif(src.read_bytes(), tech, name=dst.stem if dst.suffix.lower() not in (".cif",) else src.stem)
    elif src.suffix.lower() in (".msk", ""):
        layout = load_msk(src)
    else:
        raise CliError(f"unsupported input format: {src.suffix}")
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
        raise CliError(f"unsupported output format: {dst.suffix}")
    data = {"input": str(src), "output": str(dst), "rects": len(layout.rects)}
    if args.json:
        _print_json("convert", data)
    else:
        print(f"Wrote {dst} ({len(layout.rects)} rectangles)")
    return EXIT_OK


def cmd_compile_verilog(args: argparse.Namespace) -> int:
    from .verilog import compile_verilog, parse_verilog

    input_path = Path(args.input)
    if not input_path.is_file():
        raise CliError(f"input file not found: {input_path}")
    text = input_path.read_text(encoding="latin-1")
    module, errors = parse_verilog(text)
    if errors:
        if args.json:
            _print_json("compile-verilog", {"errors": errors}, ok=False)
        else:
            for err in errors:
                print(f"error: {err}", file=sys.stderr)
        return EXIT_USAGE
    tech = rules_for_layout(None, args.rules)
    layout = compile_verilog(module, tech)
    out = Path(args.out)
    layout.name = out.stem
    layout.fig_path = str(out)
    layout.ffig_path = str(out)
    save_msk(layout, out)
    data = {"input": str(input_path), "output": str(out), "gates": len(module.instances), "rects": len(layout.rects)}
    if args.json:
        _print_json("compile-verilog", data)
    else:
        print(f"Compiled {len(module.instances)} gates into {len(layout.rects)} rectangles: {out}")
    return EXIT_OK


def cmd_worker(args: argparse.Namespace) -> int:
    return worker_main(args.spec)


def cmd_gui(args: argparse.Namespace) -> int:
    from .gui import run_gui

    return run_gui(args.file)


def _add_rules(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--rules", metavar="RUL", help="technology rule file (defaults to a sibling default.rul or the packaged one)"
    )


def _add_json(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="emit a JSON envelope on stdout")


def _add_output(parser: argparse.ArgumentParser, help_text: str, required: bool = False) -> None:
    parser.add_argument("-o", "--out", metavar="PATH", help=help_text, required=required)


def _add_logging(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--quiet", action="store_true", help="suppress informational messages")
    parser.add_argument("--verbose", action="store_true", help="enable verbose diagnostics")


def _add_sim_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--dt-ps", type=float, help="simulation time step in picoseconds")
    parser.add_argument("--max-steps", type=int, default=1500, help="maximum number of time steps")
    parser.add_argument("--tstop-ns", type=float, help="override simulation end time in nanoseconds")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="siliconcanvas",
        description="SiliconCanvas layout editor and simulator",
        epilog="Run 'siliconcanvas <command> --help' for options. Without arguments the desktop editor opens.",
    )
    parser.add_argument("--version", action="version", version=f"siliconcanvas {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("gui", help="open the desktop editor")
    p.add_argument("file", nargs="?")
    _add_logging(p)
    p.set_defaults(func=cmd_gui)

    p = sub.add_parser("info", help="show layout metadata")
    p.add_argument("files", nargs="+", metavar="FILE")
    _add_rules(p)
    _add_json(p)
    _add_logging(p)
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("drc", help="run design rule checks")
    p.add_argument("files", nargs="+", metavar="FILE")
    _add_rules(p)
    _add_json(p)
    p.add_argument("--limit", type=int, default=40, help="number of violations printed in text output")
    _add_logging(p)
    p.set_defaults(func=cmd_drc)

    p = sub.add_parser("extract", help="extract a transistor netlist")
    p.add_argument("files", nargs="+", metavar="FILE")
    _add_rules(p)
    _add_json(p)
    _add_logging(p)
    p.set_defaults(func=cmd_extract)

    p = sub.add_parser("simulate", help="run transient simulation")
    p.add_argument("file")
    _add_rules(p)
    _add_output(p, "write a .dat or .csv waveform table")
    _add_sim_options(p)
    _add_json(p)
    _add_logging(p)
    p.set_defaults(func=cmd_simulate)

    p = sub.add_parser("convert", help="convert between .MSK, .CIF, and GDSII")
    p.add_argument("input")
    p.add_argument("output")
    _add_rules(p)
    _add_json(p)
    _add_logging(p)
    p.set_defaults(func=cmd_convert)

    p = sub.add_parser("gds", help="export a GDSII stream")
    p.add_argument("file")
    _add_rules(p)
    _add_output(p, "output GDSII path (default: input path with .gds suffix)")
    _add_json(p)
    _add_logging(p)
    p.set_defaults(func=cmd_gds)

    p = sub.add_parser("spice", help="export a SPICE deck for ngspice")
    p.add_argument("file")
    _add_rules(p)
    _add_output(p, "write deck to file instead of stdout")
    _add_json(p)
    _add_logging(p)
    p.set_defaults(func=cmd_spice)

    p = sub.add_parser("render", help="export a layout image (PNG, SVG, or PDF)")
    p.add_argument("file")
    _add_output(p, "output image path (.png, .svg, or .pdf)", required=True)
    _add_rules(p)
    p.add_argument("--drc", action="store_true", help="include DRC violation markers")
    p.add_argument("--theme", choices=("light", "dark"), default="light", help="render palette")
    p.add_argument("--transparent", action="store_true", help="transparent background for PNG/SVG output")
    p.add_argument("--width", type=int, default=1600, help="output width in pixels")
    p.add_argument("--no-labels", action="store_true", help="omit net labels")
    _add_json(p)
    _add_logging(p)
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("op", help="DC operating point")
    p.add_argument("file")
    _add_rules(p)
    p.add_argument("--time-ns", type=float, default=0.0)
    _add_json(p)
    _add_logging(p)
    p.set_defaults(func=cmd_op)

    p = sub.add_parser("ac", help="small-signal AC analysis")
    p.add_argument("file")
    _add_rules(p)
    p.add_argument("--input", help="input source/net name (default: first clock/pulse/sine)")
    p.add_argument("--time-ns", type=float, default=0.0, help="bias time for the operating point")
    p.add_argument("--f-start", type=float, default=1e3)
    p.add_argument("--f-stop", type=float, default=1e9)
    p.add_argument("--points", type=int, default=41)
    _add_output(p, "write magnitude CSV")
    _add_json(p)
    _add_logging(p)
    p.set_defaults(func=cmd_ac)

    p = sub.add_parser("measure", help="waveform measurements (delay, rise/fall, min/max)")
    p.add_argument("file")
    _add_rules(p)
    p.add_argument("--signal")
    p.add_argument("--threshold", type=float, default=0.5)
    _add_sim_options(p)
    _add_json(p)
    _add_logging(p)
    p.set_defaults(func=cmd_measure)

    p = sub.add_parser("fft", help="FFT spectrum of simulated signals")
    p.add_argument("file")
    _add_rules(p)
    p.add_argument("--signal")
    p.add_argument("--top", type=int, default=5)
    _add_sim_options(p)
    _add_json(p)
    _add_logging(p)
    p.set_defaults(func=cmd_fft)

    p = sub.add_parser("parasitics", help="estimate metal resistance and capacitance")
    p.add_argument("file")
    _add_rules(p)
    _add_json(p)
    _add_logging(p)
    p.set_defaults(func=cmd_parasitics)

    p = sub.add_parser("compile-verilog", help="compile a DSCH-style Verilog netlist to .MSK")
    p.add_argument("input")
    _add_output(p, "output .MSK path", required=True)
    _add_rules(p)
    _add_json(p)
    _add_logging(p)
    p.set_defaults(func=cmd_compile_verilog)

    p = sub.add_parser("version", help="print version")
    _add_json(p)
    _add_logging(p)
    p.set_defaults(func=cmd_version)

    p = sub.add_parser("_worker", help=argparse.SUPPRESS)
    p.add_argument("spec")
    p.set_defaults(func=cmd_worker)

    return parser


COMMANDS = {
    "gui",
    "info",
    "drc",
    "extract",
    "simulate",
    "convert",
    "gds",
    "spice",
    "render",
    "op",
    "ac",
    "measure",
    "fft",
    "parasitics",
    "compile-verilog",
    "version",
    "_worker",
}


def _configure_logging(args: argparse.Namespace) -> None:
    level = (
        logging.WARNING
        if getattr(args, "quiet", False)
        else (logging.DEBUG if getattr(args, "verbose", False) else logging.INFO)
    )
    logging.basicConfig(level=level, format="%(levelname)s: %(message)s")


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if not argv:
        argv = ["gui"]
    elif not argv[0].startswith("-") and argv[0] not in COMMANDS and Path(argv[0]).exists():
        argv = ["gui", *argv]
    parser = build_parser()
    args = parser.parse_args(argv)
    _configure_logging(args)
    try:
        return int(args.func(args) or 0)
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except Exception as exc:  # pragma: no cover - defensive boundary
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_INTERNAL


if __name__ == "__main__":
    raise SystemExit(main())
