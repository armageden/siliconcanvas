"""Persistent application settings."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QCoreApplication, QSettings
from PySide6.QtWidgets import QMainWindow

from ..model import PALETTE_ORDER

SCHEMA_VERSION = 1
MAX_RECENT_FILES = 10


def configure_identity() -> None:
    QCoreApplication.setOrganizationName("SiliconCanvas")
    QCoreApplication.setApplicationName("SiliconCanvas")


def _as_str_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value else []
    return [str(item) for item in value if str(item)]


class AppSettings:
    def __init__(self, store: QSettings | None = None) -> None:
        configure_identity()
        self.store = store if store is not None else QSettings()
        version = self.store.value("schema_version", 0)
        try:
            version_int = int(version)
        except (TypeError, ValueError):
            version_int = 0
        if version_int != SCHEMA_VERSION:
            self._reset_layout_state()
            self.store.setValue("schema_version", SCHEMA_VERSION)

    def _reset_layout_state(self) -> None:
        for key in ("main/geometry", "main/state", "docks/state", "layers/visible", "layers/locked", "layers/active"):
            self.store.remove(key)

    def restore_window(self, window: QMainWindow) -> None:
        geometry = self.store.value("main/geometry")
        if isinstance(geometry, QByteArray) and not geometry.isEmpty():
            window.restoreGeometry(geometry)
        state = self.store.value("main/state")
        if isinstance(state, QByteArray) and not state.isEmpty():
            window.restoreState(state, 1)

    def save_window(self, window: QMainWindow) -> None:
        self.store.setValue("main/geometry", window.saveGeometry())
        self.store.setValue("main/state", window.saveState(1))
        self.store.sync()

    def recent_files(self) -> list[str]:
        files = _as_str_list(self.store.value("files/recent", []))
        return [item for item in files if Path(item).is_file()]

    def add_recent_file(self, path: str | Path) -> None:
        resolved = str(Path(path).resolve())
        files = [item for item in _as_str_list(self.store.value("files/recent", [])) if item != resolved]
        files.insert(0, resolved)
        self.store.setValue("files/recent", files[:MAX_RECENT_FILES])
        self.store.sync()

    def clear_recent_files(self) -> None:
        self.store.remove("files/recent")
        self.store.sync()

    def last_directory(self, key: str = "files/last_dir") -> str:
        return str(self.store.value(key, "") or "")

    def set_last_directory(self, directory: str | Path, key: str = "files/last_dir") -> None:
        self.store.setValue(key, str(directory))

    def layer_state(self) -> tuple[set[str] | None, set[str] | None, str | None]:
        raw_visible = self.store.value("layers/visible")
        raw_locked = self.store.value("layers/locked")
        active = self.store.value("layers/active")
        visible = set(_as_str_list(raw_visible)) if raw_visible is not None else None
        locked = set(_as_str_list(raw_locked)) if raw_locked is not None else None
        return visible, locked, str(active) if active else None

    def save_layer_state(self, visible: set[str], locked: set[str], active: str) -> None:
        self.store.setValue("layers/visible", sorted(visible))
        self.store.setValue("layers/locked", sorted(locked))
        self.store.setValue("layers/active", active)
        self.store.sync()

    def simulation_options(self) -> dict[str, object]:
        defaults: dict[str, object] = {
            "tstop_ns": None,
            "dt_ps": None,
            "max_steps": 1500,
            "tie_floating_nwells": True,
        }
        options = dict(defaults)
        for key in defaults:
            stored = self.store.value(f"sim/{key}")
            if stored is not None:
                options[key] = stored
        return options

    def save_simulation_options(self, options: dict[str, object]) -> None:
        for key in ("tstop_ns", "dt_ps", "max_steps", "tie_floating_nwells"):
            if key in options:
                self.store.setValue(f"sim/{key}", options[key])
        self.store.sync()

    def theme_mode(self) -> str:
        mode = str(self.store.value("theme/mode", "system") or "system")
        return mode if mode in ("system", "light", "dark") else "system"

    def set_theme_mode(self, mode: str) -> None:
        self.store.setValue("theme/mode", mode)
        self.store.sync()

    def known_layer_codes(self) -> set[str]:
        return set(PALETTE_ORDER)

    def welcome_seen(self) -> bool:
        return bool(self.store.value("welcome/seen", False, type=bool))

    def set_welcome_seen(self) -> None:
        self.store.setValue("welcome/seen", True)
        self.store.sync()
