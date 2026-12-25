"""Netlist panel selection, net highlighting, and SPICE view."""

from __future__ import annotations

from pathlib import Path

from siliconcanvas.gui import MainWindow

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _extract(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    win.run_extract(wait=True)
    return win


def test_netlist_table_and_spice_view(qtbot):
    win = _extract(qtbot)
    panel = win.netlist_panel
    assert win.last_netlist is not None
    assert panel.model.rowCount() == len(win.last_netlist.transistors) + len(win.last_netlist.passives) == 2
    assert panel.net_combo.findText("in") >= 0
    assert "M1" in panel.spice_view.toPlainText()
    assert "nmos" in win.netlist_view.toPlainText()
    assert panel.tabs.count() == 2
    win.close()


def test_net_highlight_and_device_focus(qtbot):
    win = _extract(qtbot)
    panel = win.netlist_panel
    panel.select_net("in")
    assert win.canvas.highlight_net == "in"
    assert win.canvas.highlight_label_indices
    assert "Showing net in" in win.statusBar().currentMessage()

    panel.select_net("All nets")
    assert win.canvas.highlight_net == ""
    assert win.canvas.highlight_label_indices == set()

    before = (win.canvas.origin_x, win.canvas.origin_y, win.canvas.zoom)
    panel._activate_index(panel.model.index(0, 0))
    assert "Focused device M1" in win.statusBar().currentMessage()
    assert (win.canvas.origin_x, win.canvas.origin_y, win.canvas.zoom) != before
    win.close()


def test_netlist_cleared_on_edit(qtbot):
    from siliconcanvas.gui.commands import AddRectCommand
    from siliconcanvas.model import Rect

    win = _extract(qtbot)
    win.document.apply(AddRectCommand(win.layout, Rect(120, 120, 4, 4, "ME")))
    assert win.last_netlist is None
    assert win.netlist_panel.model.rowCount() == 0
    assert "Layout changed" in win.netlist_view.toPlainText()
    assert win.canvas.highlight_net == ""
    win.document.mark_clean()
    win.close()
