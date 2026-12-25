"""Tests for the document model and command-based undo."""

from __future__ import annotations

from pathlib import Path

from siliconcanvas.drc import check_drc
from siliconcanvas.gui import MainWindow
from siliconcanvas.gui.commands import AddRectCommand, DeleteRectsCommand, MoveRectsCommand
from siliconcanvas.gui.document import LayoutDocument
from siliconcanvas.model import Layout, Rect

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_document_commands_undo_redo_and_dirty_state():
    layout = Layout(rects=[Rect(0, 0, 10, 10, "ME")], name="doc")
    document = LayoutDocument(layout)
    assert not document.dirty
    original = layout.rects[0]

    document.apply(AddRectCommand(layout, Rect(20, 0, 5, 5, "PO")))
    assert len(layout.rects) == 2
    assert document.dirty
    assert document.undo_stack.canUndo()

    document.set_base_dirty(False)
    document.mark_clean()
    assert not document.dirty

    document.apply(MoveRectsCommand(layout, [(original, (0, 0), (3, 4))]))
    assert (original.x, original.y) == (3, 4)
    assert document.dirty
    document.undo()
    assert (original.x, original.y) == (0, 0)
    assert len(layout.rects) == 2
    document.undo()
    assert len(layout.rects) == 1
    assert layout.rects[0] is original
    document.redo()
    assert len(layout.rects) == 2


def test_delete_command_restores_z_order():
    first = Rect(0, 0, 2, 2, "DP")
    second = Rect(2, 0, 2, 2, "PO")
    third = Rect(4, 0, 2, 2, "ME")
    layout = Layout(rects=[first, second, third])
    document = LayoutDocument(layout)
    document.apply(DeleteRectsCommand(layout, [(1, second)]))
    assert layout.rects == [first, third]
    document.undo()
    assert layout.rects == [first, second, third]


def test_main_window_edit_undo_and_invalidation(qtbot, tmp_path):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    assert not win.dirty
    assert win.run_drc(wait=True) == []

    rect = win.layout.rects[0]
    win.canvas.set_selected([rect])
    win.canvas.delete_selected()
    assert rect not in win.layout.rects
    assert win.dirty
    assert win.violations == []
    assert win.canvas.overlays == []
    assert win.last_netlist is None

    win.undo()
    assert win.layout.rects[0] is rect
    assert len(win.layout.rects) == 20

    win.redo()
    assert rect not in win.layout.rects

    out = tmp_path / "edited.MSK"
    win._write_msk(out)
    assert not win.dirty
    assert out.is_file()

    win.undo()
    assert win.dirty


def test_nudge_is_one_undo_step(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    rect = win.layout.rects[0]
    win.canvas.set_selected([rect])
    start = (rect.x, rect.y)
    win.canvas.nudge_selected(1, 0)
    win.canvas.nudge_selected(1, 0)
    assert (rect.x, rect.y) == (start[0] + 2, start[1])
    win.undo()
    assert (rect.x, rect.y) == (start[0] + 1, start[1])
    win.undo()
    assert (rect.x, rect.y) == start


def test_open_resets_undo_history(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    win.canvas.set_selected([win.layout.rects[0]])
    win.canvas.delete_selected()
    assert win.document.undo_stack.canUndo()
    win.open_path(FIXTURES / "nand2.MSK")
    assert not win.document.undo_stack.canUndo()
    assert not win.dirty
    assert check_drc(win.layout, win.tech) == []
