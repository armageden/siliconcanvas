"""Logging setup and user-facing error dialogs."""

from __future__ import annotations

import faulthandler
import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

from .paths import log_file_path

LOGGER_NAME = "siliconcanvas"
_configured = False
_fault_file = None


def get_logger() -> logging.Logger:
    return logging.getLogger(LOGGER_NAME)


def configure_logging() -> Path:
    global _configured, _fault_file
    path = log_file_path()
    logger = get_logger()
    if not _configured:
        logger.setLevel(logging.INFO)
        handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logger.addHandler(handler)
        _configured = True
    if not faulthandler.is_enabled():
        try:
            _fault_file = open(path, "a", encoding="utf-8")
            faulthandler.enable(file=_fault_file)
        except OSError:
            pass
    return path


def log_exception(context: str, exc: BaseException) -> None:
    get_logger().exception("%s: %s", context, exc)


def show_error(
    parent,
    title: str,
    exc: BaseException,
    context: str = "",
) -> None:
    """Log an exception and show a dialog with details; never raises."""
    log_exception(context or title, exc)
    detail = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    message = f"{title}\n\n{exc}\n\nA log was written to:\n{log_file_path()}"
    try:
        box = QMessageBox(parent)
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle(title)
        box.setText(message)
        box.setDetailedText(detail)
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.exec()
    except Exception:
        get_logger().exception("Could not show error dialog")


def install_excepthook() -> None:
    previous = sys.excepthook

    def _hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            previous(exc_type, exc, tb)
            return
        get_logger().error("Uncaught exception", exc_info=(exc_type, exc, tb))
        app = QApplication.instance()
        if app is not None:
            try:
                show_error(None, "Unexpected error", exc.with_traceback(tb), "Uncaught exception")
            except Exception:
                pass
        else:
            previous(exc_type, exc, tb)

    sys.excepthook = _hook
