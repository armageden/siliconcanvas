"""Interactive waveform viewer built on pyqtgraph."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..fileio import atomic_write_text
from ..simulate import SimulationResult
from .theme import current_theme

COLORS = (
    "#2563eb",
    "#dc2626",
    "#16a34a",
    "#9333ea",
    "#ea580c",
    "#0891b2",
    "#ca8a04",
    "#4f46e5",
    "#db2777",
    "#0d9488",
    "#65a30d",
    "#7c3aed",
)


class WaveformDialog(QMainWindow):
    """Waveform window with per-signal toggles, cursor readout, and exports."""

    def __init__(
        self,
        result: SimulationResult,
        parent: QWidget | None = None,
        layout_name: str = "",
        stale: bool = False,
    ) -> None:
        super().__init__(parent)
        self.result = result
        self._series: dict[str, pg.PlotDataItem] = {}
        self._checks: dict[str, QCheckBox] = {}
        self._colors: dict[str, str] = {}
        title = "Waveform"
        if layout_name:
            title += f" - {layout_name}"
        if stale:
            title += " (stale: layout changed)"
        self.setWindowTitle(title)
        self.resize(960, 600)

        central = QWidget(self)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(QLabel("Signals"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(190)
        list_widget = QWidget()
        list_layout = QVBoxLayout(list_widget)
        list_layout.setContentsMargins(4, 4, 4, 4)
        list_layout.setSpacing(3)
        self._names = [name for name in result.plot_nets if name in result.voltages]
        for index, name in enumerate(self._names):
            color = COLORS[index % len(COLORS)]
            self._colors[name] = color
            check = QCheckBox(name)
            check.setChecked(True)
            check.setStyleSheet(f"QCheckBox {{ color: {color}; font-weight: 600; }}")
            check.toggled.connect(lambda checked, n=name: self._toggle(n, checked))
            self._checks[name] = check
            list_layout.addWidget(check)
        list_layout.addStretch(1)
        scroll.setWidget(list_widget)
        left_layout.addWidget(scroll, 1)
        layout.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(6)

        controls = QHBoxLayout()
        fit_button = QPushButton("Fit")
        fit_button.clicked.connect(self.fit_view)
        csv_button = QPushButton("Export CSV...")
        csv_button.clicked.connect(self._save_csv_dialog)
        dat_button = QPushButton("Export .dat...")
        dat_button.clicked.connect(self._save_dat_dialog)
        png_button = QPushButton("Export PNG...")
        png_button.clicked.connect(self._save_png_dialog)
        svg_button = QPushButton("Export SVG...")
        svg_button.clicked.connect(self._save_svg_dialog)
        for button in (fit_button, csv_button, dat_button, png_button, svg_button):
            controls.addWidget(button)
        controls.addStretch(1)
        right_layout.addLayout(controls)

        self.plot = pg.PlotWidget()
        self.plot.setBackground(current_theme().surface)
        self.plot.showGrid(x=True, y=True, alpha=0.2)
        self.plot.setLabel("bottom", "Time (ns)")
        self.plot.setLabel("left", "Voltage (V)")
        self.plot.setMinimumSize(500, 360)
        self._legend = self.plot.addLegend(offset=(10, 10))
        for name in self._names:
            values = result.voltages[name]
            item = self.plot.plot(
                result.time_ns,
                values,
                pen=pg.mkPen(self._colors[name], width=1.6),
                name=name,
            )
            self._series[name] = item
        self.cursor_line = pg.InfiniteLine(
            angle=90,
            movable=False,
            pen=pg.mkPen("#64748b", width=1.0, style=Qt.PenStyle.DashLine),
        )
        self.plot.addItem(self.cursor_line)
        self.plot.scene().sigMouseMoved.connect(self._mouse_moved)
        right_layout.addWidget(self.plot, 1)

        self.readout_label = QLabel("Move the pointer over the plot to read values.")
        self.readout_label.setObjectName("waveformReadout")
        right_layout.addWidget(self.readout_label)
        layout.addWidget(right, 1)
        self.setCentralWidget(central)
        self.fit_view()

    def fit_view(self) -> None:
        self.plot.autoRange()

    def _visible_names(self) -> list[str]:
        return [name for name in self._names if self._checks[name].isChecked()]

    def _toggle(self, name: str, visible: bool) -> None:
        item = self._series.get(name)
        if item is not None:
            item.setVisible(visible)

    def set_cursor_time(self, time_ns: float) -> None:
        self.cursor_line.setPos(float(time_ns))
        parts = [f"t={time_ns:g} ns"]
        for name in self._visible_names():
            values = self.result.voltages[name]
            if len(self.result.time_ns) == 0:
                continue
            value = float(np.interp(time_ns, self.result.time_ns, values))
            parts.append(f"{name}={value:.4g} V")
        self.readout_label.setText("  |  ".join(parts[:7]))

    def _mouse_moved(self, pos) -> None:
        if not self.plot.sceneBoundingRect().contains(pos):
            return
        point = self.plot.getViewBox().mapSceneToView(pos)
        self.set_cursor_time(float(point.x()))

    def export_csv(self, path) -> None:
        atomic_write_text(path, self.result.to_csv())

    def export_dat(self, path, title: str = "SiliconCanvas simulation") -> None:
        atomic_write_text(path, self.result.to_dat(title))

    def export_png(self, path) -> bool:
        pixmap = self.plot.grab()
        if pixmap.isNull():
            return False
        return bool(pixmap.save(str(path), "PNG"))

    def export_svg(self, path) -> None:
        from pyqtgraph.exporters import SVGExporter

        try:
            exporter = SVGExporter(self.plot.getPlotItem())
            exporter.export(str(path))
            if Path(path).is_file() and Path(path).stat().st_size > 0:
                return
        except Exception:
            pass
        self._write_simple_svg(path)

    def _write_simple_svg(self, path) -> None:
        width, height = 820, 520
        margin_left, margin_top, margin_right, margin_bottom = 70, 20, 20, 55
        plot_w = width - margin_left - margin_right
        plot_h = height - margin_top - margin_bottom
        names = self._visible_names()
        if not names or len(self.result.time_ns) == 0:
            names = []
        all_values = np.concatenate([self.result.voltages[name] for name in names]) if names else np.array([0.0, 1.0])
        t_min = float(np.min(self.result.time_ns)) if len(self.result.time_ns) else 0.0
        t_max = float(np.max(self.result.time_ns)) if len(self.result.time_ns) else 1.0
        if t_max <= t_min:
            t_max = t_min + 1.0
        v_min = float(np.min(all_values))
        v_max = float(np.max(all_values))
        if v_max <= v_min:
            v_max = v_min + 1.0
        pad = (v_max - v_min) * 0.05
        v_min -= pad
        v_max += pad

        def sx(t: float) -> float:
            return margin_left + (t - t_min) / (t_max - t_min) * plot_w

        def sy(v: float) -> float:
            return margin_top + (v_max - v) / (v_max - v_min) * plot_h

        lines = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
            '<rect width="100%" height="100%" fill="#ffffff"/>',
            f'<rect x="{margin_left}" y="{margin_top}" width="{plot_w}" height="{plot_h}" fill="none" stroke="#cbd5e1"/>',
        ]
        for frac in (0.25, 0.5, 0.75):
            y = margin_top + plot_h * frac
            x = margin_left + plot_w * frac
            lines.append(
                f'<line x1="{margin_left}" y1="{y:.1f}" x2="{width - margin_right}" y2="{y:.1f}" stroke="#e2e8f0"/>'
            )
            lines.append(
                f'<line x1="{x:.1f}" y1="{margin_top}" x2="{x:.1f}" y2="{height - margin_bottom}" stroke="#e2e8f0"/>'
            )
        if names:
            times = np.asarray(self.result.time_ns, dtype=float)
            for name in names:
                values = np.asarray(self.result.voltages[name], dtype=float)
                points = " ".join(f"{sx(float(t)):.1f},{sy(float(v)):.1f}" for t, v in zip(times, values, strict=False))
                lines.append(
                    f'<polyline fill="none" stroke="{self._colors.get(name, "#2563eb")}" '
                    f'stroke-width="1.6" points="{points}"/>'
                )
        layout_name = self.windowTitle()
        lines.append(
            f'<text x="{width / 2:.0f}" y="{height - 12}" text-anchor="middle" '
            'font-family="sans-serif" font-size="12" fill="#334155">Time (ns)</text>'
        )
        lines.append(
            f'<text x="18" y="{margin_top + plot_h / 2:.0f}" text-anchor="middle" '
            f'transform="rotate(-90 18 {margin_top + plot_h / 2:.0f})" '
            'font-family="sans-serif" font-size="12" fill="#334155">Voltage (V)</text>'
        )
        lines.append(
            f'<text x="{margin_left}" y="14" font-family="sans-serif" font-size="12" '
            f'fill="#334155">{layout_name}</text>'
        )
        lines.append("</svg>")
        atomic_write_text(path, "\n".join(lines) + "\n")

    def _default_path(self, suffix: str) -> str:
        return f"waveform{suffix}"

    def _save_csv_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export waveform CSV", self._default_path(".csv"), "CSV (*.csv)")
        if path:
            self.export_csv(path)

    def _save_dat_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export waveform data", self._default_path(".dat"), "Data (*.dat)")
        if path:
            self.export_dat(path)

    def _save_png_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export waveform image", self._default_path(".png"), "PNG (*.png)")
        if path:
            self.export_png(path)

    def _save_svg_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export waveform SVG", self._default_path(".svg"), "SVG (*.svg)")
        if path:
            self.export_svg(path)


WaveformPlot = pg.PlotWidget
