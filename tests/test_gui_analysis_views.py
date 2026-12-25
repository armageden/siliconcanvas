"""Analysis window table, plot, and export tests."""

from __future__ import annotations

import csv
import io
from pathlib import Path

from PySide6.QtGui import QImage

from siliconcanvas.analysis import (
    dc_operating_point,
    estimate_parasitics,
    fft_spectrum,
    measure_waveform,
)
from siliconcanvas.gui import MainWindow
from siliconcanvas.gui.analysis_views import (
    AcWindow,
    FftWindow,
    MeasurementWindow,
    OperatingPointWindow,
    ParasiticsWindow,
)
from siliconcanvas.msk import load_msk
from siliconcanvas.rules import rules_for_layout
from siliconcanvas.serialization import simulation_result_to_wire
from siliconcanvas.simulate import simulate

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _payloads():
    path = FIXTURES / "inverter.MSK"
    layout = load_msk(path)
    tech = rules_for_layout(path)
    op = dc_operating_point(layout, tech).to_dict()
    result = simulate(layout, tech, max_steps=80)
    signal = result.plot_nets[0] if result.plot_nets else next(iter(result.voltages))
    spectrum = fft_spectrum(result, signal, top_n=3)
    measurements = measure_waveform(result, signal).to_dict()
    parasitics = estimate_parasitics(layout, tech)
    ac = {
        "frequencies_hz": [1e3, 1e4, 1e5],
        "plot_nets": ["out"],
        "magnitudes": {"out": [100.0, 10.0, 1.0]},
        "phases_deg": {"out": [180.0, 170.0, 90.0]},
        "warnings": ["synthetic warning"],
    }
    return layout, result, op, signal, spectrum, measurements, parasitics, ac


def _export_all(window, qtbot, tmp_path, stem):
    window.show()
    qtbot.wait(20)
    csv_path = tmp_path / f"{stem}.csv"
    window.export_csv(csv_path)
    assert csv_path.is_file() and csv_path.stat().st_size > 0
    for extension in ("png", "svg", "pdf"):
        target = tmp_path / f"{stem}.{extension}"
        getattr(window, f"export_{extension}")(str(target))
        assert target.is_file() and target.stat().st_size > 0
        if extension == "png":
            assert not QImage(str(target)).isNull()
        elif extension == "svg":
            assert "<svg" in target.read_text(encoding="utf-8")
        else:
            assert target.read_bytes().startswith(b"%PDF-")
    return csv_path


def test_operating_point_window(qtbot, tmp_path):
    _layout, _result, op, *_ = _payloads()
    window = OperatingPointWindow(op, layout_name="inverter", stale=True)
    qtbot.addWidget(window)
    assert "inverter" in window.windowTitle()
    assert "stale: layout changed" in window.windowTitle()
    assert "Converged" in window.summary_label.text()
    assert window.voltages_table.rowCount() == len(op["voltages"])
    assert window.currents_table.rowCount() == len(op["currents"])
    assert window.plot.getPlotItem() is not None
    csv_path = _export_all(window, qtbot, tmp_path, "op")
    rows = list(csv.reader(io.StringIO(csv_path.read_text(encoding="utf-8"))))
    assert rows[0] == ["kind", "name", "value"]
    assert len(rows) == 1 + len(op["voltages"]) + len(op["currents"])


def test_ac_window(qtbot, tmp_path):
    *_, ac = _payloads()
    window = AcWindow(ac, layout_name="inverter")
    qtbot.addWidget(window)
    assert "inverter" in window.windowTitle()
    assert window.table.rowCount() == 3
    assert window.table.columnCount() == 3
    assert "synthetic warning" in window.summary_label.text()
    assert window.db_check.isChecked()
    window.db_check.setChecked(False)
    window.db_check.setChecked(True)
    csv_path = _export_all(window, qtbot, tmp_path, "ac")
    rows = list(csv.reader(io.StringIO(csv_path.read_text(encoding="utf-8"))))
    assert rows[0] == ["frequency_hz", "out_magnitude", "out_phase_deg"]
    assert len(rows) == 4


def test_fft_window(qtbot, tmp_path):
    _layout, _result, _op, _signal, spectrum, *_ = _payloads()
    window = FftWindow({"out": spectrum, "in": spectrum}, converged=True, layout_name="inverter")
    qtbot.addWidget(window)
    assert window.signal_combo.count() == 2
    assert window.table.rowCount() == len(spectrum["dominant"])
    window.signal_combo.setCurrentText("in")
    assert window.table.rowCount() == len(spectrum["dominant"])
    csv_path = _export_all(window, qtbot, tmp_path, "fft")
    rows = list(csv.reader(io.StringIO(csv_path.read_text(encoding="utf-8"))))
    assert rows[0] == ["signal", "frequency_hz", "magnitude"]
    expected = 2 * len(spectrum["frequencies_hz"])
    if spectrum["frequencies_hz"]:
        assert len(rows) == 1 + expected
    else:
        assert len(rows) == 1


def test_measurement_and_parasitics_windows(qtbot, tmp_path):
    _layout, _result, _op, _signal, _spectrum, measurements, parasitics, _ac = _payloads()

    measure_window = MeasurementWindow({"out": measurements}, converged=True, layout_name="inverter")
    qtbot.addWidget(measure_window)
    assert measure_window.table.rowCount() == len(measurements)
    assert measure_window.table.columnCount() == 3
    csv_path = _export_all(measure_window, qtbot, tmp_path, "measure")
    rows = list(csv.reader(io.StringIO(csv_path.read_text(encoding="utf-8"))))
    assert rows[0] == ["signal", "metric", "value"]
    assert len(rows) == 1 + len(measurements)

    parasitics_window = ParasiticsWindow(parasitics, layout_name="inverter", stale=True)
    qtbot.addWidget(parasitics_window)
    assert "stale: layout changed" in parasitics_window.windowTitle()
    assert parasitics_window.table.rowCount() == len(parasitics)
    assert parasitics_window.resistance_plot.getPlotItem() is not None
    assert parasitics_window.cap_plot.getPlotItem() is not None
    csv_path = _export_all(parasitics_window, qtbot, tmp_path, "parasitics")
    rows = list(csv.reader(io.StringIO(csv_path.read_text(encoding="utf-8"))))
    assert rows[0] == ["layer", "resistance_ohm", "cap_f"]
    assert len(rows) == 1 + len(parasitics)


def test_main_window_creates_analysis_windows_from_payloads(qtbot):
    _layout, result, op, signal, spectrum, measurements, parasitics, ac = _payloads()
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    win._active_layout_name = win.layout.name

    win._handle_job_result("op", op, False)
    assert isinstance(win._report_dialog, OperatingPointWindow)
    win._handle_job_result("ac", ac, False)
    assert isinstance(win._report_dialog, AcWindow)
    assert win.last_ac is ac
    win._handle_job_result(
        "measure",
        {
            "simulation": simulation_result_to_wire(result),
            "signals": {signal: measurements},
            "converged": True,
        },
        True,
    )
    assert isinstance(win._report_dialog, MeasurementWindow)
    assert "stale: layout changed" in win._report_dialog.windowTitle()
    win._handle_job_result(
        "fft",
        {
            "simulation": simulation_result_to_wire(result),
            "signals": {signal: spectrum},
            "converged": True,
        },
        False,
    )
    assert isinstance(win._report_dialog, FftWindow)
    win._handle_job_result("parasitics", parasitics, False)
    assert isinstance(win._report_dialog, ParasiticsWindow)
    assert len(win.session.analysis_windows) == 5
    win.document.mark_clean()
    win.close()
