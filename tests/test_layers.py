"""Layer palette and canvas interaction semantics."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from siliconcanvas.gui import MainWindow

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_hidden_layer_is_not_hit_tested(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    rect = next(r for r in win.layout.rects if r.layer == "ME")
    win.show()
    win.resize(1000, 700)
    win.canvas.fit()
    cx = rect.x + rect.w / 2.0
    cy = rect.y + rect.h / 2.0
    assert win.canvas._hit_test(cx, cy) is rect
    win.canvas.visible_layers.discard("ME")
    assert win.canvas._hit_test(cx, cy) is None
    win.close()


def test_locked_layer_can_be_selected_but_not_edited(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    rect = next(r for r in win.layout.rects if r.layer == "ME")
    win.canvas.locked_layers.add("ME")
    win.canvas.set_selected([rect])
    start = (rect.x, rect.y)
    messages = []
    win.canvas.on_status = messages.append
    win.canvas.nudge_selected(5, 0)
    assert (rect.x, rect.y) == start
    assert messages and "locked" in messages[-1]
    win.canvas.delete_selected()
    assert rect in win.layout.rects
    assert len(win.canvas.selected_rects()) == 1
    assert not win.dirty
    win.close()


def test_drawing_on_hidden_or_locked_layer_is_blocked(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    win.show()
    win.resize(900, 650)
    win.canvas.set_tool("draw")
    win.canvas.set_layer("ME")
    messages = []
    win.canvas.on_status = messages.append

    win.canvas.visible_layers.discard("ME")
    QTest.mousePress(win.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(120, 120))
    assert win.canvas._drag_start is None
    assert "hidden" in messages[-1]

    win.canvas.visible_layers.add("ME")
    win.canvas.locked_layers.add("ME")
    QTest.mousePress(win.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(120, 120))
    assert win.canvas._drag_start is None
    assert "locked" in messages[-1]
    win.close()


def test_zoom_label_tracks_programmatic_zoom(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    win._zoom(2.0)
    assert win.zoom_label.text() == f"zoom {win.canvas.zoom:.1f}x"
    win.close()
