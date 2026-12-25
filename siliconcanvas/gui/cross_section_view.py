"""Process cross-section widget."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QWidget,
)

from ..cross_section import cross_section
from ..model import Layout, layer_info
from ..rules import Technology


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
        painter.fillRect(self.rect(), QColor("#ffffff"))
        section = cross_section(self.layout_ref, self.tech, axis=self.axis, position=self.position)
        margin_l, margin_r, margin_t, margin_b = 70, 24, 34, 44
        w = max(50, self.width() - margin_l - margin_r)
        h = max(50, self.height() - margin_t - margin_b)
        span = max(1e-9, section.x_max - section.x_min)
        height = max(1e-9, section.height_um)

        def to_xy(x_um: float, y_um: float) -> QPointF:
            return QPointF(
                margin_l + (x_um - section.x_min) / span * w,
                margin_t + (1.0 - (y_um / height)) * h,
            )

        # Substrate band.
        sub_top = to_xy(section.x_min, 0.0).y()
        painter.fillRect(QRectF(margin_l, sub_top, w, margin_t + h - sub_top), QColor("#eef2f7"))
        painter.setPen(QPen(QColor("#cbd5e1"), 1))
        painter.drawLine(QPointF(margin_l, sub_top), QPointF(margin_l + w, sub_top))

        # Legend of layers present.
        present = []
        for seg in section.segments:
            if seg.layer not in present:
                present.append(seg.layer)
        for seg in section.segments:
            info = layer_info(seg.layer)
            color = QColor(info.color)
            color.setAlpha(190)
            tl = to_xy(seg.x0, seg.top)
            br = to_xy(seg.x1, seg.elevation)
            rect = QRectF(tl.x(), tl.y(), max(1.0, br.x() - tl.x()), max(1.0, br.y() - tl.y()))
            painter.fillRect(rect, color)
            painter.setPen(QPen(color.darker(150), 1.0))
            painter.drawRect(rect)

        painter.setPen(QColor("#1e293b"))
        painter.drawText(
            margin_l,
            20,
            f"Cross-section at {self.axis}={section.position:.2f} lambda ({section.position * self.tech.lambda_um:.3f} um)",
        )
        painter.setPen(QColor("#475569"))
        # Axes labels.
        for i in range(6):
            x = margin_l + i * w / 5.0
            val = section.x_min + span * i / 5.0
            painter.drawText(int(x) - 16, int(margin_t + h + 20), f"{val:.2f}")
        for i in range(5):
            y = margin_t + i * h / 4.0
            val = height * (1.0 - i / 4.0)
            painter.drawText(8, int(y + 4), f"{val:.2f} um")
        painter.setPen(QPen(QColor("#94a3b8"), 1))
        painter.drawRect(QRectF(margin_l, margin_t, w, h))

        legend_x = margin_l
        legend_y = margin_t + h + 36
        for code in present:
            info = layer_info(code)
            painter.fillRect(QRectF(legend_x, legend_y - 9, 10, 10), QColor(info.color))
            painter.setPen(QColor("#334155"))
            label = f"{code} {info.name}"
            painter.drawText(int(legend_x + 14), int(legend_y), label)
            legend_x += 22 + painter.fontMetrics().horizontalAdvance(label)
            if legend_x > margin_l + w - 80:
                legend_x = margin_l
                legend_y += 16
        painter.end()
