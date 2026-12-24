"""PySide6 desktop editor for SiliconCanvas."""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QAction, QActionGroup, QColor, QFont, QIcon, QKeySequence, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QFileDialog,
    QFormLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QSpinBox,
    QStyle,
    QTabWidget,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .analysis import (
    ac_analysis,
    dc_operating_point,
    estimate_parasitics,
    fft_spectrum,
    measure_waveform,
)
from .cif import import_cif, save_cif
from .cross_section import cross_section
from .gdsii import save_gds
from .drc import Violation, check_drc
from .extract import Netlist, extract_netlist
from .model import LAYERS, PALETTE_ORDER, Layout, Rect, layer_info
from .msk import load_msk, save_msk
from .rules import Technology, rules_for_layout
from .simulate import SimulationResult, export_spice, simulate

LAYER_FILL_ALPHA = 172
CANVAS_BG = "#f8faff"
GRID_MINOR = "#edf2f8"
GRID_MAJOR = "#dce5f0"
AXIS_COLOR = "#b8c4d6"
ACCENT = "#2563eb"
ACCENT_SOFT = "#e8f0fe"
SELECTION_COLOR = "#0ea5e9"

THEME_QSS = """
QMainWindow, QDialog { background: #f3f5f9; }
QWidget { color: #1e293b; font-family: "Inter", "Noto Sans", "Segoe UI", sans-serif; font-size: 10pt; }
QMenuBar { background: #ffffff; border-bottom: 1px solid #dfe6ef; padding: 3px; }
QMenuBar::item { padding: 5px 11px; border-radius: 5px; background: transparent; }
QMenuBar::item:selected { background: #e8f0fe; color: #1d4ed8; }
QMenu { background: #ffffff; border: 1px solid #d6dfeb; padding: 5px; }
QMenu::item { padding: 6px 26px 6px 12px; border-radius: 5px; }
QMenu::item:selected { background: #e8f0fe; color: #1d4ed8; }
QMenu::separator { height: 1px; background: #e5ebf3; margin: 5px 8px; }
QToolBar { background: #ffffff; border: none; border-bottom: 1px solid #dfe6ef; spacing: 4px; padding: 6px 10px; }
QToolButton { padding: 5px 10px; border-radius: 6px; border: 1px solid transparent; }
QToolButton:hover { background: #eef4ff; border-color: #d6e4ff; }
QToolButton:pressed { background: #dbeafe; }
QToolButton:checked { background: #dbeafe; color: #1d4ed8; border-color: #bfdbfe; }
QDockWidget { color: #1e293b; font-weight: 600; }
QDockWidget::title { background: #ffffff; padding: 9px 10px; border-bottom: 1px solid #e5ebf3; text-align: left; }
QTabWidget::pane { border: 1px solid #dfe6ef; background: #ffffff; border-radius: 7px; top: -1px; }
QTabBar::tab { padding: 8px 14px; background: transparent; color: #64748b; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: #1d4ed8; border-bottom: 2px solid #2563eb; font-weight: 600; }
QTabBar::tab:hover { color: #1e293b; }
QListWidget, QPlainTextEdit { background: #ffffff; border: 1px solid #d6dfeb; border-radius: 7px; padding: 4px; selection-background-color: #e8f0fe; selection-color: #1d4ed8; }
QListWidget::item { padding: 6px 8px; border-radius: 5px; }
QListWidget::item:hover { background: #f1f6ff; }
QListWidget::item:selected { background: #e8f0fe; color: #1d4ed8; }
QStatusBar { background: #ffffff; border-top: 1px solid #dfe6ef; color: #475569; }
QStatusBar QLabel { padding: 3px 9px; border-radius: 5px; background: #f1f5f9; color: #334155; margin: 3px 2px; }
QStatusBar::item { border: none; }
QToolTip { background: #1e293b; color: #ffffff; border: none; padding: 5px 7px; border-radius: 4px; }
QScrollBar:vertical { background: #f1f5f9; width: 10px; margin: 0; border-radius: 5px; }
QScrollBar::handle:vertical { background: #cbd5e1; min-height: 28px; border-radius: 5px; }
QScrollBar::handle:vertical:hover { background: #94a3b8; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: #f1f5f9; height: 10px; margin: 0; border-radius: 5px; }
QScrollBar::handle:horizontal { background: #cbd5e1; min-width: 28px; border-radius: 5px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QInputDialog, QMessageBox { background: #ffffff; }
QPushButton { background: #ffffff; border: 1px solid #cbd5e1; border-radius: 6px; padding: 6px 12px; }
QPushButton:hover { background: #f1f6ff; border-color: #93c5fd; }
QPushButton:default { background: #2563eb; color: #ffffff; border-color: #2563eb; }
QLineEdit { background: #ffffff; border: 1px solid #d6dfeb; border-radius: 6px; padding: 2px 5px; }
QLineEdit:focus { border: 1px solid #93c5fd; }
QTreeWidget { background: #ffffff; border: 1px solid #d6dfeb; border-radius: 7px; padding: 2px; }
QTreeWidget::item { padding: 5px 4px; border-radius: 4px; }
QTreeWidget::item:hover { background: #f1f6ff; }
QTreeWidget::item:selected { background: #e8f0fe; color: #1d4ed8; }
QHeaderView::section { background: #f8fafc; color: #64748b; border: none; border-bottom: 1px solid #e5ebf3; padding: 4px 6px; font-weight: 600; font-size: 9pt; }
QLabel#navInfo { color: #64748b; padding: 2px 2px; font-weight: 400; }
QLabel#drcSummary { color: #475569; padding: 4px 2px; font-weight: 600; }
"""


def _app_icon_path() -> Path:
    return Path(__file__).resolve().parent / "data" / "siliconcanvas.svg"


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setStyleSheet(THEME_QSS)


def _spice_text(nl: Netlist) -> str:
    lines = [f"* Extracted netlist for {nl.layout_name}", "* name gate source drain bulk kind L(um) W(um)"]
    for t in nl.transistors:
        lines.append(
            f"{t.name} {t.gate} {t.source} {t.drain} {t.bulk} {t.kind} "
            f"L={t.channel_length_um:g} W={t.channel_width_um:g}"
        )
    for p in nl.passives:
        lines.append(f"* {p.name} {p.kind} {p.value} {p.net} @ ({p.x},{p.y})")
    for w in nl.warning_messages:
        lines.append(f"* warning: {w}")
    return "\n".join(lines) + "\n"


