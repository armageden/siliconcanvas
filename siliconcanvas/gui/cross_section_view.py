"""Process cross-section widget."""

from __future__ import annotations

from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QWidget,
)

from ..cross_section import cross_section
from ..model import Layout
from ..rules import Technology
from .render import paint_cross_section


class CrossSectionWidget(QWidget):
    """Draws a vertical cut through the layout using .rul thickness/elevation."""

    def __init__(self, layout: Layout, tech: Technology, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.layout_ref = layout
        self.tech = tech
        self.axis = "y"
        self.position: float | None = None
        self.setMinimumSize(720, 420)

    def set_layout(self, layout: Layout, tech: Technology) -> None:
        self.layout_ref = layout
        self.tech = tech
        self.update()

    def set_cut(self, axis: str, position: float | None) -> None:
        self.axis = axis
        self.position = position
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        section = cross_section(self.layout_ref, self.tech, axis=self.axis, position=self.position)
        paint_cross_section(painter, section, self.tech, self.width(), self.height())
        painter.end()
