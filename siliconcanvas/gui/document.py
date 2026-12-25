"""Document state for the editor: layout, technology, path, and undo stack."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QUndoCommand, QUndoStack

from ..model import Layout
from ..rules import Technology, rules_for_layout


class LayoutDocument(QObject):
    changed = Signal()
    dirty_changed = Signal(bool)
    path_changed = Signal()
    results_invalidated = Signal()

    def __init__(
        self,
        layout: Layout | None = None,
        tech: Technology | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.layout = layout if layout is not None else Layout(name="untitled")
        self.tech = tech if tech is not None else rules_for_layout()
        self.path: Path | None = None
        self._base_dirty = False
        self.revision = 0
        self.undo_stack = QUndoStack(self)
        self.undo_stack.setUndoLimit(200)
        self.undo_stack.indexChanged.connect(self._on_index_changed)
        self.undo_stack.cleanChanged.connect(self._on_clean_changed)

    @property
    def dirty(self) -> bool:
        return self._base_dirty or not self.undo_stack.isClean()

    def _emit_dirty(self) -> None:
        self.dirty_changed.emit(self.dirty)

    def _on_index_changed(self) -> None:
        self.revision += 1
        self.changed.emit()
        self.results_invalidated.emit()
        self._emit_dirty()

    def _on_clean_changed(self, _clean: bool) -> None:
        self._emit_dirty()

    def set_path(self, path: Path | None) -> None:
        self.path = path
        self.path_changed.emit()
        self.changed.emit()

    def set_technology(self, tech: Technology) -> None:
        self.tech = tech
        self.changed.emit()

    def set_base_dirty(self, dirty: bool) -> None:
        if self._base_dirty == dirty:
            return
        self._base_dirty = dirty
        self._emit_dirty()

    def reset_history(self, dirty: bool = False) -> None:
        self.undo_stack.clear()
        self.undo_stack.setClean()
        self._base_dirty = dirty
        self.changed.emit()
        self.results_invalidated.emit()
        self._emit_dirty()

    def mark_clean(self) -> None:
        self._base_dirty = False
        self.undo_stack.setClean()
        self._emit_dirty()

    def replace_layout(
        self,
        layout: Layout,
        tech: Technology | None = None,
        path: Path | None = None,
        dirty: bool = False,
    ) -> None:
        self.layout = layout
        if tech is not None:
            self.tech = tech
        self.path = path
        self.undo_stack.clear()
        self.undo_stack.setClean()
        self._base_dirty = dirty
        self.revision += 1
        self.changed.emit()
        self.path_changed.emit()
        self.results_invalidated.emit()
        self._emit_dirty()

    def apply(self, command: QUndoCommand) -> None:
        self.undo_stack.push(command)

    def begin_macro(self, text: str) -> None:
        self.undo_stack.beginMacro(text)

    def end_macro(self) -> None:
        self.undo_stack.endMacro()

    def undo(self) -> None:
        self.undo_stack.undo()

    def redo(self) -> None:
        self.undo_stack.redo()
