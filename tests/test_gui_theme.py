"""Theme switching tests."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from siliconcanvas.gui import MainWindow, apply_theme
from siliconcanvas.gui.theme import DARK, LIGHT, current_theme

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_apply_theme_modes(qtbot):
    app = QApplication.instance()
    assert app is not None
    assert apply_theme(app, "dark") == "dark"
    assert current_theme().name == "dark"
    assert app.palette().color(QPalette.ColorRole.Window) == QColor(DARK.window_bg)
    assert "#0f172a" in app.styleSheet().lower()

    assert apply_theme(app, "light") == "light"
    assert current_theme() == LIGHT
    assert app.palette().color(QPalette.ColorRole.Window) == QColor(LIGHT.window_bg)

    resolved = apply_theme(app, "system")
    assert resolved in ("light", "dark")
    apply_theme(app, "light")


def test_window_theme_menu_persists_and_repaints(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.open_path(FIXTURES / "inverter.MSK")
    win.set_theme_mode("dark")
    assert win.settings.theme_mode() == "dark"
    assert win.act_theme_dark.isChecked()
    assert current_theme().name == "dark"
    win.set_theme_mode("light")
    assert win.settings.theme_mode() == "light"
    assert win.act_theme_light.isChecked()
    assert current_theme().name == "light"
    win.close()
