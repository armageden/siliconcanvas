"""Smoke tests that use self-authored fixtures and need no legacy corpus."""

from __future__ import annotations

from pathlib import Path

from siliconcanvas.drc import check_drc
from siliconcanvas.extract import extract_netlist
from siliconcanvas.msk import load_msk
from siliconcanvas.rules import rules_for_layout
from siliconcanvas.simulate import simulate
from siliconcanvas.verilog import compile_verilog, parse_verilog

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_inverter_fixture_is_drc_clean_and_simulates():
    path = FIXTURES / "inverter.MSK"
    layout = load_msk(path)
    tech = rules_for_layout(path)
    assert len(layout.rects) == 20
    assert check_drc(layout, tech) == []
    netlist = extract_netlist(layout, tech.lambda_um)
    assert len(netlist.transistors) == 2
    result = simulate(layout, tech, netlist, max_steps=300)
    assert result.converged


def test_nand2_fixture_is_drc_clean():
    path = FIXTURES / "nand2.MSK"
    layout = load_msk(path)
    tech = rules_for_layout(path)
    assert check_drc(layout, tech) == []
    assert len(extract_netlist(layout, tech.lambda_um).transistors) == 8


def test_violations_fixture_reports_rules():
    path = FIXTURES / "violations.MSK"
    layout = load_msk(path)
    tech = rules_for_layout(path)
    rules = {v.rule for v in check_drc(layout, tech)}
    assert "r301" in rules


def test_verilog_fixture_compiles():
    module, errors = parse_verilog((FIXTURES / "inverter.txt").read_text(encoding="utf-8"))
    assert errors == []
    layout = compile_verilog(module, rules_for_layout())
    assert len(layout.rects) == 20
