"""Background job execution and JSON-lines worker protocol."""

from __future__ import annotations

import json
import sys
import time
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .analysis import (
    ac_analysis,
    dc_operating_point,
    estimate_parasitics,
    fft_spectrum,
    measure_waveform,
)
from .drc import check_drc
from .extract import extract_netlist
from .msk import load_msk
from .rules import rules_for_layout
from .serialization import (
    netlist_to_wire,
    simulation_result_from_wire,
    simulation_result_to_wire,
)
from .simulate import simulate

JOB_KINDS = ("drc", "extract", "simulate", "op", "ac", "measure", "fft", "parasitics")


def execute_job(spec: dict[str, Any], emit: Callable[[dict[str, Any]], None]) -> None:
    kind = str(spec.get("kind", ""))
    if kind not in JOB_KINDS:
        raise ValueError(f"unknown job kind: {kind}")
    layout_path = Path(spec["layout_path"])
    layout = load_msk(layout_path)
    rules_path = spec.get("rules_path")
    tech = rules_for_layout(None, rules_path) if rules_path else rules_for_layout(layout_path)
    options = spec.get("options") or {}

    def progress(done: int, total: int, message: str = "") -> None:
        emit({"event": "progress", "kind": kind, "done": done, "total": total, "message": message})

    if kind == "drc":
        progress(0, 0, "Running DRC")
        violations = check_drc(layout, tech)
        emit({"event": "result", "kind": kind, "data": [violation.to_dict() for violation in violations]})
        return

    if kind == "extract":
        progress(0, 0, "Extracting netlist")
        netlist = extract_netlist(layout, tech.lambda_um)
        emit({"event": "result", "kind": kind, "data": netlist_to_wire(netlist)})
        return

    if kind == "op":
        progress(0, 0, "Solving DC operating point")
        op = dc_operating_point(layout, tech, time_ns=float(options.get("time_ns", 0.0)))
        emit({"event": "result", "kind": kind, "data": op.to_dict()})
        return

    if kind == "ac":
        progress(0, 0, "Solving small-signal AC")
        result = ac_analysis(
            layout,
            tech,
            f_start_hz=float(options.get("f_start_hz", 1e3)),
            f_stop_hz=float(options.get("f_stop_hz", 1e9)),
            points=int(options.get("points", 41)),
            input_net=options.get("input_net"),
            time_ns=float(options.get("time_ns", 0.0)),
        )
        emit({"event": "result", "kind": kind, "data": result.to_dict()})
        return

    if kind == "parasitics":
        progress(0, 0, "Estimating parasitics")
        emit({"event": "result", "kind": kind, "data": estimate_parasitics(layout, tech)})
        return

    def run_simulation() -> Any:
        if "simulation" in options:
            return simulation_result_from_wire(options["simulation"])
        dt_ps = options.get("dt_ps")
        dt_ns = float(dt_ps) / 1000.0 if dt_ps is not None else None
        max_steps = int(options.get("max_steps") or 1500)
        tstop_ns = options.get("tstop_ns")
        tie = bool(options.get("tie_floating_nwells", True))
        last_emit = [0.0]

        def on_progress(done: int, total: int) -> None:
            now = time.monotonic()
            if done == total or done == 0 or done % max(1, total // 50) == 0 or now - last_emit[0] > 0.1:
                last_emit[0] = now
                progress(done, total, "Simulating")

        return simulate(
            layout,
            tech,
            dt_ns=dt_ns,
            max_steps=max_steps,
            tie_floating_nwells=tie,
            tstop_ns=float(tstop_ns) if tstop_ns is not None else None,
            progress=on_progress,
        )

    if kind == "simulate":
        result = run_simulation()
        emit({"event": "result", "kind": kind, "data": simulation_result_to_wire(result)})
        return

    if kind in ("measure", "fft"):
        result = run_simulation()
        signal = options.get("signal")
        signals = [signal] if signal else result.plot_nets
        if kind == "measure":
            threshold = float(options.get("threshold", 0.5))
            data = {name: measure_waveform(result, name, threshold_ratio=threshold).to_dict() for name in signals}
        else:
            top_n = int(options.get("top_n", 5))
            data = {name: fft_spectrum(result, name, top_n=top_n) for name in signals}
        emit(
            {
                "event": "result",
                "kind": kind,
                "data": {
                    "simulation": simulation_result_to_wire(result),
                    "signals": data,
                    "converged": bool(result.converged),
                },
            }
        )
        return


def worker_main(spec_path: str) -> int:
    """Run one job from a spec file and emit JSON lines on stdout."""

    def emit(event: dict[str, Any]) -> None:
        sys.stdout.write(json.dumps(event) + "\n")
        sys.stdout.flush()

    try:
        spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
        execute_job(spec, emit)
        return 0
    except Exception as exc:
        emit(
            {
                "event": "error",
                "kind": "unknown",
                "message": str(exc),
                "traceback": traceback.format_exc(),
            }
        )
        return 1
