"""DRC browser filtering, navigation, waiver, export, and stale state."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtWidgets import QFileDialog

from siliconcanvas.gui import MainWindow
from siliconcanvas.gui.commands import AddRectCommand
from siliconcanvas.model import Rect

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _open_with_violations(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "violations.MSK")
    win.run_drc(wait=True)
    return win


def test_drc_panel_lists_violations_and_filters(qtbot):
    win = _open_with_violations(qtbot)
    panel = win.drc_panel
    assert panel.model.rowCount() == len(win.violations) == 3
    assert win.drc_summary.text() == "3 violation(s) found"

    first = win.violations[0]
    panel.rule_combo.setCurrentText(first.rule)
    assert panel.proxy.rowCount() == 1
    panel.layer_combo.setCurrentText(first.layer)
    assert panel.proxy.rowCount() == 1
    panel.rule_combo.setCurrentText("All rules")
    panel.layer_combo.setCurrentText("All layers")
    assert panel.proxy.rowCount() == 3

    panel.search_edit.setText("Polysilicon width")
    assert panel.proxy.rowCount() == 1
    panel.search_edit.setText("")
    assert panel.proxy.rowCount() == 3
    win.close()


def test_drc_navigation_focus_and_waiver(qtbot):
    win = _open_with_violations(qtbot)
    panel = win.drc_panel
    before = (win.canvas.origin_x, win.canvas.origin_y, win.canvas.zoom)
    win.act_next_violation.trigger()
    assert panel.table.currentIndex().isValid()
    assert win.canvas.origin_x != before[0] or win.canvas.origin_y != before[1] or win.canvas.zoom != before[2]
    first_proxy = panel.proxy.index(0, 0)
    assert panel.model.status(panel.proxy.mapToSource(first_proxy).row()) == "visited"

    win.act_next_violation.trigger()
    second_proxy = panel.proxy.index(1, 0)
    assert panel.model.status(panel.proxy.mapToSource(second_proxy).row()) == "visited"
    win.act_prev_violation.trigger()
    assert panel.table.currentIndex().row() == 0

    panel.model.set_status(0, "waived")
    assert panel.model.data(panel.model.index(0, 4), 0) == "waived"
    win.close()


def test_drc_overlay_toggle_and_export(qtbot, tmp_path, monkeypatch):
    win = _open_with_violations(qtbot)
    panel = win.drc_panel
    panel.overlay_check.setChecked(False)
    assert win.canvas.show_overlays is False
    panel.overlay_check.setChecked(True)
    assert win.canvas.show_overlays is True

    json_path = tmp_path / "report.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(json_path), "JSON (*.json)"))
    win.export_drc_report()
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(data) == 3
    assert {"rule", "message", "bbox"} <= set(data[0])

    text_path = tmp_path / "report.txt"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(text_path), "Text (*.txt)"))
    win.export_drc_report()
    text = text_path.read_text(encoding="utf-8")
    assert "DRC report: 3 violation(s)" in text
    assert "r301" in text

    panel.rule_combo.setCurrentText("r301")
    json_path2 = tmp_path / "filtered.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(json_path2), "JSON (*.json)"))
    win.export_drc_report()
    assert len(json.loads(json_path2.read_text(encoding="utf-8"))) == 1
    win.close()


def test_drc_results_cleared_and_marked_stale_on_edit(qtbot):
    win = _open_with_violations(qtbot)
    win.document.apply(AddRectCommand(win.layout, Rect(120, 120, 4, 4, "ME")))
    assert win.violations == []
    assert win.drc_panel.model.rowCount() == 0
    assert "Layout changed" in win.drc_summary.text()
    assert win.canvas.overlays == []
    win.document.mark_clean()
    win.close()
