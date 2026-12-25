"""Layout canvas widget and editing tools."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..model import PALETTE_ORDER, Layout, Rect, layer_info
from ..rules import Technology
from .commands import AddRectCommand, DeleteRectsCommand, MoveRectsCommand, ResizeRectCommand
from .theme import current_theme

if TYPE_CHECKING:
    from .document import LayoutDocument


class LayoutCanvas(QWidget):
    def __init__(
        self,
        layout: Layout,
        tech: Technology,
        parent: QWidget | None = None,
        document: LayoutDocument | None = None,
    ) -> None:
        super().__init__(parent)
        self.layout_ref = layout
        self.tech = tech
        self.document = document
        self.active_layer = "ME"
        self.tool = "select"
        self.show_grid = True
        self.zoom = 8.0
        self.origin_x = 0.0
        self.origin_y = 0.0
        self.selected: list[Rect] = []
        self.overlays: list[tuple[int, int, int, int, str]] = []
        self.show_overlays = True
        self.highlight_net = ""
        self.highlight_label_indices: set[int] = set()
        self.highlight_boxes: list[tuple[int, int, int, int]] = []
        self.visible_layers: set[str] = set(PALETTE_ORDER)
        self.locked_layers: set[str] = set()
        self.hover_rect: Rect | None = None
        self.on_coords = None
        self.on_selection = None
        self.on_view_changed = None
        self.on_status = None
        self._panning = False
        self._pan_start = None
        self._pan_origin = None
        self._drag_start: tuple[int, int] | None = None
        self._preview: Rect | None = None
        self._ruler_start: tuple[int, int] | None = None
        self._ruler: tuple[tuple[int, int], tuple[int, int]] | None = None
        self._ruler_current: tuple[int, int] | None = None
        self._move_start: tuple[int, int] | None = None
        self._move_entries: list[tuple[Rect, int, int]] = []
        self._moved = False
        self._resize_handle: str | None = None
        self._resize_rect: Rect | None = None
        self._resize_original: tuple[int, int, int, int] | None = None
        self._resize_changed = False
        self._marquee_start: tuple[int, int] | None = None
        self._marquee_current: tuple[int, int] | None = None
        self._marquee_additive = False
        self.clipboard: list[tuple[int, int, int, int, str, int | None]] = []
        self._paste_count = 0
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
        self.hover_rect = None
        self._preview = None
        self._drag_start = None
        self._move_entries.clear()
        self._resize_handle = None
        self._resize_rect = None
        self._resize_original = None
        self._marquee_start = None
        self._marquee_current = None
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

    def focus_bounds(self, x: float, y: float, w: float, h: float, margin: float = 2.0) -> None:
        bw = max(1.0, w + 2.0 * margin)
        bh = max(1.0, h + 2.0 * margin)
        width = max(100, self.width())
        height = max(100, self.height())
        self.zoom = max(0.15, min(400.0, min(width / bw, height / bh)))
        self.origin_x = (x + w / 2.0) - width / (2.0 * self.zoom)
        self.origin_y = (y + h / 2.0) - height / (2.0 * self.zoom)
        self.update()
        self.notify_view_changed()

    def _selection_changed(self) -> None:
        if callable(self.on_selection):
            self.on_selection()

    def set_net_highlight(self, net_name: str, netlist) -> None:
        self.highlight_net = net_name
        if not net_name or netlist is None:
            self.clear_net_highlight()
            return
        self.highlight_label_indices = {index for index, net in netlist.label_bindings.items() if net == net_name}
        boxes: list[tuple[int, int, int, int]] = []
        for transistor in netlist.transistors:
            if net_name in (transistor.gate, transistor.source, transistor.drain, transistor.bulk):
                boxes.append((transistor.x, transistor.y, transistor.w, transistor.h))
        for passive in netlist.passives:
            if passive.net == net_name:
                boxes.append((passive.x - 2, passive.y - 2, 4, 4))
        self.highlight_boxes = boxes
        self.update()

    def clear_net_highlight(self) -> None:
        self.highlight_net = ""
        self.highlight_label_indices = set()
        self.highlight_boxes = []
        self.update()

    def notify_view_changed(self) -> None:
        if callable(self.on_view_changed):
            self.on_view_changed()

    def notify_status(self, message: str) -> None:
        if callable(self.on_status):
            self.on_status(message)

    def is_selected(self, rect: Rect) -> bool:
        return any(item is rect for item in self.selected)

    def selected_rects(self) -> list[Rect]:
        valid_ids = {id(rect) for rect in self.layout.rects}
        return [rect for rect in self.selected if id(rect) in valid_ids]

    def set_selected(self, rects: list[Rect]) -> None:
        valid_ids = {id(rect) for rect in self.layout.rects}
        self.selected = [rect for rect in rects if id(rect) in valid_ids]
        self._selection_changed()
        self.update()

    def select_all(self) -> None:
        self.set_selected([rect for rect in self.layout.rects if rect.layer in self.visible_layers])

    def clear_selection(self) -> None:
        self.set_selected([])

    def copy_selected(self) -> int:
        rects = self.selected_rects()
        if not rects:
            return 0
        self.clipboard = [(r.x, r.y, r.w, r.h, r.layer, r.option) for r in rects]
        self._paste_count = 0
        self.notify_status(f"Copied {len(rects)} rectangle{'s' if len(rects) != 1 else ''}")
        return len(rects)

    def cut_selected(self) -> int:
        selected = self.selected_rects()
        if not selected:
            return 0
        locked = sorted({r.layer for r in selected if r.layer in self.locked_layers})
        if locked:
            self.notify_status(f"Layer {', '.join(locked)} is locked; unlock it before cutting.")
            return 0
        count = self.copy_selected()
        self.delete_selected()
        return count

    def duplicate_selected(self) -> int:
        rects = self.selected_rects()
        if not rects:
            return 0
        locked = sorted({r.layer for r in rects if r.layer in self.locked_layers})
        if locked:
            self.notify_status(f"Layer {', '.join(locked)} is locked; unlock it before duplicating.")
            return 0
        new_rects = [Rect(r.x + 2, r.y + 2, r.w, r.h, r.layer, r.option) for r in rects]
        self._add_rects_as_macro(new_rects, "Duplicate")
        self.set_selected(new_rects)
        return len(new_rects)

    def paste(self) -> int:
        if not self.clipboard:
            return 0
        self._paste_count += 1
        offset = 2 * self._paste_count
        new_rects = [Rect(x + offset, y + offset, w, h, layer, option) for x, y, w, h, layer, option in self.clipboard]
        self._add_rects_as_macro(new_rects, "Paste")
        self.set_selected(new_rects)
        return len(new_rects)

    def _add_rects_as_macro(self, rects: list[Rect], text: str) -> None:
        if self.document is not None:
            self.document.begin_macro(text)
            try:
                for rect in rects:
                    self.document.apply(AddRectCommand(self.layout, rect))
            finally:
                self.document.end_macro()
        else:
            for rect in rects:
                self.layout.rects.append(rect)
        self.update()

    def _handle_at(self, sx: float, sy: float) -> str | None:
        selected = self.selected_rects()
        if self.tool != "select" or len(selected) != 1:
            return None
        rect = selected[0]
        x0, y0 = self.world_to_screen(rect.x, rect.y)
        x1, y1 = self.world_to_screen(rect.x2, rect.y2)
        points = {
            "nw": (x0, y0),
            "n": ((x0 + x1) / 2.0, y0),
            "ne": (x1, y0),
            "e": (x1, (y0 + y1) / 2.0),
            "se": (x1, y1),
            "s": ((x0 + x1) / 2.0, y1),
            "sw": (x0, y1),
            "w": (x0, (y0 + y1) / 2.0),
        }
        for name, (px, py) in points.items():
            if abs(sx - px) <= 6.0 and abs(sy - py) <= 6.0:
                return name
        return None

    @staticmethod
    def _cursor_for_handle(handle: str | None):
        if handle in ("nw", "se"):
            return Qt.CursorShape.SizeFDiagCursor
        if handle in ("ne", "sw"):
            return Qt.CursorShape.SizeBDiagCursor
        if handle in ("n", "s"):
            return Qt.CursorShape.SizeVerCursor
        if handle in ("e", "w"):
            return Qt.CursorShape.SizeHorCursor
        return Qt.CursorShape.ArrowCursor

    def _apply(self, command) -> None:
        if self.document is not None:
            self.document.apply(command)
        else:
            command.redo()

    def _hit_test(self, wx: float, wy: float) -> Rect | None:
        for rect in reversed(self.layout.rects):
            if rect.layer in self.visible_layers and rect.contains_point(wx, wy):
                return rect
        return None

    def delete_selected(self) -> None:
        selected = self.selected_rects()
        if not selected:
            return
        locked = sorted({rect.layer for rect in selected if rect.layer in self.locked_layers})
        if locked:
            self.notify_status(f"Layer {', '.join(locked)} is locked; unlock it before deleting.")
            return
        selected_ids = {id(rect) for rect in selected}
        entries = [(index, rect) for index, rect in enumerate(self.layout.rects) if id(rect) in selected_ids]
        self._apply(DeleteRectsCommand(self.layout, entries))
        self.selected.clear()
        self.update()
        self._selection_changed()

    def nudge_selected(self, dx: int, dy: int) -> None:
        selected = self.selected_rects()
        if not selected:
            return
        locked = sorted({rect.layer for rect in selected if rect.layer in self.locked_layers})
        if locked:
            self.notify_status(f"Layer {', '.join(locked)} is locked; unlock it before editing.")
            return
        moves = [(rect, (rect.x, rect.y), (rect.x + dx, rect.y + dy)) for rect in selected]
        self._apply(MoveRectsCommand(self.layout, moves))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        theme = current_theme()
        painter.fillRect(self.rect(), QColor(theme.canvas_bg))
        self._draw_grid(painter, theme)

        w, h = self.width(), self.height()
        wx0, wy0 = self.screen_to_world(0, 0)
        wx1, wy1 = self.screen_to_world(w, h)
        clip = (wx0 - 2, wy0 - 2, wx1 + 2, wy1 + 2)

        if not self.layout.rects:
            self._draw_empty_state(painter, theme)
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
            color.setAlpha(135 if r.layer == "OP" else theme.layer_fill_alpha)
            sx0, sy0 = self.world_to_screen(r.x, r.y)
            sx1, sy1 = self.world_to_screen(r.x2, r.y2)
            rect = QRectF(sx0, sy0, max(1.0, sx1 - sx0), max(1.0, sy1 - sy0))
            painter.fillRect(rect, color)
            edge = color.darker(150)
            pen = QPen(edge, 1.0)
            if r.layer == "OP":
                pen.setStyle(Qt.PenStyle.DashLine)
            selected = self.is_selected(r)
            if r is self.hover_rect and not selected:
                pen = QPen(QColor(theme.accent), 1.6)
            if selected:
                pen = QPen(QColor(theme.selection), 2.6)
            painter.setPen(pen)
            painter.drawRect(rect)
            if selected and len(self.selected) == 1:
                self._draw_selection_handles(painter, rect, theme)

        for label_index, label in enumerate(self.layout.labels):
            sx, sy = self.world_to_screen(label.x, label.y)
            if not (-50 < sx < w + 50 and -50 < sy < h + 50):
                continue
            highlighted = label_index in self.highlight_label_indices
            if highlighted:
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
        for comp in self.layout.components:
            sx, sy = self.world_to_screen(comp.x, comp.y)
            painter.setPen(QPen(QColor("#7c3aed"), 1.6))
            painter.setBrush(QColor("#ffffff"))
            painter.drawEllipse(QPointF(sx, sy), 4.0, 4.0)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawText(QPointF(sx + 6, sy + 4), f"{comp.kind} {comp.spec}")

        if self.show_overlays:
            for x, y, rw, rh, _ in self.overlays:
                sx0, sy0 = self.world_to_screen(x, y)
                sx1, sy1 = self.world_to_screen(x + rw, y + rh)
                pen = QPen(QColor("#dc2626"), 2.0, Qt.PenStyle.DashLine)
                painter.setPen(pen)
                painter.drawRect(QRectF(sx0, sy0, max(1.0, sx1 - sx0), max(1.0, sy1 - sy0)))

        if self.highlight_net:
            pen = QPen(QColor("#0891b2"), 2.4, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for x, y, rw, rh in self.highlight_boxes:
                sx0, sy0 = self.world_to_screen(x, y)
                sx1, sy1 = self.world_to_screen(x + rw, y + rh)
                painter.drawRect(QRectF(sx0 - 2, sy0 - 2, max(4.0, sx1 - sx0 + 4), max(4.0, sy1 - sy0 + 4)))

        if self._marquee_start is not None and self._marquee_current is not None:
            mx0, my0 = self._marquee_start
            mx1, my1 = self._marquee_current
            sx0, sy0 = self.world_to_screen(min(mx0, mx1), min(my0, my1))
            sx1, sy1 = self.world_to_screen(max(mx0, mx1), max(my0, my1))
            marquee_rect = QRectF(sx0, sy0, sx1 - sx0, sy1 - sy0)
            painter.fillRect(marquee_rect, QColor(theme.accent_soft))
            painter.setPen(QPen(QColor(theme.accent), 1.4, Qt.PenStyle.DashLine))
            painter.drawRect(marquee_rect)

        if self._preview is not None:
            r = self._preview
            sx0, sy0 = self.world_to_screen(r.x, r.y)
            sx1, sy1 = self.world_to_screen(r.x2, r.y2)
            rect = QRectF(sx0, sy0, sx1 - sx0, sy1 - sy0)
            painter.fillRect(rect, QColor(theme.accent_soft))
            pen = QPen(QColor(theme.accent), 2.0, Qt.PenStyle.DashLine)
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

    def _draw_empty_state(self, painter: QPainter, theme) -> None:
        box = QRectF(0, 0, self.width(), self.height())
        title_font = QFont(painter.font())
        title_font.setPointSize(15)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(QColor(theme.text))
        painter.drawText(box.adjusted(0, -28, 0, -28), Qt.AlignmentFlag.AlignCenter, "Start a new layout")
        body_font = QFont(painter.font())
        body_font.setPointSize(10)
        body_font.setBold(False)
        painter.setFont(body_font)
        painter.setPen(QColor(theme.muted))
        painter.drawText(
            box.adjusted(0, 28, 0, 28),
            Qt.AlignmentFlag.AlignCenter,
            "Open a .MSK or .CIF file, or press R and drag on the canvas to draw a rectangle.",
        )

    def _draw_selection_handles(self, painter: QPainter, rect: QRectF, theme) -> None:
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

    def _draw_grid(self, painter: QPainter, theme) -> None:
        if not self.show_grid or self.zoom < 2.2:
            return
        w, h = self.width(), self.height()
        wx0, wy0 = self.screen_to_world(0, 0)
        wx1, wy1 = self.screen_to_world(w, h)
        step = 1 if self.zoom >= 7 else (5 if self.zoom >= 3 else 10)
        minor = QColor(theme.grid_minor)
        major = QColor(theme.grid_major)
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
            painter.setPen(QPen(QColor(theme.axis), 1.2))
            painter.drawLine(QPointF(ox, 0), QPointF(ox, h))
        if 0 <= oy <= h:
            painter.setPen(QPen(QColor(theme.axis), 1.2))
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
        if self.tool == "select":
            handle = self._handle_at(pos.x(), pos.y())
            if handle is not None:
                rect = self.selected_rects()[0]
                if rect.layer in self.locked_layers:
                    self.notify_status(f"Layer {rect.layer} is locked; unlock it before resizing.")
                    return
                self._resize_handle = handle
                self._resize_rect = rect
                self._resize_original = (rect.x, rect.y, rect.w, rect.h)
                self._resize_changed = False
                return
        if self.tool == "draw":
            if self.active_layer not in self.visible_layers:
                self.notify_status(f"Layer {self.active_layer} is hidden; enable Show in the Layers panel to draw.")
                return
            if self.active_layer in self.locked_layers:
                self.notify_status(f"Layer {self.active_layer} is locked; unlock it before drawing.")
                return
            self._drag_start = (wx, wy)
            self._preview = Rect(wx, wy, 0, 0, self.active_layer)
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
            self._marquee_start = (wx, wy)
            self._marquee_current = (wx, wy)
            self._marquee_additive = ctrl
            if not ctrl:
                self.selected.clear()
                self._selection_changed()
            self.update()
            return
        if ctrl:
            if self.is_selected(hit):
                self.selected = [item for item in self.selected if item is not hit]
            else:
                self.selected.append(hit)
            self._selection_changed()
            self.update()
            return
        if not self.is_selected(hit):
            self.selected = [hit]
            self._selection_changed()
        selected = self.selected_rects()
        locked = sorted({rect.layer for rect in selected if rect.layer in self.locked_layers})
        if locked:
            self.notify_status(f"Layer {', '.join(locked)} is locked; selection only.")
            self.update()
            return
        self._move_start = (wx, wy)
        self._move_entries = [(rect, rect.x, rect.y) for rect in selected]
        self._moved = False

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        wx_f, wy_f = self.screen_to_world(pos.x(), pos.y())
        wx, wy = int(round(wx_f)), int(round(wy_f))
        if callable(self.on_coords):
            self.on_coords(wx, wy)
        if self._resize_handle is not None and self._resize_rect is not None:
            rect = self._resize_rect
            x0, y0, x1, y1 = rect.x, rect.y, rect.x2, rect.y2
            if "w" in self._resize_handle:
                x0 = wx
            if "e" in self._resize_handle:
                x1 = wx
            if "n" in self._resize_handle:
                y0 = wy
            if "s" in self._resize_handle:
                y1 = wy
            nx, ny = min(x0, x1), min(y0, y1)
            nw, nh = max(1, abs(x1 - x0)), max(1, abs(y1 - y0))
            if (nx, ny, nw, nh) != (rect.x, rect.y, rect.w, rect.h):
                rect.x, rect.y, rect.w, rect.h = nx, ny, nw, nh
                self._resize_changed = True
                self.update()
            return
        if self._marquee_start is not None:
            self._marquee_current = (wx, wy)
            self.update()
            return
        if self._panning or self._drag_start is not None or self._move_start is not None:
            hover = None
        else:
            hover = self._hit_test(wx_f, wy_f)
            if self.tool == "select":
                handle = self._handle_at(pos.x(), pos.y())
                if handle is not None:
                    self.setCursor(self._cursor_for_handle(handle))
                elif self._hit_test(wx_f, wy_f) is not None:
                    self.setCursor(Qt.CursorShape.SizeAllCursor if not self._panning else Qt.CursorShape.ArrowCursor)
                else:
                    self.setCursor(Qt.CursorShape.ArrowCursor)
        if hover is not self.hover_rect:
            self.hover_rect = hover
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
            nx, ny = (sx, sy) if rw >= 0 and rh >= 0 else ((sx + min(rw, 0), sy + min(rh, 0)))
            self._preview = Rect(nx, ny, abs(rw), abs(rh), self.active_layer)
            self.update()
            return
        if self._move_start is not None and self._move_entries:
            dx = wx - self._move_start[0]
            dy = wy - self._move_start[1]
            if dx != 0 or dy != 0:
                for rect, ox, oy in self._move_entries:
                    rect.x, rect.y = ox + dx, oy + dy
                self._moved = True
                self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor if self.tool == "select" else Qt.CursorShape.CrossCursor)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._resize_handle is not None and self._resize_rect is not None:
            rect = self._resize_rect
            original = self._resize_original
            changed = self._resize_changed
            current = (rect.x, rect.y, rect.w, rect.h)
            self._resize_handle = None
            self._resize_rect = None
            self._resize_original = None
            self._resize_changed = False
            if changed and original is not None and current != original:
                self._apply(ResizeRectCommand(self.layout, rect, original, current))
            self.update()
            return
        if self._marquee_start is not None:
            start = self._marquee_start
            pos = event.position()
            wx_f, wy_f = self.screen_to_world(pos.x(), pos.y())
            end = (int(round(wx_f)), int(round(wy_f)))
            additive = self._marquee_additive
            self._marquee_start = None
            self._marquee_current = None
            self._marquee_additive = False
            if abs(end[0] - start[0]) >= 1 or abs(end[1] - start[1]) >= 1:
                sel_rect = Rect(
                    min(start[0], end[0]), min(start[1], end[1]), abs(end[0] - start[0]), abs(end[1] - start[1]), "ME"
                )
                hits = [
                    rect
                    for rect in self.layout.rects
                    if rect.layer in self.visible_layers and rect.intersects(sel_rect)
                ]
                if additive:
                    existing = self.selected_rects()
                    existing_ids = {id(rect) for rect in existing}
                    hits = existing + [rect for rect in hits if id(rect) not in existing_ids]
                self.set_selected(hits)
            self.update()
            return
        if self.tool == "ruler" and self._ruler_start is not None:
            pos = event.position()
            wx_f, wy_f = self.screen_to_world(pos.x(), pos.y())
            endpoint = (int(round(wx_f)), int(round(wy_f)))
            self._ruler = (self._ruler_start, endpoint)
            self._ruler_current = endpoint
            self._ruler_start = None
            self.update()
            return
        if self.tool == "draw" and self._drag_start is not None:
            preview = self._preview
            self._drag_start = None
            self._preview = None
            if preview is not None and preview.w > 0 and preview.h > 0:
                self._apply(AddRectCommand(self.layout, preview))
                self.selected = [preview]
            self._selection_changed()
            self.update()
            return
        if self._move_start is not None:
            entries = list(self._move_entries)
            moved = self._moved
            self._move_start = None
            self._move_entries.clear()
            self._moved = False
            if moved and entries:
                moves = [(rect, (ox, oy), (rect.x, rect.y)) for rect, ox, oy in entries]
                self._apply(MoveRectsCommand(self.layout, moves))
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self.hover_rect is not None:
            self.hover_rect = None
            self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Delete or event.key() == Qt.Key.Key_Backspace:
            self.delete_selected()
            return
        if event.key() == Qt.Key.Key_Escape:
            self._ruler = None
            self._ruler_start = None
            self._marquee_start = None
            self._marquee_current = None
            self.selected.clear()
            self._selection_changed()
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
