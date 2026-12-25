"""Filesystem locations used by the desktop application."""

from __future__ import annotations

import os
import sysconfig
from pathlib import Path

from PySide6.QtCore import QStandardPaths


def app_data_dir() -> Path:
    """Return a writable per-user application data directory."""
    override = os.environ.get("SILICONCANVAS_DATA_DIR")
    if override:
        path = Path(override)
    else:
        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        path = Path(base) if base else Path.home() / ".local" / "share" / "siliconcanvas"
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_dir() -> Path:
    path = app_data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_file_path() -> Path:
    return log_dir() / "siliconcanvas.log"


def recovery_dir() -> Path:
    path = app_data_dir() / "recovery"
    path.mkdir(parents=True, exist_ok=True)
    return path


def examples_dir() -> Path | None:
    repo_examples = Path(__file__).resolve().parents[2] / "examples"
    if repo_examples.is_dir():
        return repo_examples
    try:
        data_root = Path(sysconfig.get_path("data"))
        packaged = data_root / "share" / "siliconcanvas" / "examples"
        if packaged.is_dir():
            return packaged
    except Exception:
        pass
    return None
