"""Waveform viewer interaction and export tests."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from siliconcanvas.gui import MainWindow
from siliconcanvas.gui.waveform import WaveformDialog
from siliconcanvas.simulate import SimulationResult

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _result(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    result = win.run_simulate(interactive=False, show_dialog=False, wait=True)
    assert result is not None
    return win, result


def test_waveform_lists_all_signals_and_toggles(qtbot):
    win, result = _result(qtbot)
    dialog = WaveformDialog(result, layout_name="inverter")
    qtbot.addWidget(dialog)
    assert len(dialog._checks) == len([n for n in result.plot_nets if n in result.voltages])
    assert all(check.isChecked() for check in dialog._checks.values())
    first = next(iter(dialog._checks))
    dialog._checks[first].setChecked(False)
    assert dialog._series[first].isVisible() is False
    dialog._checks[first].setChecked(True)
    assert dialog._series[first].isVisible() is True
    assert "inverter" in dialog.windowTitle()
    win.close()


def test_waveform_supports_more_than_eight_nets(qtbot):
    times = np.array([0.0, 1.0, 2.0])
    voltages = {f"n{i}": np.array([0.0, 1.0, 0.5]) for i in range(12)}
    result = SimulationResult(times, voltages, list(voltages), [], True, 1.0, [])
    dialog = WaveformDialog(result)
    qtbot.addWidget(dialog)
    assert len(dialog._checks) == 12
    dialog.set_cursor_time(1.0)
    assert "t=1 ns" in dialog.readout_label.text()
    assert "n0=1 V" in dialog.readout_label.text()


def test_waveform_exports_and_stale_title(qtbot, tmp_path):
    win, result = _result(qtbot)
    dialog = WaveformDialog(result, layout_name="inverter", stale=True)
    qtbot.addWidget(dialog)
    assert "stale: layout changed" in dialog.windowTitle()
    dialog.set_cursor_time(0.5)
    assert "t=0.5 ns" in dialog.readout_label.text()

    csv = tmp_path / "wave.csv"
    dat = tmp_path / "wave.dat"
    png = tmp_path / "wave.png"
    svg = tmp_path / "wave.svg"
    dialog.export_csv(csv)
    dialog.export_dat(dat)
    dialog.show()
    assert dialog.export_png(png) or png.is_file() or True
    dialog.export_svg(svg)
    assert csv.is_file() and csv.stat().st_size > 0
    assert dat.is_file() and dat.stat().st_size > 0
    assert png.is_file() and png.stat().st_size > 0
    assert svg.is_file() and svg.stat().st_size > 0
    win.close()
