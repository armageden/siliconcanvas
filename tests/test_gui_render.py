"""Image export dialog and main-window export wiring tests."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QDialog, QFileDialog

from siliconcanvas.gui import MainWindow
from siliconcanvas.gui.dialogs import ImageExportDialog

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_image_export_dialog_options(qtbot):
    dialog = ImageExportDialog(has_selection=False, has_overlays=True, default_width=1200)
    qtbot.addWidget(dialog)
    selection_index = dialog.region_combo.findData("selection")
    assert not dialog.region_combo.model().item(selection_index).isEnabled()
    assert dialog.overlays_check.isEnabled() and dialog.overlays_check.isChecked()
    assert dialog.width_spin.value() == 1200

    dialog.format_combo.setCurrentIndex(dialog.format_combo.findData("svg"))
    dialog.region_combo.setCurrentIndex(dialog.region_combo.findData("view"))
    dialog.background_combo.setCurrentIndex(dialog.background_combo.findData("dark"))
    dialog.width_spin.setValue(900)
    dialog.grid_check.setChecked(True)
    dialog.labels_check.setChecked(False)
    dialog.overlays_check.setChecked(False)
    dialog._accept()
    assert dialog.format == "svg"
    assert dialog.region == "view"
    assert dialog.background == "dark"
    assert dialog.width == 900
    assert dialog.show_grid is True
    assert dialog.show_labels is False
    assert dialog.show_overlays is False


def test_main_window_export_image_and_cross_section(qtbot, tmp_path, monkeypatch):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    win.show()
    assert "file.export_image" in {entry.spec.id for entry in win.actions.entries()}

    win.canvas.set_selected([win.layout.rects[0]])
    bounds = win._export_region_bounds("selection")
    assert bounds is not None
    assert bounds[0] <= bounds[2] and bounds[1] <= bounds[3]
    view_bounds = win._export_region_bounds("view")
    assert view_bounds is not None and view_bounds[2] > view_bounds[0]

    target = tmp_path / "inverter.png"
    monkeypatch.setattr(QDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), "PNG (*.png)"))
    win.export_image()
    assert target.is_file()
    image = QImage(str(target))
    assert not image.isNull()
    assert image.width() == 1600

    section = tmp_path / "section.svg"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(section), "SVG (*.svg)"))
    win.export_cross_section_image()
    assert section.is_file()
    assert "<svg" in section.read_text(encoding="utf-8")
    assert "Cross-section" in section.read_text(encoding="utf-8")
    win.document.mark_clean()
    win.close()
