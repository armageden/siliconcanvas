"""Action registry, document session delegation, and undo history UI."""

from __future__ import annotations

from pathlib import Path

from siliconcanvas.gui import MainWindow
from siliconcanvas.gui.commands import AddRectCommand
from siliconcanvas.model import Rect

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _window(qtbot) -> MainWindow:
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    return win


def test_action_registry_ids_and_shortcut_rows(qtbot):
    win = _window(qtbot)
    entries = win.actions.entries()
    ids = [entry.spec.id for entry in entries]
    assert len(ids) == len(set(ids))
    assert win.actions.get("file.new") is win.act_new
    assert win.actions.get("edit.undo") is win.act_undo
    assert win.act_new.objectName() == "file.new"

    rows = dict(win.actions.shortcuts())
    assert rows["New"] == "Ctrl+N"
    assert rows["Copy"] == "Ctrl+C"
    assert rows["Undo"] == "Ctrl+Z"
    win.show_shortcuts()
    assert dict(win._shortcuts_dialog.rows)["New"] == "Ctrl+N"
    win._shortcuts_dialog.close()
    win.close()


def test_document_session_relays_state_and_invalidates_results(qtbot):
    win = _window(qtbot)
    assert win.session.layout is win.layout
    assert win.session.tech is win.tech
    assert win.session.path == win.path
    win.session.violations = [object()]
    win.session.result_stale = True
    win.document.apply(AddRectCommand(win.layout, Rect(100, 100, 4, 4, "ME")))
    assert win.violations == []
    assert win.last_netlist is None
    assert win.last_result is None
    assert win.last_ac is None
    assert win.session.result_stale is False
    win.document.mark_clean()
    win.close()


def test_dynamic_undo_labels_and_history_dock(qtbot):
    win = _window(qtbot)
    win.show()
    rect = Rect(100, 100, 4, 4, "ME")
    win.document.apply(AddRectCommand(win.layout, rect))
    assert win.act_undo.isEnabled()
    assert win.act_undo.text() == "&Undo Add ME rectangle"
    assert win.act_redo.text() == "&Redo"

    win.undo()
    assert win.act_redo.isEnabled()
    assert win.act_redo.text() == "&Redo Add ME rectangle"
    assert win.act_undo.text() == "&Undo"

    assert not win.history_dock.isVisible()
    win.act_undo_history.setChecked(True)
    win.toggle_undo_history()
    assert win.history_dock.isVisible()
    assert win.history_view.model().rowCount() >= 1
    win.act_undo_history.setChecked(False)
    win.toggle_undo_history()
    assert not win.history_dock.isVisible()
    win.document.mark_clean()
    win.close()


def test_history_jump_reconciles_selection(qtbot):
    win = _window(qtbot)
    original_count = len(win.layout.rects)
    rect = Rect(100, 100, 4, 4, "ME")
    win.document.apply(AddRectCommand(win.layout, rect))
    win.canvas.set_selected([rect])
    assert win.canvas.selected_rects() == [rect]

    win.document.undo_stack.setIndex(0)
    assert len(win.layout.rects) == original_count
    assert win.canvas.selected == []
    assert win.canvas.selected_rects() == []
    win.document.mark_clean()
    win.close()
