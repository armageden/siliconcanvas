"""Tests for file lifecycle, settings, recovery, and error handling."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtWidgets import QMessageBox

from siliconcanvas.gui import MainWindow
from siliconcanvas.gui.commands import AddRectCommand
from siliconcanvas.model import Rect

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _make_dirty(win: MainWindow) -> Rect:
    rect = Rect(100, 100, 4, 4, "ME")
    win.document.apply(AddRectCommand(win.layout, rect))
    return rect


def test_failed_save_keeps_dirty_state_and_restores_header(qtbot, tmp_path, monkeypatch):
    import siliconcanvas.gui.main_window as main_window_module

    errors = []
    monkeypatch.setattr(
        main_window_module, "atomic_write_text", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full"))
    )
    monkeypatch.setattr(
        main_window_module, "show_error", lambda parent, title, exc, context="": errors.append((title, str(exc)))
    )

    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    _make_dirty(win)
    old_name = win.layout.name
    target = tmp_path / "failed.MSK"

    assert win._write_msk(target) is False
    assert win.dirty
    assert win.layout.name == old_name
    assert win.path == FIXTURES / "inverter.MSK"
    assert not target.exists()
    assert errors and "disk full" in errors[0][1]


def test_close_prompt_cancel_keeps_window_open(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    _make_dirty(win)
    win._ask_save_changes = lambda: QMessageBox.StandardButton.Cancel
    assert win.close() is False
    assert win.dirty
    win.document.mark_clean()
    win._ask_save_changes = lambda: QMessageBox.StandardButton.Discard
    win.close()


def test_close_prompt_save_writes_file(qtbot, tmp_path):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    _make_dirty(win)
    target = tmp_path / "saved.MSK"
    win.path = target
    win._ask_save_changes = lambda: QMessageBox.StandardButton.Save
    assert win.close() is True
    assert target.is_file()
    assert not win.dirty


def test_close_prompt_discard_clears_recovery(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    _make_dirty(win)
    assert win.autosave.autosave_now()
    assert win.autosave.pending() is not None
    win._ask_save_changes = lambda: QMessageBox.StandardButton.Discard
    assert win.close() is True
    assert win.autosave.pending() is None


def test_settings_restore_layers_recent_files_and_geometry(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    win.resize(1111, 733)
    win.show()
    for index in range(win.layers_tree.topLevelItemCount()):
        item = win.layers_tree.topLevelItem(index)
        code = item.data(0, Qt.ItemDataRole.UserRole)
        if code == "ME":
            item.setCheckState(1, Qt.CheckState.Unchecked)
        if code == "PO":
            item.setCheckState(2, Qt.CheckState.Checked)
    win.close()

    win2 = MainWindow()
    qtbot.addWidget(win2)
    win2.show()
    qtbot.wait(50)
    assert "ME" not in win2.canvas.visible_layers
    assert "PO" in win2.canvas.locked_layers
    assert str(FIXTURES / "inverter.MSK") in win2.settings.recent_files()
    geometry = win2.settings.store.value("main/geometry")
    assert isinstance(geometry, QByteArray) and not geometry.isEmpty()
    win2.close()


def test_autosave_and_recovery(qtbot, monkeypatch):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    added = _make_dirty(win)
    assert win.autosave.autosave_now()
    meta = win.autosave.pending()
    assert meta is not None
    assert meta["layout_name"] == "inverter"

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    recovered = MainWindow()
    qtbot.addWidget(recovered)
    assert len(recovered.layout.rects) == 21
    assert any(rect.x == added.x and rect.y == added.y and rect.layer == "ME" for rect in recovered.layout.rects)
    assert recovered.dirty
    assert recovered.path == FIXTURES / "inverter.MSK"
    assert recovered.autosave.pending() is None
    recovered.document.mark_clean()
    recovered.close()


def test_unknown_layers_appear_in_palette(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    before = win.layers_tree.topLevelItemCount()
    win.document.apply(AddRectCommand(win.layout, Rect(0, 0, 4, 4, "ZZ")))
    assert win.layers_tree.topLevelItemCount() == before + 1
    codes = [
        win.layers_tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole)
        for i in range(win.layers_tree.topLevelItemCount())
    ]
    assert "ZZ" in codes
    assert "ZZ" in win.canvas.visible_layers
    win.document.mark_clean()
    win.close()
