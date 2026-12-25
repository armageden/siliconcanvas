"""Autosave and crash recovery support."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QTimer

from ..fileio import atomic_write_text
from ..msk import dumps_msk, parse_msk
from .document import LayoutDocument
from .paths import recovery_dir

SNAPSHOT_NAME = "recovery.MSK"
META_NAME = "meta.json"
AUTOSAVE_INTERVAL_MS = 60_000


class AutosaveManager(QObject):
    def __init__(self, document: LayoutDocument, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.document = document
        self.timer = QTimer(self)
        self.timer.setInterval(AUTOSAVE_INTERVAL_MS)
        self.timer.timeout.connect(self.autosave_now)

    def start(self) -> None:
        self.timer.start()

    def stop(self) -> None:
        self.timer.stop()

    def snapshot_path(self) -> Path:
        return recovery_dir() / SNAPSHOT_NAME

    def meta_path(self) -> Path:
        return recovery_dir() / META_NAME

    def autosave_now(self) -> bool:
        document = self.document
        if not document.dirty:
            return False
        layout = document.layout
        if not layout.rects and not layout.labels and not layout.components:
            return False
        text = dumps_msk(layout, document.path)
        atomic_write_text(self.snapshot_path(), text)
        meta = {
            "layout_name": layout.name,
            "original_path": str(document.path) if document.path else None,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
        }
        atomic_write_text(self.meta_path(), json.dumps(meta, indent=2) + "\n")
        return True

    def pending(self) -> dict | None:
        snapshot = self.snapshot_path()
        meta_path = self.meta_path()
        if not snapshot.is_file() or not meta_path.is_file():
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        meta["snapshot_path"] = str(snapshot)
        return meta

    def load_snapshot(self) -> tuple:
        meta = self.pending()
        if meta is None:
            return None, None
        snapshot = Path(meta["snapshot_path"])
        original = Path(meta["original_path"]) if meta.get("original_path") else None
        text = snapshot.read_text(encoding="utf-8")
        layout = parse_msk(text, original)
        return layout, original

    def clear(self) -> None:
        for path in (self.snapshot_path(), self.meta_path()):
            try:
                path.unlink()
            except OSError:
                pass
