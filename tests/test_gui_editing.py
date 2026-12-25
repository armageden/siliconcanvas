"""Editing convenience tests: resize, marquee, clipboard, properties, actions."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QInputDialog

from siliconcanvas.gui import MainWindow

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _window(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.resize(1000, 700)
    win.show()
    win.open_path(FIXTURES / "inverter.MSK")
    win.canvas.fit()
    qtbot.wait(20)
    return win


def test_resize_handle_changes_rect_and_is_undoable(qtbot):
    win = _window(qtbot)
    rect = next(r for r in win.layout.rects if r.layer == "ME")
    win.canvas.set_selected([rect])
    old = (rect.x, rect.y, rect.w, rect.h)
    sx, sy = win.canvas.world_to_screen(rect.x2, rect.y2)
    pos = QPoint(int(round(sx)), int(round(sy)))
    QTest.mousePress(win.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    QTest.mouseMove(win.canvas, QPoint(pos.x() + 24, pos.y() + 16))
    QTest.mouseRelease(
        win.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(pos.x() + 24, pos.y() + 16)
    )
    assert (rect.x, rect.y, rect.w, rect.h) != old
    assert win.dirty
    win.undo()
    assert (rect.x, rect.y, rect.w, rect.h) == old
    win.close()


def test_marquee_selects_rectangles(qtbot):
    win = _window(qtbot)
    win.canvas.clear_selection()
    start = QPoint(10, 10)
    end = QPoint(win.canvas.width() - 10, win.canvas.height() - 10)
    QTest.mousePress(win.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(win.canvas, end)
    QTest.mouseRelease(win.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
    assert len(win.canvas.selected_rects()) == len(win.layout.rects)
    win.close()


def test_clipboard_duplicate_cut_and_select_all(qtbot):
    win = _window(qtbot)
    first = win.layout.rects[:2]
    win.canvas.set_selected(first)
    assert win.canvas.copy_selected() == 2
    count = len(win.layout.rects)
    assert win.canvas.paste() == 2
    assert len(win.layout.rects) == count + 2
    pasted = win.canvas.selected_rects()
    assert len(pasted) == 2
    assert (pasted[0].x, pasted[0].y) == (first[0].x + 2, first[0].y + 2)
    win.undo()
    assert len(win.layout.rects) == count

    win.canvas.set_selected([win.layout.rects[0]])
    assert win.canvas.duplicate_selected() == 1
    assert len(win.layout.rects) == count + 1
    win.undo()
    assert len(win.layout.rects) == count

    win.canvas.set_selected([win.layout.rects[0]])
    assert win.canvas.cut_selected() == 1
    assert len(win.layout.rects) == count - 1
    win.undo()
    assert len(win.layout.rects) == count

    win.canvas.select_all()
    assert len(win.canvas.selected_rects()) == len(win.layout.rects)
    win.close()


def test_properties_panel_edits_geometry_and_layer(qtbot):
    win = _window(qtbot)
    rect = next(r for r in win.layout.rects if r.layer == "ME")
    win.canvas.set_selected([rect])
    panel = win.properties_panel
    assert panel.x_spin.isEnabled()
    old_geometry = (rect.x, rect.y, rect.w, rect.h)
    panel.x_spin.setValue(rect.x + 7)
    panel.x_spin.editingFinished.emit()
    assert rect.x == old_geometry[0] + 7
    assert win.dirty
    win.undo()
    assert (rect.x, rect.y, rect.w, rect.h) == old_geometry

    win.canvas.set_selected([rect])
    panel.layer_combo.setCurrentText("PO")
    assert rect.layer == "PO"
    win.undo()
    assert rect.layer == "ME"

    rects = win.layout.rects[:2]
    win.canvas.set_selected(rects)
    assert not panel.x_spin.isEnabled()
    target = "PO" if any(r.layer != "PO" for r in rects) else "ME"
    panel.layer_combo.setCurrentText(target)
    assert all(r.layer == target for r in rects)
    win.close()


def test_properties_respects_locks(qtbot):
    win = _window(qtbot)
    rect = next(r for r in win.layout.rects if r.layer == "ME")
    win.canvas.set_selected([rect])
    win.canvas.locked_layers.add("ME")
    win.properties_panel.layer_combo.setCurrentText("PO")
    assert rect.layer == "ME"
    assert "locked" in win.statusBar().currentMessage().lower()
    win.close()


def test_actions_shortcuts_tool_label_and_goto(qtbot, monkeypatch):
    win = _window(qtbot)
    win._set_tool("draw")
    assert win.tool_label.text() == "Tool: Draw rectangle"
    win.act_shortcuts.trigger()
    assert hasattr(win, "_shortcuts_dialog")
    rows = dict(win._shortcuts_dialog.rows)
    assert rows.get("New") == "Ctrl+N"
    assert rows.get("Copy") == "Ctrl+C"
    win._shortcuts_dialog.close()

    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("40,60", True))
    win.act_goto.trigger()
    assert "Centered on (40,60)" in win.statusBar().currentMessage()
    wx, wy = win.canvas.screen_to_world(win.canvas.width() / 2, win.canvas.height() / 2)
    assert abs(wx - 40) < 2 and abs(wy - 60) < 2

    win.canvas.clear_selection()
    win.act_select_all.trigger()
    assert win.canvas.selected_rects()
    win.act_fit_selection.trigger()
    win.close()


def test_canvas_accessibility_names(qtbot):
    win = _window(qtbot)
    assert win.canvas.accessibleName() == "Layout canvas"
    assert "lambda" in win.canvas.accessibleDescription().lower()
    assert win.drc_panel.table.accessibleName()
    win.close()
