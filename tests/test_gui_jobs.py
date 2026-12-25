"""Background job runner and simulation dialog tests."""

from __future__ import annotations

import sys
from pathlib import Path

from siliconcanvas.gui import MainWindow
from siliconcanvas.gui.commands import AddRectCommand
from siliconcanvas.gui.dialogs import SimulationOptionsDialog
from siliconcanvas.gui.jobs_ui import JobRunner
from siliconcanvas.model import Rect

FIXTURES = Path(__file__).resolve().parent / "fixtures"

FAKE_WORKER = """
import json
import sys
import time

spec = json.load(open(sys.argv[1], encoding="utf-8"))
kind = spec["kind"]
delay = float(spec.get("options", {}).get("delay", 0.2))
print(json.dumps({"event": "progress", "kind": kind, "done": 1, "total": 2, "message": "Working"}), flush=True)
time.sleep(delay)
if kind == "op":
    data = {"converged": True, "voltages": {"a": 1.0}, "currents": {}, "warnings": []}
elif kind == "drc":
    data = []
else:
    data = {}
print(json.dumps({"event": "result", "kind": kind, "data": data}), flush=True)
"""


def _fake_worker(tmp_path: Path) -> list[str]:
    script = tmp_path / "fake_worker.py"
    script.write_text(FAKE_WORKER, encoding="utf-8")
    return [sys.executable, str(script)]


def test_real_worker_drc_extract_and_simulate(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")

    win.run_drc()
    win.wait_for_job()
    assert win.violations == []
    assert win.drc_panel.model.rowCount() == 0
    assert win.progress_bar.isHidden()

    win.run_extract()
    win.wait_for_job()
    assert win.last_netlist is not None
    assert len(win.last_netlist.transistors) == 2
    assert "nmos" in win.netlist_view.toPlainText()

    win.run_simulate(interactive=False, show_dialog=False)
    win.wait_for_job()
    assert win.last_result is not None
    assert win.last_result.converged
    assert "Simulation:" in win.statusBar().currentMessage()
    win.close()


def test_progress_visible_and_stale_result_reported(qtbot, tmp_path):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    win.show()
    win.job_runner._worker_command = _fake_worker(tmp_path)
    win.show_operating_point()
    assert win.job_runner.is_running
    qtbot.waitUntil(lambda: not win.progress_bar.isHidden(), timeout=3000)
    qtbot.waitUntil(lambda: "Working" in win.statusBar().currentMessage(), timeout=3000)
    win.document.apply(AddRectCommand(win.layout, Rect(120, 120, 4, 4, "ME")))
    win.wait_for_job()
    assert "stale" in win.statusBar().currentMessage()
    assert win._report_dialog is not None
    assert "stale: layout changed" in win._report_dialog.windowTitle()
    assert win.progress_bar.isHidden()
    win.document.mark_clean()
    win.close()


def test_cancel_job(qtbot, tmp_path):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    win.show()
    win.job_runner._worker_command = _fake_worker(tmp_path)
    win.show_operating_point()
    qtbot.waitUntil(lambda: not win.progress_bar.isHidden(), timeout=3000)
    win.cancel_job()
    win.wait_for_job()
    assert win._job_done
    assert not win._job_success
    assert "cancelled" in win.statusBar().currentMessage().lower()
    assert not win.job_runner.is_running
    win.close()


def test_simulation_options_dialog_defaults_and_values(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    dlg = SimulationOptionsDialog(win.layout, win.tech, win.settings.simulation_options(), win)
    assert dlg.tstop_spin.value() == win.layout.simu_ns
    assert dlg.max_steps_spin.value() == 1500
    dlg.tstop_spin.setValue(5.5)
    dlg.dt_spin.setValue(25.0)
    dlg.max_steps_spin.setValue(200)
    dlg.tie_check.setChecked(False)
    dlg._accept()
    assert dlg.options == {
        "tstop_ns": 5.5,
        "dt_ps": 25.0,
        "max_steps": 200,
        "tie_floating_nwells": False,
    }
    win.close()


def test_job_runner_rejects_overlap_and_cleans_up(qtbot, tmp_path):
    runner = JobRunner(worker_command=_fake_worker(tmp_path))
    results = []
    runner.finished.connect(lambda job_id, kind, data: results.append((job_id, kind, data)))
    first = runner.run("op", {"delay": 0.05}, "layout", None)
    assert first
    assert runner.run("op", {"delay": 0.05}, "layout", None) == ""
    qtbot.waitUntil(lambda: len(results) == 1, timeout=5000)
    assert results[0][1] == "op"
    assert results[0][2]["converged"] is True
    qtbot.waitUntil(lambda: not runner.is_running, timeout=3000)
