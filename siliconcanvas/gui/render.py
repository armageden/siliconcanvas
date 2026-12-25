"""Shared layout and cross-section painters plus PNG, SVG, and PDF export."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QMarginsF, QPointF, QRect, QRectF, QSize, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QImage,
    QPageSize,
    QPainter,
    QPdfWriter,
    QPen,
)
from PySide6.QtSvg import QSvgGenerator

from ..cross_section import CrossSection, cross_section
from ..model import Layout, Rect, layer_info
from ..rules import Technology
from .theme import DARK, LIGHT, Theme

_gui_app: QGuiApplication | None = None


def ensure_gui_application() -> QGuiApplication:
    """Create a QGuiApplication for offscreen rendering when none exists."""
    global _gui_app
    existing = QGuiApplication.instance()
    if existing is not None:
        return existing
    if (
        not os.environ.get("QT_QPA_PLATFORM")
        and sys.platform.startswith("linux")
        and not os.environ.get("DISPLAY")
        and not os.environ.get("WAYLAND_DISPLAY")
    ):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    _gui_app = QGuiApplication([])
    return _gui_app


def theme_for(name: str) -> Theme:
    return DARK if name == "dark" else LIGHT


@dataclass(frozen=True)
class ViewTransform:
    """Maps world lambda coordinates to pixel coordinates."""

    origin_x: float
    origin_y: float
    scale: float
    width: int
    height: int

    @classmethod
    def from_bounds(
        cls,
        bounds: tuple[float, float, float, float],
        width: int,
        height: int,
        padding: float = 4.0,
    ) -> ViewTransform:
        x0, y0, x1, y1 = bounds
        pw = max(1.0, float(x1) - float(x0) + 2.0 * padding)
        ph = max(1.0, float(y1) - float(y0) + 2.0 * padding)
        scale = max(1e-6, min(max(1, int(width)) / pw, max(1, int(height)) / ph))
        cx = (float(x0) + float(x1)) / 2.0
        cy = (float(y0) + float(y1)) / 2.0
        return cls(
            origin_x=cx - int(width) / (2.0 * scale),
            origin_y=cy - int(height) / (2.0 * scale),
            scale=scale,
            width=max(1, int(width)),
            height=max(1, int(height)),
        )

    def to_screen(self, wx: float, wy: float) -> tuple[float, float]:
        return (wx - self.origin_x) * self.scale, (wy - self.origin_y) * self.scale

    def to_world(self, sx: float, sy: float) -> tuple[float, float]:
        return sx / self.scale + self.origin_x, sy / self.scale + self.origin_y


@dataclass
class RenderOptions:
    bounds: tuple[float, float, float, float] | None = None
    padding: float = 4.0
    width: int = 1600
    height: int | None = None
    theme: str = "light"
    transparent: bool = False
    visible_layers: set[str] | None = None
    show_grid: bool = False
    show_labels: bool = True
    show_components: bool = True
    overlays: list[tuple[int, int, int, int, str]] = field(default_factory=list)


def render_bounds(layout: Layout, options: RenderOptions) -> tuple[float, float, float, float]:
    if options.bounds is not None:
        x0, y0, x1, y1 = options.bounds
        return float(min(x0, x1)), float(min(y0, y1)), float(max(x0, x1)), float(max(y0, y1))
    x0, y0, x1, y1 = layout.bounds()
    return float(x0), float(y0), float(x1), float(y1)


def render_size(layout: Layout, options: RenderOptions) -> tuple[int, int]:
    width = max(64, int(options.width))
    if options.height is not None:
        return width, max(64, int(options.height))
    x0, y0, x1, y1 = render_bounds(layout, options)
    bw = max(1.0, x1 - x0 + 2.0 * options.padding)
    bh = max(1.0, y1 - y0 + 2.0 * options.padding)
    height = max(64, int(round(width * bh / bw)))
    return width, height


def paint_grid(painter: QPainter, transform: ViewTransform, theme: Theme) -> None:
    if transform.scale < 2.2:
        return
    width, height = transform.width, transform.height
    wx0, wy0 = transform.to_world(0, 0)
    wx1, wy1 = transform.to_world(width, height)
    step = 1 if transform.scale >= 7 else (5 if transform.scale >= 3 else 10)
    minor = QColor(theme.grid_minor)
    major = QColor(theme.grid_major)
    start_x = int(wx0 // step) * step
    x = start_x
    while x <= wx1:
        sx, _ = transform.to_screen(x, 0)
        painter.setPen(major if x % (step * 10) == 0 else minor)
        painter.drawLine(QPointF(sx, 0), QPointF(sx, height))
        x += step
    start_y = int(wy0 // step) * step
    y = start_y
    while y <= wy1:
        _, sy = transform.to_screen(0, y)
        painter.setPen(major if y % (step * 10) == 0 else minor)
        painter.drawLine(QPointF(0, sy), QPointF(width, sy))
        y += step
    ox, oy = transform.to_screen(0, 0)
    if 0 <= ox <= width:
        painter.setPen(QPen(QColor(theme.axis), 1.2))
        painter.drawLine(QPointF(ox, 0), QPointF(ox, height))
    if 0 <= oy <= height:
        painter.setPen(QPen(QColor(theme.axis), 1.2))
        painter.drawLine(QPointF(0, oy), QPointF(width, oy))


def paint_selection_handles(painter: QPainter, rect: QRectF, theme: Theme) -> None:
    painter.setPen(QPen(QColor(theme.accent), 1.5))
    painter.setBrush(QColor(theme.surface))
    for point in (
        rect.topLeft(),
        rect.topRight(),
        rect.bottomLeft(),
        rect.bottomRight(),
        QPointF(rect.center().x(), rect.top()),
        QPointF(rect.center().x(), rect.bottom()),
        QPointF(rect.left(), rect.center().y()),
        QPointF(rect.right(), rect.center().y()),
    ):
        painter.drawRect(QRectF(point.x() - 3.0, point.y() - 3.0, 6.0, 6.0))
    painter.setBrush(Qt.BrushStyle.NoBrush)


def paint_layout(
    painter: QPainter,
    layout: Layout,
    tech: Technology,
    transform: ViewTransform,
    theme: Theme,
    options: RenderOptions | None = None,
    *,
    selected: list[Rect] | None = None,
    hover_rect: Rect | None = None,
    highlight_label_indices: set[int] | None = None,
) -> None:
    """Draw layout content for either a live canvas or an image export."""
    options = options or RenderOptions()
    visible = options.visible_layers
    selected_items = selected or []
    highlighted_labels = highlight_label_indices or set()
    clip_world: tuple[float, float, float, float] | None = None
    if not selected_items and hover_rect is None:
        wx0, wy0 = transform.to_world(0, 0)
        wx1, wy1 = transform.to_world(transform.width, transform.height)
        clip_world = (wx0 - 2, wy0 - 2, wx1 + 2, wy1 + 2)

    ordered = sorted(range(len(layout.rects)), key=lambda index: (layer_info(layout.rects[index].layer).z, index))
    for index in ordered:
        rect = layout.rects[index]
        if visible is not None and rect.layer not in visible:
            continue
        if clip_world is not None and (
            rect.x > clip_world[2] or rect.x2 < clip_world[0] or rect.y > clip_world[3] or rect.y2 < clip_world[1]
        ):
            continue
        info = layer_info(rect.layer)
        color = QColor(info.color)
        color.setAlpha(135 if rect.layer == "OP" else theme.layer_fill_alpha)
        sx0, sy0 = transform.to_screen(rect.x, rect.y)
        sx1, sy1 = transform.to_screen(rect.x2, rect.y2)
        screen_rect = QRectF(sx0, sy0, max(1.0, sx1 - sx0), max(1.0, sy1 - sy0))
        painter.fillRect(screen_rect, color)
        edge = color.darker(150)
        pen = QPen(edge, 1.0)
        if rect.layer == "OP":
            pen.setStyle(Qt.PenStyle.DashLine)
        is_selected = any(item is rect for item in selected_items)
        if rect is hover_rect and not is_selected:
            pen = QPen(QColor(theme.accent), 1.6)
        if is_selected:
            pen = QPen(QColor(theme.selection), 2.6)
        painter.setPen(pen)
        painter.drawRect(screen_rect)

    if options.show_labels:
        for label_index, label in enumerate(layout.labels):
            sx, sy = transform.to_screen(label.x, label.y)
            if not (-50 < sx < transform.width + 50 and -50 < sy < transform.height + 50):
                continue
            if label_index in highlighted_labels:
                metrics = painter.fontMetrics()
                box_width = metrics.horizontalAdvance(label.text) + 8
                box_height = metrics.height() + 2
                painter.fillRect(
                    QRectF(sx + 1, sy - box_height + 2, box_width, box_height),
                    QColor(theme.accent_soft),
                )
                painter.setPen(QColor(theme.accent))
            else:
                painter.setPen(QColor(theme.label))
            painter.drawText(QPointF(sx + 3, sy - 3), label.text)

    if options.show_components:
        for comp in layout.components:
            sx, sy = transform.to_screen(comp.x, comp.y)
            painter.setPen(QPen(QColor("#7c3aed"), 1.6))
            painter.setBrush(QColor("#ffffff"))
            painter.drawEllipse(QPointF(sx, sy), 4.0, 4.0)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawText(QPointF(sx + 6, sy + 4), f"{comp.kind} {comp.spec}")

    for x, y, rw, rh, _rule in options.overlays:
        sx0, sy0 = transform.to_screen(x, y)
        sx1, sy1 = transform.to_screen(x + rw, y + rh)
        pen = QPen(QColor("#dc2626"), 2.0, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.drawRect(QRectF(sx0, sy0, max(1.0, sx1 - sx0), max(1.0, sy1 - sy0)))


def paint_cross_section(
    painter: QPainter,
    section: CrossSection,
    tech: Technology,
    width: int,
    height: int,
    *,
    background: str = "#ffffff",
) -> None:
    """Draw a process cross-section into any painter device."""
    if background:
        painter.fillRect(QRectF(0, 0, width, height), QColor(background))
    margin_l, margin_r, margin_t, margin_b = 70, 24, 34, 44
    w = max(50, width - margin_l - margin_r)
    h = max(50, height - margin_t - margin_b)
    span = max(1e-9, section.x_max - section.x_min)
    total_height = max(1e-9, section.height_um)

    def to_xy(x_um: float, y_um: float) -> QPointF:
        return QPointF(
            margin_l + (x_um - section.x_min) / span * w,
            margin_t + (1.0 - (y_um / total_height)) * h,
        )

    sub_top = to_xy(section.x_min, 0.0).y()
    painter.fillRect(QRectF(margin_l, sub_top, w, margin_t + h - sub_top), QColor("#eef2f7"))
    painter.setPen(QPen(QColor("#cbd5e1"), 1))
    painter.drawLine(QPointF(margin_l, sub_top), QPointF(margin_l + w, sub_top))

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
        f"Cross-section at {section.axis}={section.position:.2f} lambda ({section.position * tech.lambda_um:.3f} um)",
    )
    painter.setPen(QColor("#475569"))
    for i in range(6):
        x = margin_l + i * w / 5.0
        val = section.x_min + span * i / 5.0
        painter.drawText(int(x) - 16, int(margin_t + h + 20), f"{val:.2f}")
    for i in range(5):
        y = margin_t + i * h / 4.0
        val = total_height * (1.0 - i / 4.0)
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


def _save_painter_output(
    path: str | Path,
    width: int,
    height: int,
    paint_fn: Callable[[QPainter, int, int], None],
    *,
    title: str = "SiliconCanvas",
    transparent: bool = False,
) -> tuple[int, int]:
    ensure_gui_application()
    target = Path(path)
    suffix = target.suffix.lower()
    width = max(64, int(width))
    height = max(64, int(height))
    if suffix == ".png":
        image = QImage(width, height, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent if transparent else Qt.GlobalColor.white)
        painter = QPainter(image)
        try:
            paint_fn(painter, width, height)
        finally:
            painter.end()
        if not image.save(str(target), "PNG"):
            raise OSError(f"could not write PNG: {target}")
        return width, height
    if suffix == ".svg":
        generator = QSvgGenerator()
        generator.setFileName(str(target))
        generator.setSize(QSize(width, height))
        generator.setViewBox(QRect(0, 0, width, height))
        generator.setTitle(title)
        painter = QPainter(generator)
        try:
            paint_fn(painter, width, height)
        finally:
            painter.end()
        if not target.is_file() or target.stat().st_size == 0:
            raise OSError(f"could not write SVG: {target}")
        return width, height
    if suffix == ".pdf":
        writer = QPdfWriter(str(target))
        writer.setTitle(title)
        writer.setResolution(300)
        writer.setPageSize(QPageSize(QSizeF(width, height), QPageSize.Unit.Point))
        writer.setPageMargins(QMarginsF(0, 0, 0, 0))
        painter = QPainter(writer)
        try:
            paint_fn(painter, width, height)
        finally:
            painter.end()
        if not target.is_file() or target.stat().st_size == 0:
            raise OSError(f"could not write PDF: {target}")
        return width, height
    raise ValueError(f"unsupported image format: {target.suffix or '(none)'}")


def save_layout_image(
    path: str | Path,
    layout: Layout,
    tech: Technology,
    options: RenderOptions | None = None,
) -> tuple[int, int]:
    options = options or RenderOptions()
    theme = theme_for(options.theme)
    width, height = render_size(layout, options)
    bounds = render_bounds(layout, options)
    transform = ViewTransform.from_bounds(bounds, width, height, padding=options.padding)

    def paint(painter: QPainter, w: int, h: int) -> None:
        if not options.transparent:
            painter.fillRect(QRectF(0, 0, w, h), QColor(theme.canvas_bg))
        if options.show_grid:
            paint_grid(painter, transform, theme)
        paint_layout(painter, layout, tech, transform, theme, options)

    return _save_painter_output(
        path,
        width,
        height,
        paint,
        title=f"SiliconCanvas layout: {layout.name}",
        transparent=options.transparent,
    )


def save_cross_section_image(
    path: str | Path,
    layout: Layout,
    tech: Technology,
    *,
    axis: str = "y",
    position: float | None = None,
    width: int = 1200,
    height: int = 640,
) -> tuple[int, int]:
    section = cross_section(layout, tech, axis=axis, position=position)

    def paint(painter: QPainter, _w: int, _h: int) -> None:
        paint_cross_section(painter, section, tech, _w, _h)

    return _save_painter_output(
        path,
        width,
        height,
        paint,
        title=f"SiliconCanvas cross-section: {layout.name}",
        transparent=False,
    )


def save_widget_image(widget, path: str | Path, *, background: str | None = None) -> tuple[int, int]:
    """Render a visible or offscreen widget to PNG, SVG, or PDF."""
    size = widget.size()
    width = max(64, int(size.width()))
    height = max(64, int(size.height()))

    def paint(painter: QPainter, _w: int, _h: int) -> None:
        if background is not None:
            painter.fillRect(QRectF(0, 0, _w, _h), QColor(background))
        widget.render(painter, QPointF(0, 0).toPoint())

    return _save_painter_output(path, width, height, paint, title="SiliconCanvas report")
