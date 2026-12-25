"""Transport round trips and direct job execution."""

from __future__ import annotations

from pathlib import Path

from siliconcanvas.drc import check_drc
from siliconcanvas.extract import extract_netlist
from siliconcanvas.jobs import execute_job
from siliconcanvas.msk import dumps_msk, load_msk
from siliconcanvas.rules import rules_for_layout
from siliconcanvas.serialization import (
    netlist_from_wire,
    netlist_to_wire,
    simulation_result_from_wire,
    simulation_result_to_wire,
    violations_from_wire,
)
from siliconcanvas.simulate import simulate

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_violation_roundtrip():
    path = FIXTURES / "violations.MSK"
    layout = load_msk(path)
    tech = rules_for_layout(path)
    original = check_drc(layout, tech)
    assert original
    again = violations_from_wire([v.to_dict() for v in original])
    assert again == original


def test_netlist_roundtrip_uses_tech_lambda():
    path = FIXTURES / "inverter.MSK"
    layout = load_msk(path)
    tech = rules_for_layout(path)
    original = extract_netlist(layout, tech.lambda_um)
    again = netlist_from_wire(netlist_to_wire(original), tech.lambda_um)
    assert again.layout_name == original.layout_name
    assert again.nets == original.nets
    assert len(again.transistors) == len(original.transistors)
    assert again.transistors[0].channel_length_um == original.transistors[0].channel_length_um
    assert again.floating_nwells == original.floating_nwells


def test_simulation_roundtrip():
    path = FIXTURES / "inverter.MSK"
    layout = load_msk(path)
    tech = rules_for_layout(path)
    result = simulate(layout, tech, max_steps=120)
    again = simulation_result_from_wire(simulation_result_to_wire(result))
    assert again.converged == result.converged
    assert again.plot_nets == result.plot_nets
    assert again.source_nets == result.source_nets
    assert list(again.time_ns) == list(result.time_ns)
    for name, values in result.voltages.items():
        assert list(again.voltages[name]) == list(values)


def test_execute_job_emits_progress_and_result(tmp_path):
    layout_path = FIXTURES / "inverter.MSK"
    layout = load_msk(layout_path)
    tech = rules_for_layout(layout_path)
    layout_copy = tmp_path / "layout.MSK"
    layout_copy.write_text(dumps_msk(layout), encoding="utf-8")
    rules_copy = tmp_path / "rules.rul"
    rules_copy.write_text(tech.raw_text, encoding="utf-8")
    events = []
    execute_job(
        {
            "kind": "simulate",
            "layout_path": str(layout_copy),
            "rules_path": str(rules_copy),
            "options": {"max_steps": 80},
        },
        events.append,
    )
    progress = [event for event in events if event["event"] == "progress"]
    results = [event for event in events if event["event"] == "result"]
    assert progress and progress[-1]["done"] == progress[-1]["total"]
    assert len(results) == 1
    data = results[0]["data"]
    assert data["converged"] is True
    assert data["time_ns"]
