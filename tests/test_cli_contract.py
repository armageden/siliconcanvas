"""CLI contract tests: flags, JSON envelopes, exit codes, and batch mode."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


def run_cli(*args, cwd=ROOT):
    return subprocess.run(
        [sys.executable, "-m", "siliconcanvas", *args],
        cwd=cwd,
        text=True,
        capture_output=True,
    )


def parse_envelope(result):
    payload = json.loads(result.stdout)
    assert payload["tool"] == "siliconcanvas"
    assert payload["version"]
    assert "command" in payload
    assert isinstance(payload["ok"], bool)
    assert "data" in payload
    return payload


@pytest.mark.parametrize(
    ("args", "expected_code", "expected_command"),
    [
        (("info", "--json", str(FIXTURES / "inverter.MSK")), 0, "info"),
        (("drc", "--json", str(FIXTURES / "inverter.MSK")), 0, "drc"),
        (("drc", "--json", str(FIXTURES / "violations.MSK")), 1, "drc"),
        (("extract", "--json", str(FIXTURES / "inverter.MSK")), 0, "extract"),
        (("simulate", "--json", "--max-steps", "80", str(FIXTURES / "inverter.MSK")), 0, "simulate"),
        (("op", "--json", str(FIXTURES / "inverter.MSK")), 0, "op"),
        (("parasitics", "--json", str(FIXTURES / "inverter.MSK")), 0, "parasitics"),
        (("fft", "--json", "--max-steps", "80", "--top", "2", str(FIXTURES / "inverter.MSK")), 0, "fft"),
        (("measure", "--json", "--max-steps", "80", str(FIXTURES / "inverter.MSK")), 0, "measure"),
        (("version", "--json"), 0, "version"),
    ],
)
def test_json_envelopes_and_exit_codes(args, expected_code, expected_command):
    result = run_cli(*args)
    assert result.returncode == expected_code, result.stderr
    payload = parse_envelope(result)
    assert payload["command"] == expected_command
    assert payload["ok"] is (expected_code == 0)


def test_json_payload_shapes():
    info = parse_envelope(run_cli("info", "--json", str(FIXTURES / "inverter.MSK")))
    assert info["data"]["rects"] == 20

    clean = parse_envelope(run_cli("drc", "--json", str(FIXTURES / "inverter.MSK")))
    assert clean["data"]["clean"] is True

    bad = parse_envelope(run_cli("drc", "--json", str(FIXTURES / "violations.MSK")))
    assert bad["data"]["count"] == 3

    sim = parse_envelope(run_cli("simulate", "--json", "--max-steps", "80", str(FIXTURES / "inverter.MSK")))
    assert sim["data"]["converged"] is True
    assert len(sim["data"]["time_ns"]) == 81

    fft = parse_envelope(run_cli("fft", "--json", "--max-steps", "80", "--top", "2", str(FIXTURES / "inverter.MSK")))
    spectrum = next(iter(fft["data"]["signals"].values()))
    assert "frequencies_hz" in spectrum
    assert "magnitudes" in spectrum
    assert len(spectrum["dominant"]) == 2


def test_batch_drc_returns_list():
    result = run_cli(
        "drc",
        "--json",
        str(FIXTURES / "inverter.MSK"),
        str(FIXTURES / "nand2.MSK"),
    )
    assert result.returncode == 0
    payload = parse_envelope(result)
    assert isinstance(payload["data"], list)
    assert len(payload["data"]) == 2


def test_usage_errors_return_two(tmp_path):
    result = run_cli("info", str(tmp_path / "missing.MSK"))
    assert result.returncode == 2
    assert "not found" in result.stderr

    bad_input = tmp_path / "input.xyz"
    bad_input.write_text("data", encoding="utf-8")
    result = run_cli("convert", str(bad_input), str(tmp_path / "out.MSK"))
    assert result.returncode == 2
    assert "unsupported input format" in result.stderr


def test_file_commands_and_json(tmp_path):
    out_cif = tmp_path / "out.cif"
    result = run_cli("convert", "--json", str(FIXTURES / "inverter.MSK"), str(out_cif))
    assert result.returncode == 0
    payload = parse_envelope(result)
    assert payload["data"]["rects"] == 20
    assert out_cif.is_file()

    out_gds = tmp_path / "out.gds"
    result = run_cli("gds", "--json", "-o", str(out_gds), str(FIXTURES / "inverter.MSK"))
    assert result.returncode == 0
    assert parse_envelope(result)["data"]["bytes"] > 0
    assert out_gds.is_file()

    out_spice = tmp_path / "out.cir"
    result = run_cli("spice", "--json", "-o", str(out_spice), str(FIXTURES / "inverter.MSK"))
    assert result.returncode == 0
    assert "M1" in parse_envelope(result)["data"]["deck"]
    assert out_spice.is_file()

    out_ac = tmp_path / "ac.csv"
    result = run_cli("ac", "--json", "--out", str(out_ac), str(FIXTURES / "inverter.MSK"))
    assert result.returncode == 0
    assert parse_envelope(result)["command"] == "ac"
    assert out_ac.is_file()

    out_msk = tmp_path / "compiled.MSK"
    result = run_cli(
        "compile-verilog",
        "--json",
        "-o",
        str(out_msk),
        str(FIXTURES / "inverter.txt"),
    )
    assert result.returncode == 0
    payload = parse_envelope(result)
    assert payload["data"]["gates"] == 1
    assert out_msk.is_file()

    result = run_cli(
        "compile-verilog",
        "-o",
        str(tmp_path / "bad.MSK"),
        str(FIXTURES / "inverter.txt"),
        "--rules",
        str(tmp_path / "missing.rul"),
    )
    assert result.returncode == 2
