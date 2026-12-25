"""QApplication bootstrap for the SiliconCanvas desktop editor."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .errors import configure_logging, install_excepthook
from .main_window import MainWindow
from .theme import app_icon_path, apply_theme


def run_gui(path: str | None = None) -> int:
    app = QApplication.instance()
    if app is None:
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
        app = QApplication(sys.argv[:1])
    configure_logging()
    install_excepthook()
    apply_theme(app)
    app.setApplicationName("SiliconCanvas")
    app.setApplicationDisplayName("SiliconCanvas")
    app.setOrganizationName("SiliconCanvas")
    if app_icon_path().is_file():
        app.setWindowIcon(QIcon(str(app_icon_path())))
    window = MainWindow()
    window.show()
    if path:
        window.open_path(path)
    elif not window.settings.welcome_seen() and not window.settings.recent_files():
        window.show_welcome()
    return app.exec()
