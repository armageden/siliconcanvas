"""Undo commands for layout rectangle edits."""

from __future__ import annotations

from PySide6.QtGui import QUndoCommand

from ..model import Layout, Rect


def _rect_geometry(rect: Rect) -> tuple[int, int, int, int]:
    return rect.x, rect.y, rect.w, rect.h


def _apply_geometry(rect: Rect, geometry: tuple[int, int, int, int]) -> None:
    rect.x, rect.y, rect.w, rect.h = geometry


def _index_of_identity(layout: Layout, rect: Rect) -> int | None:
    for index, candidate in enumerate(layout.rects):
        if candidate is rect:
            return index
    return None


class AddRectCommand(QUndoCommand):
    def __init__(self, layout: Layout, rect: Rect, parent: QUndoCommand | None = None) -> None:
        super().__init__(f"Add {rect.layer} rectangle", parent)
        self.layout = layout
        self.rect = rect

    def redo(self) -> None:
        if _index_of_identity(self.layout, self.rect) is None:
            self.layout.rects.append(self.rect)

    def undo(self) -> None:
        index = _index_of_identity(self.layout, self.rect)
        if index is not None:
            del self.layout.rects[index]


class DeleteRectsCommand(QUndoCommand):
    def __init__(self, layout: Layout, entries: list[tuple[int, Rect]], parent: QUndoCommand | None = None) -> None:
        count = len(entries)
        super().__init__(f"Delete {count} rectangle{'s' if count != 1 else ''}", parent)
        self.layout = layout
        self.entries = sorted(entries, key=lambda item: item[0])

    def redo(self) -> None:
        for _, rect in reversed(self.entries):
            index = _index_of_identity(self.layout, rect)
            if index is not None:
                del self.layout.rects[index]

    def undo(self) -> None:
        for index, rect in self.entries:
            if _index_of_identity(self.layout, rect) is None:
                self.layout.rects.insert(min(index, len(self.layout.rects)), rect)


class MoveRectsCommand(QUndoCommand):
    def __init__(
        self,
        layout: Layout,
        moves: list[tuple[Rect, tuple[int, int], tuple[int, int]]],
        parent: QUndoCommand | None = None,
    ) -> None:
        count = len(moves)
        super().__init__(f"Move {count} rectangle{'s' if count != 1 else ''}", parent)
        self.layout = layout
        self.moves = moves

    def redo(self) -> None:
        for rect, _, new_xy in self.moves:
            rect.x, rect.y = new_xy

    def undo(self) -> None:
        for rect, old_xy, _ in self.moves:
            rect.x, rect.y = old_xy


class ResizeRectCommand(QUndoCommand):
    def __init__(
        self,
        layout: Layout,
        rect: Rect,
        old_geometry: tuple[int, int, int, int],
        new_geometry: tuple[int, int, int, int],
        parent: QUndoCommand | None = None,
    ) -> None:
        super().__init__(f"Resize {rect.layer} rectangle", parent)
        self.layout = layout
        self.rect = rect
        self.old_geometry = old_geometry
        self.new_geometry = new_geometry

    def redo(self) -> None:
        _apply_geometry(self.rect, self.new_geometry)

    def undo(self) -> None:
        _apply_geometry(self.rect, self.old_geometry)


class SetRectsLayerCommand(QUndoCommand):
    def __init__(
        self,
        layout: Layout,
        rects: list[Rect],
        old_layers: list[str],
        new_layer: str,
        parent: QUndoCommand | None = None,
    ) -> None:
        count = len(rects)
        super().__init__(f"Change layer to {new_layer.upper()} on {count} rectangle{'s' if count != 1 else ''}", parent)
        self.layout = layout
        self.rects = rects
        self.old_layers = old_layers
        self.new_layer = new_layer.upper()

    def redo(self) -> None:
        for rect in self.rects:
            rect.layer = self.new_layer

    def undo(self) -> None:
        for rect, layer in zip(self.rects, self.old_layers, strict=True):
            rect.layer = layer


def geometry(rect: Rect) -> tuple[int, int, int, int]:
    return _rect_geometry(rect)
