"""Navigator minimap widget."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QWidget,
)

from ..model import layer_info
from .canvas import LayoutCanvas
from .theme import current_theme


class NavigatorWidget(QWidget):
    """Overview minimap showing the layout bounds and current viewport."""

    def __init__(self, canvas: LayoutCanvas, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.canvas = canvas
        self._dragging = False
        self.setMinimumSize(170, 170)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def set_canvas(self, canvas: LayoutCanvas) -> None:
        self.canvas = canvas
        self.update()

    def _transform(self) -> tuple[float, float, float]:
        x0, y0, x1, y1 = self.canvas.layout.bounds()
        bw, bh = max(1, x1 - x0), max(1, y1 - y0)
        margin = 10.0
        w = max(1, self.width() - 2.0 * margin)
        h = max(1, self.height() - 2.0 * margin)
        scale = min(w / bw, h / bh)
        ox = margin + (w - bw * scale) / 2.0 - x0 * scale
        oy = margin + (h - bh * scale) / 2.0 - y0 * scale
        return scale, ox, oy

    def _to_nav(self, x: float, y: float) -> tuple[float, float]:
        scale, ox, oy = self._transform()
        return ox + x * scale, oy + y * scale

    def _to_world(self, px: float, py: float) -> tuple[float, float]:
        scale, ox, oy = self._transform()
        return (px - ox) / scale, (py - oy) / scale

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        theme = current_theme()
        painter.fillRect(self.rect(), QColor(theme.surface))
        if not self.canvas.layout.rects:
            painter.setPen(QColor(theme.muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No layout")
        else:
            for rect in self.canvas.layout.rects:
                if rect.layer not in self.canvas.visible_layers:
                    continue
                color = QColor(layer_info(rect.layer).color)
                color.setAlpha(185)
                x0, y0 = self._to_nav(rect.x, rect.y)
                x1, y1 = self._to_nav(rect.x2, rect.y2)
                painter.fillRect(QRectF(x0, y0, max(1.0, x1 - x0), max(1.0, y1 - y0)), color)

        wx0, wy0 = self.canvas.screen_to_world(0, 0)
        wx1, wy1 = self.canvas.screen_to_world(self.canvas.width(), self.canvas.height())
        vx0, vy0 = self._to_nav(wx0, wy0)
        vx1, vy1 = self._to_nav(wx1, wy1)
        view_rect = QRectF(vx0, vy0, max(2.0, vx1 - vx0), max(2.0, vy1 - vy0))
        painter.setPen(QPen(QColor(theme.accent), 1.6))
        painter.setBrush(QColor(theme.accent_soft))
        painter.drawRect(view_rect)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(theme.border), 1.0))
        painter.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0), 7.0, 7.0)
        painter.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._pan_to(event.position())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging and event.buttons() & Qt.MouseButton.LeftButton:
            self._pan_to(event.position())

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._dragging = False

    def _pan_to(self, pos: QPointF) -> None:
        wx, wy = self._to_world(pos.x(), pos.y())
        self.canvas.center_on(wx, wy)
        self.canvas.update()
