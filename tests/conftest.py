"""Shared pytest configuration for SiliconCanvas."""

from __future__ import annotations

import os
from pathlib import Path

# Must be set before importing PySide6 anywhere in the test process.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


@pytest.fixture(autouse=True)
def isolated_app_dirs(tmp_path, monkeypatch):
    """Keep QSettings and recovery data out of the developer's real profile."""
    data_dir = tmp_path / "appdata"
    config_dir = tmp_path / "config"
    data_dir.mkdir()
    config_dir.mkdir()
    monkeypatch.setenv("SILICONCANVAS_DATA_DIR", str(data_dir))
    monkeypatch.setenv("SILICONCANVAS_CONFIG_DIR", str(config_dir))
    try:
        from PySide6.QtCore import QSettings

        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(config_dir))
    except Exception:
        pass
    # Tests should not block on modal Save/Discard/Cancel prompts during teardown.
    from PySide6.QtWidgets import QMessageBox

    from siliconcanvas.gui.main_window import MainWindow

    monkeypatch.setattr(
        MainWindow,
        "_ask_save_changes",
        lambda self: QMessageBox.StandardButton.Discard,
    )
    yield
    try:
        from PySide6.QtCore import QSettings

        QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, str(config_dir))
    except Exception:
        pass


@pytest.fixture
def fixture_dir() -> Path:
    return FIXTURES