class LayoutCanvas(QWidget):
    def __init__(self, layout: Layout, tech: Technology, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.layout_ref = layout
        self.tech = tech
        self.active_layer = "ME"
        self.tool = "select"
        self.show_grid = True
        self.zoom = 8.0
        self.origin_x = 0.0
        self.origin_y = 0.0
        self.selected: set[int] = set()
        self.overlays: list[tuple[int, int, int, int, str]] = []
        self.visible_layers: set[str] = set(PALETTE_ORDER)
        self.locked_layers: set[str] = set()
        self.hover_index: int | None = None
        self.on_coords = None
        self.on_selection = None
        self.on_view_changed = None
        self.on_edit_start = None
        self.on_edit_done = None
        self._panning = False
        self._pan_start = None
        self._pan_origin = None
        self._drag_start: tuple[int, int] | None = None
        self._preview: Rect | None = None
        self._ruler_start: tuple[int, int] | None = None
        self._ruler: tuple[tuple[int, int], tuple[int, int]] | None = None
        self._ruler_current: tuple[int, int] | None = None
        self._move_start: tuple[int, int] | None = None
        self._move_originals: dict[int, tuple[int, int]] = {}
        self._moved = False
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(400, 300)

    @property
    def layout(self) -> Layout:
        return self.layout_ref

    def set_layout(self, layout: Layout, tech: Technology | None = None, keep_view: bool = False) -> None:
        self.layout_ref = layout
        if tech is not None:
            self.tech = tech
        self.selected.clear()
        self.overlays.clear()
        self.hover_index = None
        self._preview = None
        self._drag_start = None
        self._move_originals.clear()
        if not keep_view:
            self.fit()
        self.update()
        self._selection_changed()

    def set_tool(self, tool: str) -> None:
        self.tool = tool
        if tool == "select":
            self.setCursor(Qt.CursorShape.ArrowCursor)
        elif tool == "ruler":
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)

    def set_layer(self, code: str) -> None:
        self.active_layer = code.upper()

    def world_to_screen(self, wx: float, wy: float) -> tuple[float, float]:
        return (wx - self.origin_x) * self.zoom, (wy - self.origin_y) * self.zoom

    def screen_to_world(self, sx: float, sy: float) -> tuple[float, float]:
        return sx / self.zoom + self.origin_x, sy / self.zoom + self.origin_y

    def fit(self) -> None:
        x0, y0, x1, y1 = self.layout.bounds()
        bw = max(1, x1 - x0)
        bh = max(1, y1 - y0)
        w = max(100, self.width())
        h = max(100, self.height())
        margin = 48.0
        self.zoom = max(0.15, min(80.0, min((w - 2 * margin) / bw, (h - 2 * margin) / bh)))
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        self.origin_x = cx - w / (2.0 * self.zoom)
        self.origin_y = cy - h / (2.0 * self.zoom)
        self.update()
        self.notify_view_changed()

    def center_on(self, x: float, y: float) -> None:
        self.origin_x = x - self.width() / (2.0 * self.zoom)
        self.origin_y = y - self.height() / (2.0 * self.zoom)
        self.update()
        self.notify_view_changed()

    def _selection_changed(self) -> None:
        if callable(self.on_selection):
            self.on_selection()

    def notify_view_changed(self) -> None:
        if callable(self.on_view_changed):
            self.on_view_changed()

    def _hit_test(self, wx: float, wy: float) -> int | None:
        for idx in range(len(self.layout.rects) - 1, -1, -1):
            r = self.layout.rects[idx]
            if (
                r.layer in self.visible_layers
                and r.layer not in self.locked_layers
                and r.contains_point(wx, wy)
            ):
                return idx
        return None

    def delete_selected(self) -> None:
        if not self.selected:
            return
        if callable(self.on_edit_start):
            self.on_edit_start()
        for idx in sorted(self.selected, reverse=True):
            if 0 <= idx < len(self.layout.rects):
                del self.layout.rects[idx]
        self.selected.clear()
        if callable(self.on_edit_done):
            self.on_edit_done(True)
        self.update()
        self._selection_changed()

    def nudge_selected(self, dx: int, dy: int) -> None:
        if not self.selected:
            return
        if callable(self.on_edit_start):
            self.on_edit_start()
        for idx in self.selected:
            r = self.layout.rects[idx]
            r.x += dx
            r.y += dy
        if callable(self.on_edit_done):
            self.on_edit_done(True)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(CANVAS_BG))
        self._draw_grid(painter)

        w, h = self.width(), self.height()
        wx0, wy0 = self.screen_to_world(0, 0)
        wx1, wy1 = self.screen_to_world(w, h)
        clip = (wx0 - 2, wy0 - 2, wx1 + 2, wy1 + 2)

        if not self.layout.rects:
            self._draw_empty_state(painter)
            painter.end()
            return

        ordered = sorted(range(len(self.layout.rects)), key=lambda i: (layer_info(self.layout.rects[i].layer).z, i))
        for idx in ordered:
            r = self.layout.rects[idx]
            if r.layer not in self.visible_layers:
                continue
            if r.x > clip[2] or r.x2 < clip[0] or r.y > clip[3] or r.y2 < clip[1]:
                continue
            info = layer_info(r.layer)
            color = QColor(info.color)
            color.setAlpha(135 if r.layer == "OP" else LAYER_FILL_ALPHA)
            sx0, sy0 = self.world_to_screen(r.x, r.y)
            sx1, sy1 = self.world_to_screen(r.x2, r.y2)
            rect = QRectF(sx0, sy0, max(1.0, sx1 - sx0), max(1.0, sy1 - sy0))
            painter.fillRect(rect, color)
            edge = color.darker(150)
            pen = QPen(edge, 1.0)
            if r.layer == "OP":
                pen.setStyle(Qt.PenStyle.DashLine)
            if idx == self.hover_index and idx not in self.selected:
                pen = QPen(QColor("#60a5fa"), 1.6)
            if idx in self.selected:
                pen = QPen(QColor(SELECTION_COLOR), 2.6)
            painter.setPen(pen)
            painter.drawRect(rect)
            if idx in self.selected and len(self.selected) == 1:
                self._draw_selection_handles(painter, rect)

        painter.setPen(QColor("#334155"))
        for label in self.layout.labels:
            sx, sy = self.world_to_screen(label.x, label.y)
            if -50 < sx < w + 50 and -50 < sy < h + 50:
                painter.drawText(QPointF(sx + 3, sy - 3), label.text)
        for comp in self.layout.components:
            sx, sy = self.world_to_screen(comp.x, comp.y)
            painter.setPen(QPen(QColor("#7c3aed"), 1.6))
            painter.setBrush(QColor("#ffffff"))
            painter.drawEllipse(QPointF(sx, sy), 4.0, 4.0)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawText(QPointF(sx + 6, sy + 4), f"{comp.kind} {comp.spec}")

        for x, y, rw, rh, _ in self.overlays:
            sx0, sy0 = self.world_to_screen(x, y)
            sx1, sy1 = self.world_to_screen(x + rw, y + rh)
            pen = QPen(QColor("#dc2626"), 2.0, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawRect(QRectF(sx0, sy0, max(1.0, sx1 - sx0), max(1.0, sy1 - sy0)))

        if self._preview is not None:
            r = self._preview
            sx0, sy0 = self.world_to_screen(r.x, r.y)
            sx1, sy1 = self.world_to_screen(r.x2, r.y2)
            rect = QRectF(sx0, sy0, sx1 - sx0, sy1 - sy0)
            painter.fillRect(rect, QColor(37, 99, 235, 28))
            pen = QPen(QColor(ACCENT), 2.0, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawRect(rect)
            painter.drawText(QPointF(sx0 + 6, sy0 - 6), f"{r.layer}  {r.w} x {r.h} λ")

        if self._ruler is not None:
            (x0, y0), (x1, y1) = self._ruler
            sx0, sy0 = self.world_to_screen(x0, y0)
            sx1, sy1 = self.world_to_screen(x1, y1)
            painter.setPen(QPen(QColor("#dc2626"), 1.8))
            painter.drawLine(QPointF(sx0, sy0), QPointF(sx1, sy1))
            for px, py in ((sx0, sy0), (sx1, sy1)):
                painter.setBrush(QColor("#ffffff"))
                painter.drawEllipse(QPointF(px, py), 3.5, 3.5)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            dx, dy = abs(x1 - x0), abs(y1 - y0)
            dist = (dx * dx + dy * dy) ** 0.5
            lam = self.tech.lambda_um
            label = f"dx={dx} dy={dy} λ  |  {dist:.2f} λ = {dist * lam:.4f} µm"
            mid_x, mid_y = (sx0 + sx1) / 2.0 + 8, (sy0 + sy1) / 2.0 - 8
            fm = painter.fontMetrics()
            w_box = fm.horizontalAdvance(label) + 12
            box = QRectF(mid_x - 2, mid_y - fm.ascent() - 4, w_box, fm.height() + 6)
            painter.fillRect(box, QColor(255, 255, 255, 235))
            painter.setPen(QPen(QColor("#dc2626"), 1.0))
            painter.drawRect(box)
            painter.setPen(QColor("#991b1b"))
            painter.drawText(QPointF(mid_x + 4, mid_y), label)

        painter.end()

    def _draw_empty_state(self, painter: QPainter) -> None:
        box = QRectF(0, 0, self.width(), self.height())
        title_font = QFont(painter.font())
        title_font.setPointSize(15)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(QColor("#1e293b"))
        painter.drawText(box.adjusted(0, -28, 0, -28), Qt.AlignmentFlag.AlignCenter, "Start a new layout")
        body_font = QFont(painter.font())
        body_font.setPointSize(10)
        body_font.setBold(False)
        painter.setFont(body_font)
        painter.setPen(QColor("#64748b"))
        painter.drawText(
            box.adjusted(0, 28, 0, 28),
            Qt.AlignmentFlag.AlignCenter,
            "Open a .MSK or .CIF file, or press R and drag on the canvas to draw a rectangle.",
        )

    def _draw_selection_handles(self, painter: QPainter, rect: QRectF) -> None:
        painter.setPen(QPen(QColor(ACCENT), 1.5))
        painter.setBrush(QColor("#ffffff"))
        for point in (
            rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight(),
            QPointF(rect.center().x(), rect.top()), QPointF(rect.center().x(), rect.bottom()),
            QPointF(rect.left(), rect.center().y()), QPointF(rect.right(), rect.center().y()),
        ):
            painter.drawRect(QRectF(point.x() - 3.0, point.y() - 3.0, 6.0, 6.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _draw_grid(self, painter: QPainter) -> None:
        if not self.show_grid or self.zoom < 2.2:
            return
        w, h = self.width(), self.height()
        wx0, wy0 = self.screen_to_world(0, 0)
        wx1, wy1 = self.screen_to_world(w, h)
        step = 1 if self.zoom >= 7 else (5 if self.zoom >= 3 else 10)
        minor = QColor(GRID_MINOR)
        major = QColor(GRID_MAJOR)
        start_x = int(wx0 // step) * step
        x = start_x
        while x <= wx1:
            sx, _ = self.world_to_screen(x, 0)
            painter.setPen(major if x % (step * 10) == 0 else minor)
            painter.drawLine(QPointF(sx, 0), QPointF(sx, h))
            x += step
        start_y = int(wy0 // step) * step
        y = start_y
        while y <= wy1:
            _, sy = self.world_to_screen(0, y)
            painter.setPen(major if y % (step * 10) == 0 else minor)
            painter.drawLine(QPointF(0, sy), QPointF(w, sy))
            y += step
        ox, oy = self.world_to_screen(0, 0)
        if 0 <= ox <= w:
            painter.setPen(QPen(QColor(AXIS_COLOR), 1.2))
            painter.drawLine(QPointF(ox, 0), QPointF(ox, h))
        if 0 <= oy <= h:
            painter.setPen(QPen(QColor(AXIS_COLOR), 1.2))
            painter.drawLine(QPointF(0, oy), QPointF(w, oy))

    def wheelEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        wx, wy = self.screen_to_world(pos.x(), pos.y())
        factor = 1.2 if event.angleDelta().y() > 0 else 1.0 / 1.2
        self.zoom = max(0.15, min(400.0, self.zoom * factor))
        self.origin_x = wx - pos.x() / self.zoom
        self.origin_y = wy - pos.y() / self.zoom
        self.update()
        self.notify_view_changed()
        if callable(self.on_coords):
            self.on_coords(int(round(wx)), int(round(wy)))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        wx_f, wy_f = self.screen_to_world(pos.x(), pos.y())
        wx, wy = int(round(wx_f)), int(round(wy_f))
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning = True
            self._pan_start = (pos.x(), pos.y())
            self._pan_origin = (self.origin_x, self.origin_y)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self.tool == "draw":
            if self.active_layer in self.locked_layers:
                return
            self._drag_start = (wx, wy)
            self._preview = Rect(wx, wy, 0, 0, self.active_layer)
            self._pending_started = False
            if callable(self.on_edit_start):
                self.on_edit_start()
            self._pending_started = True
            return
        if self.tool == "ruler":
            self._ruler_start = (wx, wy)
            self._ruler = ((wx, wy), (wx, wy))
            self._ruler_current = (wx, wy)
            self.update()
            return
        hit = self._hit_test(wx_f, wy_f)
        ctrl = bool(event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier))
        if hit is None:
            if not ctrl:
                self.selected.clear()
                self._selection_changed()
                self.update()
            return
        if ctrl:
            if hit in self.selected:
                self.selected.remove(hit)
            else:
                self.selected.add(hit)
            self._selection_changed()
            self.update()
            return
        if hit not in self.selected:
            self.selected = {hit}
            self._selection_changed()
        self._move_start = (wx, wy)
        self._move_originals = {i: (self.layout.rects[i].x, self.layout.rects[i].y) for i in self.selected if 0 <= i < len(self.layout.rects)}
        self._moved = False
        self._pending_started = False
        if callable(self.on_edit_start):
            self.on_edit_start()
        self._pending_started = True

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        wx_f, wy_f = self.screen_to_world(pos.x(), pos.y())
        wx, wy = int(round(wx_f)), int(round(wy_f))
        if callable(self.on_coords):
            self.on_coords(wx, wy)
        if self._panning or self._drag_start is not None or self._move_start is not None:
            hover = None
        else:
            hover = self._hit_test(wx_f, wy_f)
        if hover != self.hover_index:
            self.hover_index = hover
            self.update()
        if self._panning and self._pan_start is not None and self._pan_origin is not None:
            dx = pos.x() - self._pan_start[0]
            dy = pos.y() - self._pan_start[1]
            self.origin_x = self._pan_origin[0] - dx / self.zoom
            self.origin_y = self._pan_origin[1] - dy / self.zoom
            self.update()
            self.notify_view_changed()
            return
        if self.tool == "ruler" and self._ruler_start is not None:
            self._ruler = (self._ruler_start, (wx, wy))
            self._ruler_current = (wx, wy)
            self.update()
            return
        if self.tool == "draw" and self._drag_start is not None:
            sx, sy = self._drag_start
            rw, rh = wx - sx, wy - sy
            nx, ny = (sx, sy) if rw >= 0 and rh >= 0 else (
                (sx + min(rw, 0), sy + min(rh, 0))
            )
            self._preview = Rect(nx, ny, abs(rw), abs(rh), self.active_layer)
            self.update()
            return
        if self._move_start is not None and self.selected:
            dx = wx - self._move_start[0]
            dy = wy - self._move_start[1]
            if dx != 0 or dy != 0:
                for idx, (ox, oy) in self._move_originals.items():
                    r = self.layout.rects[idx]
                    r.x, r.y = ox + dx, oy + dy
                self._moved = True
                self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor if self.tool == "select" else Qt.CursorShape.CrossCursor)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self.tool == "ruler" and self._ruler_start is not None:
            self._ruler = (self._ruler_start, (wx, wy))
            self._ruler_current = (wx, wy)
            self.update()
            return
        if self.tool == "ruler" and self._ruler_start is not None:
            self._ruler_start = None
            self._ruler_current = None
            self.update()
            return
        if self.tool == "draw" and self._drag_start is not None:
            preview = self._preview
            self._drag_start = None
            self._preview = None
            changed = False
            if preview is not None and preview.w > 0 and preview.h > 0:
                self.layout.rects.append(preview)
                self.selected = {len(self.layout.rects) - 1}
                changed = True
            if callable(self.on_edit_done):
                self.on_edit_done(changed)
            self._selection_changed()
            self.update()
            return
        if self._move_start is not None:
            self._move_start = None
            self._move_originals.clear()
            changed = self._moved
            self._moved = False
            if callable(self.on_edit_done):
                self.on_edit_done(changed)
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self.hover_index is not None:
            self.hover_index = None
            self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Delete or event.key() == Qt.Key.Key_Backspace:
            self.delete_selected()
            return
        if event.key() == Qt.Key.Key_Escape and self.tool == "ruler":
            self._ruler = None
            self._ruler_start = None
            self.update()
            return
        step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        if event.key() == Qt.Key.Key_Left:
            self.nudge_selected(-step, 0)
        elif event.key() == Qt.Key.Key_Right:
            self.nudge_selected(step, 0)
        elif event.key() == Qt.Key.Key_Up:
            self.nudge_selected(0, -step)
        elif event.key() == Qt.Key.Key_Down:
            self.nudge_selected(0, step)
        else:
            super().keyPressEvent(event)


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
        painter.fillRect(self.rect(), QColor("#ffffff"))
        if not self.canvas.layout.rects:
            painter.setPen(QColor("#94a3b8"))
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
        painter.setPen(QPen(QColor(ACCENT), 1.6))
        painter.setBrush(QColor(37, 99, 235, 28))
        painter.drawRect(view_rect)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#d6dfeb"), 1.0))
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


class WaveformPlot(QWidget):
    COLORS = ("#1e88e5", "#e53935", "#43a047", "#8e24aa", "#fb8c00", "#00897b", "#6d4c41", "#3949ab")

    def __init__(self, result: SimulationResult, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.result = result
        self.setMinimumSize(640, 360)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#ffffff"))
        names = [n for n in self.result.plot_nets if n in self.result.voltages][:8]
        if not names:
            painter.drawText(20, 30, "No signals to plot")
            painter.end()
            return
        margin_l, margin_r, margin_t, margin_b = 70, 20, 30, 45
        w = self.width() - margin_l - margin_r
        h = self.height() - margin_t - margin_b
        t = self.result.time_ns
        arrays = [self.result.voltages[n] for n in names]
        vmin = min(float(a.min()) for a in arrays)
        vmax = max(float(a.max()) for a in arrays)
        if abs(vmax - vmin) < 1e-9:
            vmax = vmin + 1.0
        vmin -= 0.05 * (vmax - vmin)
        vmax += 0.05 * (vmax - vmin)
        tmax = float(t[-1]) if len(t) else 1.0

        def pt(tv: float, vv: float) -> QPointF:
            return QPointF(margin_l + (tv / tmax) * w, margin_t + (1.0 - (vv - vmin) / (vmax - vmin)) * h)

        painter.setPen(QPen(QColor("#cccccc"), 1))
        for i in range(6):
            y = margin_t + i * h / 5.0
            painter.drawLine(QPointF(margin_l, y), QPointF(margin_l + w, y))
            vv = vmax - i * (vmax - vmin) / 5.0
            painter.setPen(QColor("#444444"))
            painter.drawText(8, int(y + 4), f"{vv:.2f}V")
            painter.setPen(QPen(QColor("#cccccc"), 1))
        for i in range(6):
            x = margin_l + i * w / 5.0
            painter.drawLine(QPointF(x, margin_t), QPointF(x, margin_t + h))
            painter.setPen(QColor("#444444"))
            painter.drawText(int(x - 14), int(margin_t + h + 22), f"{tmax * i / 5.0:.2f}")
            painter.setPen(QPen(QColor("#cccccc"), 1))
        painter.setPen(QColor("#222222"))
        painter.drawText(margin_l, 18, f"Time (ns),  dt={self.result.timestep_ns:.4g} ns")
        painter.drawRect(QRectF(margin_l, margin_t, w, h))

        legend_x = margin_l + 8
        for idx, (name, arr) in enumerate(zip(names, arrays)):
            color = QColor(self.COLORS[idx % len(self.COLORS)])
            painter.setPen(QPen(color, 1.8))
            path_points = [pt(float(tv), float(vv)) for tv, vv in zip(t, arr)]
            for p1, p2 in zip(path_points, path_points[1:]):
                painter.drawLine(p1, p2)
            painter.fillRect(QRectF(legend_x, 12, 10, 10), color)
            painter.setPen(QColor("#222222"))
            painter.drawText(legend_x + 14, 21, name)
            legend_x += 22 + painter.fontMetrics().horizontalAdvance(name) + 16
        painter.end()


class WaveformDialog(QMainWindow):
    def __init__(self, result: SimulationResult, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Simulation")
        self.result = result
        plot = WaveformPlot(result)
        self.setCentralWidget(plot)
        self.resize(820, 520)
        self._maybe_save = QAction("Save .dat...", self)
        self._maybe_save.triggered.connect(self._save_dat)
        self._save_csv_action = QAction("Export .csv...", self)
        self._save_csv_action.triggered.connect(self._save_csv)
        menu = self.menuBar().addMenu("&File")
        menu.addAction(self._maybe_save)
        menu.addAction(self._save_csv_action)

    def _save_dat(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save waveform", "simulation.dat", "DAT files (*.dat);;All files (*)")
        if path:
            self.result.write_dat(path)

    def _save_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export waveform CSV", "simulation.csv", "CSV files (*.csv);;All files (*)")
        if path:
            self.result.write_csv(path)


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
        painter.drawText(margin_l, 20, f"Cross-section at {self.axis}={section.position:.2f} lambda ({section.position * self.tech.lambda_um:.3f} um)")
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


class TextReportDialog(QMainWindow):
    """Simple window that shows a text report with a copy-friendly text area."""

    def __init__(self, title: str, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(text)
        self.setCentralWidget(view)
        self.resize(820, 560)
        self.text_view = view


class _AcDialog(QDialog):
    """Options for small-signal AC analysis."""

    def __init__(self, layout: Layout, tech: Technology, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("AC Analysis")
        self.input_net = ""
        self.f_start = 1e3
        self.f_stop = 1e9
        self.points = 41
        self.time_ns = 0.0
        form = QFormLayout(self)
        self.input_edit = QLineEdit("")
        self.input_edit.setPlaceholderText("auto (first clock/pulse/sine source)")
        self.f_start_spin = QSpinBox()
        self.f_start_spin.setRange(1, 10**12)
        self.f_start_spin.setValue(1_000)
        self.f_start_spin.setSuffix(" Hz")
        self.f_stop_spin = QSpinBox()
        self.f_stop_spin.setRange(1, 10**12)
        self.f_stop_spin.setValue(1_000_000_000)
        self.f_stop_spin.setSuffix(" Hz")
        self.points_spin = QSpinBox()
        self.points_spin.setRange(2, 1000)
        self.points_spin.setValue(41)
        self.time_edit = QLineEdit("0")
        self.time_edit.setPlaceholderText("Bias time (ns)")
        form.addRow("Input net:", self.input_edit)
        form.addRow("Start frequency:", self.f_start_spin)
        form.addRow("Stop frequency:", self.f_stop_spin)
        form.addRow("Points:", self.points_spin)
        form.addRow("Bias time (ns):", self.time_edit)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _accept(self) -> None:
        self.input_net = self.input_edit.text().strip()
        self.f_start = float(self.f_start_spin.value())
        self.f_stop = float(self.f_stop_spin.value())
        self.points = int(self.points_spin.value())
        try:
            self.time_ns = float(self.time_edit.text())
        except ValueError:
            self.time_ns = 0.0
        self.accept()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.layout = Layout(name="untitled")
        self.tech = rules_for_layout()
        self.path: Path | None = None
        self.dirty = False
        self.undo_stack: list[Layout] = []
        self.redo_stack: list[Layout] = []
        self._pending_snapshot: Layout | None = None
        self.violations: list[Violation] = []
        self.last_netlist: Netlist | None = None
        self.last_result: SimulationResult | None = None
        self.setWindowTitle("SiliconCanvas")
        self.setMinimumSize(1000, 650)
        self.resize(1440, 900)
        self.setAcceptDrops(True)
        if _app_icon_path().is_file():
            self.setWindowIcon(QIcon(str(_app_icon_path())))
        self._build_ui()
        self._sync_actions()

    def _build_ui(self) -> None:
        self.canvas = LayoutCanvas(self.layout, self.tech, self)
        self.canvas.on_coords = self._on_coords
        self.canvas.on_selection = self._on_selection
        self.canvas.on_view_changed = self._view_changed
        self.canvas.on_edit_start = self._edit_start
        self.canvas.on_edit_done = self._edit_done
        self.setCentralWidget(self.canvas)

        self.coord_label = QLabel("x=0 y=0")
        self.status_layer_label = QLabel("Layer: ME")
        self.zoom_label = QLabel("")
        for label in (self.coord_label, self.status_layer_label, self.zoom_label):
            label.setObjectName("statusChip")
        self.statusBar().addPermanentWidget(self.coord_label)
        self.statusBar().addPermanentWidget(self.status_layer_label)
        self.statusBar().addPermanentWidget(self.zoom_label)
        self.statusBar().showMessage("Ready")

        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_dock()

    def _std_icon(self, name: str) -> QIcon:
        pixmap = getattr(QStyle.StandardPixmap, name, None)
        return self.style().standardIcon(pixmap) if pixmap is not None else QIcon()

    def _action(self, text: str, slot, shortcut: str | None = None, checkable: bool = False,
                icon: str | None = None) -> QAction:
        action = QAction(text, self)
        action.setCheckable(checkable)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        if icon:
            action.setIcon(self._std_icon(icon))
        action.triggered.connect(slot)
        return action

    def _build_actions(self) -> None:
        self.act_new = self._action("&New", self.new_layout, "Ctrl+N", icon="SP_FileIcon")
        self.act_open = self._action("&Open...", self.open_dialog, "Ctrl+O", icon="SP_DialogOpenButton")
        self.act_save = self._action("&Save", self.save_file, "Ctrl+S", icon="SP_DialogSaveButton")
        self.act_save_as = self._action("Save &As...", self.save_as, "Ctrl+Shift+S")
        self.act_export_cif = self._action("Export &CIF...", self.export_cif)
        self.act_export_gds = self._action("Export &GDSII...", self.export_gds)
        self.act_rules = self._action("Load &Rule File...", self.load_rules_dialog)
        self.act_quit = self._action("&Quit", self.close, "Ctrl+Q")

        self.act_undo = self._action("&Undo", self.undo, "Ctrl+Z", icon="SP_ArrowBack")
        self.act_redo = self._action("&Redo", self.redo, "Ctrl+Y", icon="SP_ArrowForward")
        self.act_delete = self._action("&Delete selection", self.canvas.delete_selected, "Del", icon="SP_TrashIcon")

        self.act_zoom_in = self._action("Zoom &In", lambda: self._zoom(1.25), "Ctrl+=")
        self.act_zoom_out = self._action("Zoom &Out", lambda: self._zoom(1 / 1.25), "Ctrl+-")
        self.act_fit = self._action("&Fit view", self.canvas.fit, "F")
        self.act_grid = self._action("Show &Grid", self._toggle_grid, "G", checkable=True)
        self.act_grid.setChecked(True)

        self.act_select = self._action("&Select", lambda: self._set_tool("select"), "Esc", checkable=True)
        self.act_draw = self._action("&Rectangle", lambda: self._set_tool("draw"), "R", checkable=True)
        self.act_ruler = self._action("&Ruler", lambda: self._set_tool("ruler"), "M", checkable=True)
        tool_group = QActionGroup(self)
        tool_group.setExclusive(True)
        tool_group.addAction(self.act_select)
        tool_group.addAction(self.act_draw)
        tool_group.addAction(self.act_ruler)
        self.act_select.setChecked(True)

        self.act_drc = self._action("Design Rule &Checker", self.run_drc, "Ctrl+D")
        self.act_extract = self._action("&Extract Netlist", self.run_extract, "Ctrl+E")
        self.act_simulate = self._action("Run &Simulation", lambda: self.run_simulate(True), "Ctrl+R", icon="SP_MediaPlay")
        self.act_op = self._action("DC Operating &Point", self.show_operating_point)
        self.act_ac = self._action("&AC Analysis...", self.show_ac_analysis)
        self.act_measure = self._action("&Measure Waveforms", self.show_measurements)
        self.act_fft = self._action("&FFT Spectrum", self.show_fft)
        self.act_parasitics = self._action("Estimate &Parasitics", self.show_parasitics)
        self.act_export_spice = self._action("Export &SPICE Deck...", self.export_spice_dialog)
        self.act_cross_section = self._action("Cross-&Section", self.toggle_cross_section, "Ctrl+Shift+X", checkable=True)
        self.act_verilog = self._action("Compile &Verilog...", self.compile_verilog_dialog)
        self.act_one_line = self._action("Compile &One Line...", self.compile_one_line_dialog)
        self.act_about = self._action("&About SiliconCanvas", self.show_about)

    def _build_menus(self) -> None:
        mb = self.menuBar()
        m_file = mb.addMenu("&File")
        for a in (self.act_new, self.act_open, self.act_save, self.act_save_as, self.act_export_cif, self.act_export_gds):
            m_file.addAction(a)
        m_file.addSeparator()
        m_file.addAction(self.act_rules)
        m_file.addSeparator()
        m_file.addAction(self.act_quit)

        m_edit = mb.addMenu("&Edit")
        for a in (self.act_undo, self.act_redo, self.act_delete):
            m_edit.addAction(a)

        m_view = mb.addMenu("&View")
        for a in (self.act_zoom_in, self.act_zoom_out, self.act_fit, self.act_grid, self.act_cross_section):
            m_view.addAction(a)

        m_tools = mb.addMenu("&Tools")
        for a in (self.act_drc, self.act_extract, self.act_simulate):
            m_tools.addAction(a)
        m_tools.addSeparator()
        for a in (self.act_op, self.act_ac, self.act_measure, self.act_fft, self.act_parasitics):
            m_tools.addAction(a)
        m_tools.addSeparator()
        for a in (self.act_export_spice, self.act_verilog, self.act_one_line):
            m_tools.addAction(a)

        m_help = mb.addMenu("&Help")
        m_help.addAction(self.act_about)

    def _build_toolbar(self) -> None:
        tb = QToolBar("Main toolbar", self)
        tb.setObjectName("mainToolbar")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(tb)
        tb.addAction(self.act_open)
        tb.addAction(self.act_save)
        tb.addSeparator()
        tb.addAction(self.act_select)
        tb.addAction(self.act_draw)
        tb.addAction(self.act_ruler)
        tb.addSeparator()
        for a in (self.act_zoom_in, self.act_zoom_out, self.act_fit, self.act_grid):
            tb.addAction(a)
        tb.addSeparator()
        tb.addAction(self.act_drc)
        tb.addAction(self.act_extract)
        tb.addAction(self.act_simulate)
        tb.addSeparator()
        tb.addAction(self.act_op)
        tb.addAction(self.act_ac)

    def _build_dock(self) -> None:
        self._build_navigator_dock()
        self._build_layers_dock()
        self._build_cross_section_dock()
        dock = QDockWidget("Inspector", self)
        dock.setObjectName("inspectorDock")
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        tabs = QTabWidget(self)
        self.info_label = QLabel()
        self.info_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.info_label.setWordWrap(True)
        self.info_label.setMargin(8)
        tabs.addTab(self.info_label, "Info")

        drc_page = QWidget(self)
        drc_layout = QVBoxLayout(drc_page)
        drc_layout.setContentsMargins(6, 6, 6, 6)
        drc_layout.setSpacing(4)
        self.drc_summary = QLabel("No DRC run yet.")
        self.drc_summary.setObjectName("drcSummary")
        drc_layout.addWidget(self.drc_summary)
        self.drc_list = QListWidget()
        self.drc_list.itemClicked.connect(self._violation_clicked)
        drc_layout.addWidget(self.drc_list, 1)
        tabs.addTab(drc_page, "DRC")

        self.netlist_view = QPlainTextEdit()
        self.netlist_view.setReadOnly(True)
        tabs.addTab(self.netlist_view, "Netlist")
        dock.setWidget(tabs)
        self.inspector_tabs = tabs
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.inspector = dock
        self.splitDockWidget(self.layers_dock, dock, Qt.Orientation.Vertical)
        self.resizeDocks([self.layers_dock, dock], [340, 360], Qt.Orientation.Vertical)
        self.resizeDocks([dock], [360], Qt.Orientation.Horizontal)
        self.navigator_dock.setMinimumWidth(200)
        self.layers_tree.setMinimumHeight(160)

    def _build_navigator_dock(self) -> None:
        dock = QDockWidget("Navigator", self)
        dock.setObjectName("navigatorDock")
        container = QWidget(self)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self.navigator = NavigatorWidget(self.canvas, container)
        layout.addWidget(self.navigator, 1)
        self.nav_info_label = QLabel("")
        self.nav_info_label.setObjectName("navInfo")
        self.nav_info_label.setWordWrap(True)
        layout.addWidget(self.nav_info_label)
        dock.setWidget(container)
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock)
        self.navigator_dock = dock

    def _build_layers_dock(self) -> None:
        dock = QDockWidget("Layers", self)
        dock.setObjectName("layersDock")
        container = QWidget(self)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self.layer_filter = QLineEdit(self)
        self.layer_filter.setPlaceholderText("Filter layers...")
        self.layer_filter.setClearButtonEnabled(True)
        self.layer_filter.textChanged.connect(self._filter_layers)
        layout.addWidget(self.layer_filter)

        self.layers_tree = QTreeWidget(self)
        self.layers_tree.setColumnCount(3)
        self.layers_tree.setHeaderLabels(["Layer", "Show", "Lock"])
        self.layers_tree.setRootIsDecorated(False)
        self.layers_tree.setUniformRowHeights(True)
        self.layers_tree.setIndentation(0)
        self.layers_tree.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
        self.layers_tree.setEditTriggers(QTreeWidget.EditTrigger.NoEditTriggers)
        self.layers_tree.setAlternatingRowColors(False)
        header = self.layers_tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.layers_tree.setColumnWidth(1, 56)
        self.layers_tree.setColumnWidth(2, 56)
        self.layers_tree.setMinimumWidth(250)
        container.setMinimumWidth(270)

        self.layers_tree.blockSignals(True)
        current_item = None
        for code in PALETTE_ORDER:
            info = layer_info(code)
            pix = QPixmap(18, 18)
            pix.fill(QColor(info.color))
            item = QTreeWidgetItem([f"{code}   {info.name}", "", ""])
            item.setIcon(0, QIcon(pix))
            item.setData(0, Qt.ItemDataRole.UserRole, code)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsSelectable)
            item.setCheckState(1, Qt.CheckState.Checked)
            item.setCheckState(2, Qt.CheckState.Unchecked)
            item.setToolTip(0, f"{info.name} ({info.category})")
            item.setToolTip(1, "Show or hide this layer")
            item.setToolTip(2, "Lock this layer against editing")
            self.layers_tree.addTopLevelItem(item)
            if code == "ME":
                current_item = item
        self.layers_tree.setCurrentItem(current_item)
        self.layers_tree.blockSignals(False)
        self.layers_tree.currentItemChanged.connect(self._layer_selection_changed)
        self.layers_tree.itemChanged.connect(self._layer_item_changed)
        layout.addWidget(self.layers_tree, 1)
        dock.setWidget(container)
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.layers_dock = dock
        dock.setMinimumWidth(280)

    def _build_cross_section_dock(self) -> None:
        dock = QDockWidget("Cross-section", self)
        dock.setObjectName("crossSectionDock")
        self.cross_section = CrossSectionWidget(self.layout, self.tech, self)
        dock.setWidget(self.cross_section)
        dock.setAllowedAreas(Qt.DockWidgetArea.BottomDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, dock)
        dock.hide()
        self.cross_section_dock = dock
        dock.setMaximumHeight(340)

    def _sync_actions(self) -> None:
        self.act_undo.setEnabled(bool(self.undo_stack))
        self.act_redo.setEnabled(bool(self.redo_stack))
        self.status_layer_label.setText(f"Layer: {self.canvas.active_layer}")
        self._update_info()

    def _filter_layers(self, text: str) -> None:
        needle = text.strip().casefold()
        for i in range(self.layers_tree.topLevelItemCount()):
            item = self.layers_tree.topLevelItem(i)
            code = item.data(0, Qt.ItemDataRole.UserRole) or ""
            name = layer_info(code).name
            item.setHidden(bool(needle) and needle not in f"{code} {name}".casefold())

    def _layer_selection_changed(self, current: QTreeWidgetItem | None, previous: QTreeWidgetItem | None = None) -> None:
        if current is None:
            return
        code = current.data(0, Qt.ItemDataRole.UserRole)
        if not code:
            return
        self.canvas.set_layer(code)
        self.status_layer_label.setText(f"Layer: {code}")

    def _layer_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        code = item.data(0, Qt.ItemDataRole.UserRole)
        if not code:
            return
        if column == 1:
            if item.checkState(1) == Qt.CheckState.Checked:
                self.canvas.visible_layers.add(code)
            else:
                self.canvas.visible_layers.discard(code)
        elif column == 2:
            if item.checkState(2) == Qt.CheckState.Checked:
                self.canvas.locked_layers.add(code)
                self.canvas.selected = {
                    i for i in self.canvas.selected
                    if 0 <= i < len(self.layout.rects) and self.layout.rects[i].layer != code
                }
                self._on_selection()
            else:
                self.canvas.locked_layers.discard(code)
        self.canvas.update()
        if hasattr(self, "navigator"):
            self.navigator.update()

    def _view_changed(self) -> None:
        if hasattr(self, "navigator"):
            self.navigator.update()

    def _set_tool(self, tool: str) -> None:
        self.canvas.set_tool(tool)
        mapping = {"select": self.act_select, "draw": self.act_draw, "ruler": self.act_ruler}
        mapping.get(tool, self.act_select).setChecked(True)

    def _zoom(self, factor: float) -> None:
        cx = self.canvas.width() / 2.0
        cy = self.canvas.height() / 2.0
        wx, wy = self.canvas.screen_to_world(cx, cy)
        self.canvas.zoom = max(0.15, min(400.0, self.canvas.zoom * factor))
        self.canvas.origin_x = wx - cx / self.canvas.zoom
        self.canvas.origin_y = wy - cy / self.canvas.zoom
        self.canvas.update()
        self.canvas.notify_view_changed()

    def _toggle_grid(self) -> None:
        self.canvas.show_grid = self.act_grid.isChecked()
        self.canvas.update()

    def _on_coords(self, x: int, y: int) -> None:
        lam = self.tech.lambda_um
        self.coord_label.setText(f"x={x} y={y} lambda  ({x * lam:.3f}, {y * lam:.3f} um)")
        self.zoom_label.setText(f"zoom {self.canvas.zoom:.1f}x")

    def _on_selection(self) -> None:
        n = len(self.canvas.selected)
        if n == 0:
            self.statusBar().showMessage("Ready")
        elif n == 1:
            idx = next(iter(self.canvas.selected))
            if 0 <= idx < len(self.layout.rects):
                r = self.layout.rects[idx]
                self.statusBar().showMessage(f"Selected {r.layer} ({r.x},{r.y},{r.w},{r.h})")
        else:
            self.statusBar().showMessage(f"{n} rectangles selected")

    def _update_info(self) -> None:
        if not hasattr(self, "info_label"):
            return
        x0, y0, x1, y1 = self.layout.bounds()
        lines = [
            f"<b>{self.layout.name}</b>",
            f"Path: {self.path or '(unsaved)'}",
            f"Technology: {self.tech.name}",
            f"Lambda: {self.tech.lambda_um:g} um",
            f"Rectangles: {len(self.layout.rects)}",
            f"Labels: {len(self.layout.labels)}",
            f"Passives: {len(self.layout.components)}",
            f"Bounds: ({x0},{y0}) to ({x1},{y1})",
            f"Sim time: {self.layout.simu_ns:g} ns",
            "",
            "Keys: R draw, Esc select, F fit, G grid, Del delete, Ctrl+wheel zoom",
            "Middle mouse drag pans. Arrow keys move selection by 1 lambda (Shift = 10).",
        ]
        self.info_label.setText("<br>".join(lines))
        self._refresh_navigator()

    def _refresh_navigator(self) -> None:
        if not hasattr(self, "navigator"):
            return
        self.navigator.update()
        x0, y0, x1, y1 = self.layout.bounds()
        self.nav_info_label.setText(
            f"<b>{self.layout.name}</b><br>"
            f"{len(self.layout.rects)} shapes · {len(self.layout.labels)} labels<br>"
            f"{(x1 - x0)} × {(y1 - y0)} lambda"
        )

    def _title(self) -> None:
        name = self.path.name if self.path else self.layout.name
        mark = "*" if self.dirty else ""
        self.setWindowTitle(f"SiliconCanvas - {name}{mark}")
        self._update_info()

    # Undo/redo snapshot handling.
    def _edit_start(self) -> None:
        if self._pending_snapshot is None:
            self._pending_snapshot = self.layout.clone()

    def _edit_done(self, changed: bool) -> None:
        if changed and self._pending_snapshot is not None:
            self.undo_stack.append(self._pending_snapshot)
            if len(self.undo_stack) > 50:
                self.undo_stack.pop(0)
            self.redo_stack.clear()
            self.dirty = True
            self._title()
        self._pending_snapshot = None
        self._sync_actions()

    def _replace_layout(self, layout: Layout, keep_view: bool = False) -> None:
        self.layout = layout
        self.canvas.set_layout(layout, self.tech, keep_view=keep_view)
        self.violations = []
        self.drc_list.clear()
        self.drc_summary.setText("No DRC run yet.")
        self.canvas.overlays.clear()
        self.inspector_tabs.setCurrentIndex(0)
        if hasattr(self, "cross_section"):
            self.cross_section.set_layout(layout, self.tech)
        self._title()
        self._sync_actions()

    def undo(self) -> None:
        if not self.undo_stack:
            return
        self.redo_stack.append(self.layout.clone())
        self.layout = self.undo_stack.pop()
        self.canvas.set_layout(self.layout, self.tech, keep_view=True)
        self.dirty = True
        self._title()
        self._sync_actions()

    def redo(self) -> None:
        if not self.redo_stack:
            return
        self.undo_stack.append(self.layout.clone())
        self.layout = self.redo_stack.pop()
        self.canvas.set_layout(self.layout, self.tech, keep_view=True)
        self.dirty = True
        self._title()
        self._sync_actions()

    def _maybe_discard(self) -> bool:
        if not self.dirty:
            return True
        reply = QMessageBox.question(
            self,
            "Unsaved changes",
            "Discard unsaved changes?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        return reply == QMessageBox.StandardButton.Yes

    def new_layout(self) -> None:
        if not self._maybe_discard():
            return
        self.path = None
        self.layout = Layout(name="untitled")
        self.tech = rules_for_layout()
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.dirty = False
        self.canvas.set_layout(self.layout, self.tech)
        self._replace_layout(self.layout)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        urls = event.mimeData().urls() if event.mimeData().hasUrls() else []
        if any(Path(url.toLocalFile()).suffix.lower() in (".msk", ".cif") for url in urls):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        for url in event.mimeData().urls():
            path = Path(url.toLocalFile())
            if path.suffix.lower() in (".msk", ".cif") and path.is_file():
                if self._maybe_discard():
                    self.open_path(path)
                    event.acceptProposedAction()
                return

    def open_dialog(self) -> None:
        if not self._maybe_discard():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Open layout", str(self.path.parent if self.path else Path.cwd()),
            "SiliconCanvas layouts (*.MSK *.msk *.CIF *.cif);;All files (*)",
        )
        if path:
            self.open_path(path)

    def open_path(self, path: str | Path) -> None:
        path = Path(path)
        if path.suffix.lower() == ".cif":
            tech = rules_for_layout(path)
            layout = import_cif(path.read_bytes(), tech, name=path.stem)
            layout.path = path
        else:
            layout = load_msk(path)
            tech = rules_for_layout(path)
        self.path = path
        self.tech = tech
        self.layout = layout
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.dirty = False
        self.netlist_view.clear()
        self.canvas.set_layout(layout, tech)
        self._replace_layout(layout)

    def save_file(self) -> None:
        if self.path is None or self.path.suffix.lower() == ".cif":
            self.save_as()
            return
        self._write_msk(self.path)

    def save_as(self) -> None:
        default = str(self.path) if self.path else f"{self.layout.name}.MSK"
        path, _ = QFileDialog.getSaveFileName(self, "Save layout", default, "SiliconCanvas layout (*.MSK *.msk);;All files (*)")
        if not path:
            return
        p = Path(path)
        if p.suffix == "":
            p = p.with_suffix(".MSK")
        self._write_msk(p)

    def _write_msk(self, path: Path) -> None:
        self.layout.version = datetime.now().strftime("%d/%m/%y %H:%M:%S")
        self.layout.fig_path = str(path)
        self.layout.ffig_path = str(path)
        self.layout.path = path
        self.layout.name = path.stem
        save_msk(self.layout, path)
        self.path = path
        self.dirty = False
        self._title()
        self.statusBar().showMessage(f"Saved {path}")

    def export_cif(self) -> None:
        default = str(self.path.with_suffix(".cif")) if self.path else f"{self.layout.name}.cif"
        path, _ = QFileDialog.getSaveFileName(self, "Export CIF", default, "CIF files (*.cif);;All files (*)")
        if path:
            p = Path(path)
            if p.suffix == "":
                p = p.with_suffix(".cif")
            save_cif(self.layout, self.tech, p)
            self.statusBar().showMessage(f"Exported {p}")

    def export_gds(self) -> None:
        default = str(self.path.with_suffix(".gds")) if self.path else f"{self.layout.name}.gds"
        path, _ = QFileDialog.getSaveFileName(self, "Export GDSII", default, "GDSII stream (*.gds);;All files (*)")
        if path:
            p = Path(path)
            if p.suffix == "":
                p = p.with_suffix(".gds")
            save_gds(self.layout, self.tech, p)
            self.statusBar().showMessage(f"Exported GDSII {p}")

    def load_rules_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load rule file", str(Path.cwd()), "Rule files (*.rul *.RUL);;All files (*)")
        if path:
            self.set_technology(rules_for_layout(None, path))
            self.statusBar().showMessage(f"Loaded technology: {self.tech.name}")

    def set_technology(self, tech: Technology) -> None:
        self.tech = tech
        self.canvas.tech = tech
        if hasattr(self, "cross_section"):
            self.cross_section.set_layout(self.layout, tech)
        self._update_info()
        self.canvas.update()

    def _violation_clicked(self, item: QListWidgetItem) -> None:
        idx = self.drc_list.row(item)
        if 0 <= idx < len(self.violations):
            v = self.violations[idx]
            self.canvas.center_on(v.x + v.w / 2.0, v.y + v.h / 2.0)

    def run_drc(self) -> list[Violation]:
        self.violations = check_drc(self.layout, self.tech)
        self.canvas.overlays = [(v.x, v.y, v.w, v.h, v.rule) for v in self.violations]
        self.drc_list.clear()
        for v in self.violations:
            item = QListWidgetItem(f"{v.rule} [{v.layer}] ({v.x},{v.y},{v.w},{v.h}) {v.message}")
            self.drc_list.addItem(item)
        self.drc_summary.setText(
            "No violations found." if not self.violations else f"{len(self.violations)} violation(s) found"
        )
        self.inspector_tabs.setCurrentIndex(1)
        self.canvas.update()
        self.statusBar().showMessage(f"DRC: {len(self.violations)} violation(s)")
        return self.violations

    def run_extract(self) -> Netlist:
        self.last_netlist = extract_netlist(self.layout, self.tech.lambda_um)
        self.netlist_view.setPlainText(_spice_text(self.last_netlist))
        self.inspector_tabs.setCurrentIndex(2)
        self.statusBar().showMessage(
            f"Extracted {len(self.last_netlist.transistors)} transistor(s), {len(self.last_netlist.nets)} net(s)"
        )
        return self.last_netlist

    def run_simulate(self, interactive: bool = True, show_dialog: bool = True) -> SimulationResult | None:
        if not self.layout.rects:
            if interactive:
                QMessageBox.information(self, "Simulation", "The layout is empty.")
            return None
        nl = extract_netlist(self.layout, self.tech.lambda_um)
        self.last_netlist = nl
        self.netlist_view.setPlainText(_spice_text(nl))
        if not nl.transistors:
            if interactive:
                QMessageBox.information(self, "Simulation", "No transistors were extracted from the layout.")
            return None
        tie = True
        if nl.floating_nwells and interactive:
            reply = QMessageBox.question(
                self,
                "Well Polarization Warning",
                "Floating n-well detected. Tie floating n-wells to VDD for a safe simulation?\n"
                "The layout itself is not modified.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Yes,
            )
            if reply == QMessageBox.StandardButton.Cancel:
                return None
            tie = reply == QMessageBox.StandardButton.Yes
        try:
            if interactive:
                QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            result = simulate(self.layout, self.tech, nl, tie_floating_nwells=tie)
        except Exception as exc:  # pragma: no cover - shown in UI
            if interactive:
                QApplication.restoreOverrideCursor()
                QMessageBox.critical(self, "Simulation failed", str(exc))
            raise
        finally:
            if interactive:
                QApplication.restoreOverrideCursor()
        self.last_result = result
        self.statusBar().showMessage(
            f"Simulation: {len(result.time_ns) - 1} steps, converged={result.converged}, warnings={len(result.warnings)}"
        )
        if show_dialog:
            dlg = WaveformDialog(result, self)
            dlg.show()
            self._waveform_dialog = dlg
        return result

    def compile_verilog_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open Verilog netlist", str(Path.cwd()), "Verilog text (*.txt *.v);;All files (*)")
        if not path:
            return
        try:
            self.compile_verilog_file(Path(path))
        except Exception as exc:
            QMessageBox.critical(self, "Verilog compiler", str(exc))

    def compile_verilog_file(self, path: Path, out: Path | None = None) -> Layout:
        from .verilog import compile_verilog, parse_verilog

        module, errors = parse_verilog(path.read_text(encoding="latin-1"))
        if errors:
            raise ValueError("; ".join(errors[:3]))
        layout = compile_verilog(module, self.tech)
        layout.name = path.stem
        self.path = out
        self.layout = layout
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.dirty = out is None
        self.canvas.set_layout(layout, self.tech)
        self._replace_layout(layout)
        if out is not None:
            self._write_msk(out)
        return layout

    def compile_one_line_dialog(self) -> None:
        from PySide6.QtWidgets import QInputDialog
        from .verilog import compile_boolean

        text, ok = QInputDialog.getText(self, "Compile one line", "Equation (for example inv=/in or nand2=/(a.b)):")
        if not ok or not text.strip():
            return
        try:
            layout = compile_boolean(text.strip(), self.tech)
        except Exception as exc:
            QMessageBox.critical(self, "Cell compiler", str(exc))
            return
        layout.name = "compiled"
        self.path = None
        self.layout = layout
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.dirty = True
        self.canvas.set_layout(layout, self.tech)
        self._replace_layout(layout)

    # ------------------------------------------------------------------
    # Analysis helpers
    # ------------------------------------------------------------------
    def _require_layout(self) -> bool:
        if not self.layout.rects:
            QMessageBox.information(self, "Analysis", "The layout is empty.")
            return False
        return True

    def show_operating_point(self) -> None:
        if not self._require_layout():
            return
        op = dc_operating_point(self.layout, self.tech, time_ns=0.0)
        lines = [
            f"DC operating point for {self.layout.name}",
            f"Converged: {op.converged}",
        ]
        for w in op.warnings:
            lines.append(f"warning: {w}")
        lines.append("")
        lines.append("Node voltages (V):")
        for name, value in op.voltages.items():
            lines.append(f"  {name:16s} {value:.6g}")
        lines.append("")
        lines.append("Device currents (A):")
        for name, value in op.currents.items():
            lines.append(f"  {name:16s} {value:.6g}")
        self._report("DC Operating Point", "\n".join(lines))

    def show_ac_analysis(self) -> None:
        if not self._require_layout():
            return
        dlg = _AcDialog(self.layout, self.tech, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        ac = ac_analysis(
            self.layout,
            self.tech,
            f_start_hz=dlg.f_start,
            f_stop_hz=dlg.f_stop,
            points=dlg.points,
            input_net=dlg.input_net or None,
            time_ns=dlg.time_ns,
        )
        lines = [f"Small-signal AC analysis of {self.layout.name}"]
        for w in ac.warnings:
            lines.append(f"warning: {w}")
        header = f"{'freq(Hz)':>14s}" + "".join(f"{n:>16s}" for n in ac.plot_nets)
        lines.append(header)
        for i, freq in enumerate(ac.frequencies_hz):
            lines.append(
                f"{freq:14.5g}" + "".join(f"{ac.magnitudes[n][i]:16.6g}" for n in ac.plot_nets)
            )
        self._report("AC Analysis", "\n".join(lines))
        self.last_ac = ac

    def show_measurements(self) -> None:
        if self.last_result is None:
            result = self.run_simulate(interactive=False, show_dialog=False)
            if result is None:
                return
        assert self.last_result is not None
        lines = [f"Waveform measurements for {self.layout.name}"]
        for sig in self.last_result.plot_nets:
            m = measure_waveform(self.last_result, sig).to_dict()
            lines.append(f"  {sig}:")
            for key, value in m.items():
                lines.append(f"    {key:14s} {value if value is not None else 'n/a'}")
        self._report("Measurements", "\n".join(lines))

    def show_fft(self) -> None:
        if self.last_result is None:
            result = self.run_simulate(interactive=False, show_dialog=False)
            if result is None:
                return
        assert self.last_result is not None
        lines = [f"FFT spectrum for {self.layout.name}"]
        for sig in self.last_result.plot_nets:
            spectrum = fft_spectrum(self.last_result, sig, top_n=5)
            lines.append(f"  {sig}:")
            for item in spectrum["dominant"]:
                lines.append(f"    {item['frequency_hz']:14.6g} Hz  magnitude={item['magnitude']:.6g}")
        self._report("FFT Spectrum", "\n".join(lines))

    def show_parasitics(self) -> None:
        if not self._require_layout():
            return
        data = estimate_parasitics(self.layout, self.tech)
        lines = [f"Estimated parasitics for {self.layout.name}"]
        for layer, entry in data.items():
            lines.append(
                f"  {layer:4s} resistance={entry['squares_resistance_ohm']:g} ohm  cap={entry['cap_f']:g} F"
            )
        self._report("Parasitics", "\n".join(lines))

    def export_spice_dialog(self) -> None:
        if not self._require_layout():
            return
        default = str(self.path.with_suffix(".cir")) if self.path else f"{self.layout.name}.cir"
        path, _ = QFileDialog.getSaveFileName(self, "Export SPICE deck", default, "SPICE deck (*.cir *.sp *.net);;All files (*)")
        if not path:
            return
        p = Path(path)
        if p.suffix == "":
            p = p.with_suffix(".cir")
        p.write_text(export_spice(self.layout, self.tech), encoding="utf-8")
        self.statusBar().showMessage(f"Exported SPICE deck {p}")

    def toggle_cross_section(self) -> None:
        show = self.act_cross_section.isChecked()
        self.cross_section_dock.setVisible(show)
        if show:
            self.cross_section.set_layout(self.layout, self.tech)
            self.resizeDocks([self.cross_section_dock], [300], Qt.Orientation.Vertical)
            self.cross_section_dock.raise_()

    def _report(self, title: str, text: str) -> None:
        dlg = TextReportDialog(title, text, self)
        dlg.show()
        self._report_dialog = dlg

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            "About SiliconCanvas",
            "SiliconCanvas\n\nA modern, clean-room open-source CMOS layout editor and simulator "
            "for legacy .MSK and .rul designs.",
        )


def run_gui(path: str | None = None) -> int:
    app = QApplication.instance()
    if app is None:
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
        app = QApplication(sys.argv[:1])
    apply_theme(app)
    app.setApplicationName("SiliconCanvas")
    app.setApplicationDisplayName("SiliconCanvas")
    if _app_icon_path().is_file():
        app.setWindowIcon(QIcon(str(_app_icon_path())))
    window = MainWindow()
    window.show()
    if path:
        window.open_path(path)
    return app.exec()
