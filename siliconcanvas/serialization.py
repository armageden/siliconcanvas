"""JSON-compatible transport helpers for background jobs."""

from __future__ import annotations

import numpy as np

from .drc import Violation
from .extract import Netlist, Passive, Transistor
from .simulate import SimulationResult


def simulation_result_to_wire(result: SimulationResult) -> dict:
    return {
        "time_ns": [float(v) for v in result.time_ns],
        "voltages": {name: [float(v) for v in values] for name, values in result.voltages.items()},
        "plot_nets": list(result.plot_nets),
        "warnings": list(result.warnings),
        "converged": bool(result.converged),
        "timestep_ns": float(result.timestep_ns),
        "source_nets": list(result.source_nets),
    }


def simulation_result_from_wire(data: dict) -> SimulationResult:
    return SimulationResult(
        time_ns=np.asarray(data.get("time_ns", []), dtype=float),
        voltages={name: np.asarray(values, dtype=float) for name, values in data.get("voltages", {}).items()},
        plot_nets=list(data.get("plot_nets", [])),
        warnings=list(data.get("warnings", [])),
        converged=bool(data.get("converged", True)),
        timestep_ns=float(data.get("timestep_ns", 0.0)),
        source_nets=list(data.get("source_nets", [])),
    )


def violations_from_wire(items: list[dict]) -> list[Violation]:
    out: list[Violation] = []
    for item in items:
        x, y, w, h = item.get("bbox", [0, 0, 0, 0])
        out.append(
            Violation(
                rule=str(item.get("rule", "")),
                message=str(item.get("message", "")),
                layer=str(item.get("layer", "")),
                x=int(x),
                y=int(y),
                w=int(w),
                h=int(h),
                measured=item.get("measured"),
                required=item.get("required"),
                hint=str(item.get("hint", "")),
            )
        )
    return out


def netlist_to_wire(netlist: Netlist) -> dict:
    return netlist.to_dict()


def netlist_from_wire(data: dict, lambda_um: float = 0.1) -> Netlist:
    transistors = [
        Transistor(
            name=item["name"],
            kind=item["kind"],
            gate=item["gate"],
            source=item["source"],
            drain=item["drain"],
            bulk=item["bulk"],
            layer=item["layer"],
            x=int(item["bbox"][0]),
            y=int(item["bbox"][1]),
            w=int(item["bbox"][2]),
            h=int(item["bbox"][3]),
            length=int(item["length_lambda"]),
            width=int(item["width_lambda"]),
            lambda_um=lambda_um,
        )
        for item in data.get("transistors", [])
    ]
    passives = [
        Passive(
            name=item["name"],
            kind=item["kind"],
            value=item.get("value"),
            raw_spec=item.get("raw_spec", ""),
            net=item["net"],
            x=int(item.get("location", [0, 0])[0]),
            y=int(item.get("location", [0, 0])[1]),
        )
        for item in data.get("passives", [])
    ]
    return Netlist(
        layout_name=str(data.get("layout", "")),
        nets=list(data.get("nets", [])),
        transistors=transistors,
        passives=passives,
        label_bindings={int(key): value for key, value in data.get("label_bindings", {}).items()},
        net_aliases={key: list(values) for key, values in data.get("net_aliases", {}).items()},
        warning_messages=list(data.get("warnings", [])),
        floating_nwells=list(data.get("floating_nwells", [])),
    )
