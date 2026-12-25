"""Table and plot windows for DC, AC, FFT, measurement, and parasitic reports."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Sequence

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..fileio import atomic_write_text
from .render import save_widget_image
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


def _format_display(value) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.6g}"
    return str(value)


def _format_csv(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.9g}"
    return str(value)


class _SortableItem(QTableWidgetItem):
    def __lt__(self, other) -> bool:
        left = self.data(Qt.ItemDataRole.UserRole)
        right = other.data(Qt.ItemDataRole.UserRole) if isinstance(other, QTableWidgetItem) else None
        if isinstance(left, (int, float)) and isinstance(right, (int, float)):
            return bool(left < right)
        if isinstance(other, QTableWidgetItem):
            return self.text().casefold() < other.text().casefold()
        return False


def make_table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> QTableWidget:
    table = QTableWidget(len(rows), len(headers))
    table.setHorizontalHeaderLabels(list(headers))
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    table.setAlternatingRowColors(True)
    table.setSortingEnabled(False)
    for row_index, row in enumerate(rows):
        for column_index, value in enumerate(row):
            item = _SortableItem(_format_display(value))
            if isinstance(value, (int, float)):
                item.setData(Qt.ItemDataRole.UserRole, float(value))
            table.setItem(row_index, column_index, item)
    table.setSortingEnabled(True)
    if headers:
        table.horizontalHeader().setSectionResizeMode(len(headers) - 1, QHeaderView.ResizeMode.Stretch)
    table.resizeColumnsToContents()
    return table


def _csv_text(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(list(headers))
    for row in rows:
        writer.writerow([_format_csv(value) for value in row])
    return buffer.getvalue()


class AnalysisWindow(QMainWindow):
    """Common report window with export controls and a summary area."""

    def __init__(
        self,
        title: str,
        layout_name: str = "",
        stale: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.report_title = title
        self.layout_name = layout_name
        self.is_stale = stale
        window_title = title
        if layout_name:
            window_title += f" - {layout_name}"
        if stale:
            window_title += " (stale: layout changed)"
        self.setWindowTitle(window_title)
        self.resize(980, 660)

        central = QWidget(self)
        self.content_layout = QVBoxLayout(central)
        self.content_layout.setContentsMargins(10, 10, 10, 10)
        self.content_layout.setSpacing(6)

        controls = QHBoxLayout()
        for label, slot in (
            ("Export CSV...", self._save_csv_dialog),
            ("Export PNG...", self._save_png_dialog),
            ("Export SVG...", self._save_svg_dialog),
            ("Export PDF...", self._save_pdf_dialog),
        ):
            button = QPushButton(label, central)
            button.clicked.connect(slot)
            controls.addWidget(button)
        controls.addStretch(1)
        self.content_layout.addLayout(controls)

        self.summary_label = QLabel("", central)
        self.summary_label.setWordWrap(True)
        self.summary_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.content_layout.addWidget(self.summary_label)
        self.setCentralWidget(central)

    def set_summary(self, lines: Sequence[str]) -> None:
        self.summary_label.setText("\n".join(line for line in lines if line))

    def add_body(self, widget: QWidget, stretch: int = 1) -> None:
        self.content_layout.addWidget(widget, stretch)

    def export_widget(self) -> QWidget:
        return self.centralWidget()

    def csv_text(self) -> str:
        raise NotImplementedError

    def export_csv(self, path) -> None:
        atomic_write_text(path, self.csv_text())

    def export_png(self, path) -> bool:
        save_widget_image(self.export_widget(), path, background=current_theme().surface)
        return True

    def export_svg(self, path) -> bool:
        save_widget_image(self.export_widget(), path, background=current_theme().surface)
        return True

    def export_pdf(self, path) -> bool:
        save_widget_image(self.export_widget(), path, background=current_theme().surface)
        return True

    def _default_path(self, suffix: str) -> str:
        base = re.sub(r"[^A-Za-z0-9._-]+", "-", self.windowTitle()).strip("-").lower()
        return f"{base or 'report'}{suffix}"

    def _save_csv_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", self._default_path(".csv"), "CSV (*.csv)")
        if path:
            self.export_csv(path)

    def _save_image_dialog(self, fmt: str) -> None:
        suffix = f".{fmt}"
        path, _ = QFileDialog.getSaveFileName(
            self, f"Export {fmt.upper()}", self._default_path(suffix), f"{fmt.upper()} (*{suffix})"
        )
        if path:
            getattr(self, f"export_{fmt}")(path)

    def _save_png_dialog(self) -> None:
        self._save_image_dialog("png")

    def _save_svg_dialog(self) -> None:
        self._save_image_dialog("svg")

    def _save_pdf_dialog(self) -> None:
        self._save_image_dialog("pdf")


class OperatingPointWindow(AnalysisWindow):
    def __init__(self, data: dict, layout_name: str = "", stale: bool = False, parent: QWidget | None = None) -> None:
        super().__init__("DC Operating Point", layout_name, stale, parent)
        self.data = data
        self.voltages = dict(data.get("voltages", {}))
        self.currents = dict(data.get("currents", {}))
        self.converged = bool(data.get("converged", True))
        warnings = [str(item) for item in data.get("warnings", [])]
        lines = [f"Converged: {self.converged}"]
        lines.extend(f"warning: {warning}" for warning in warnings)
        self.set_summary(lines)

        voltage_rows = [(name, float(value)) for name, value in self.voltages.items()]
        current_rows = [(name, float(value)) for name, value in self.currents.items()]
        self.voltages_table = make_table(("Node", "Voltage (V)"), voltage_rows)
        self.currents_table = make_table(("Device", "Current (A)"), current_rows)

        splitter = QSplitter(Qt.Orientation.Vertical, self)
        self.plot = pg.PlotWidget()
        self.plot.setBackground(current_theme().surface)
        self.plot.setLabel("left", "Current (A)")
        self.plot.setLabel("bottom", "Device")
        self.plot.showGrid(x=False, y=True, alpha=0.2)
        if current_rows:
            names = [name for name, _ in current_rows]
            values = [value for _, value in current_rows]
            bars = pg.BarGraphItem(
                x=np.arange(len(names)),
                height=np.asarray(values, dtype=float),
                width=0.6,
                brush=COLORS[0],
            )
            self.plot.addItem(bars)
            axis = self.plot.getAxis("bottom")
            axis.setTicks([[(index, name) for index, name in enumerate(names)]])
        splitter.addWidget(self.plot)
        tables = QWidget(splitter)
        tables_layout = QHBoxLayout(tables)
        tables_layout.setContentsMargins(0, 0, 0, 0)
        tables_layout.addWidget(self.voltages_table, 1)
        tables_layout.addWidget(self.currents_table, 1)
        splitter.addWidget(tables)
        self.add_body(splitter)

    def csv_text(self) -> str:
        rows: list[tuple[str, str, float]] = []
        rows.extend(("voltage", name, float(value)) for name, value in self.voltages.items())
        rows.extend(("current", name, float(value)) for name, value in self.currents.items())
        return _csv_text(("kind", "name", "value"), rows)


class AcWindow(AnalysisWindow):
    def __init__(self, data: dict, layout_name: str = "", stale: bool = False, parent: QWidget | None = None) -> None:
        super().__init__("AC Analysis", layout_name, stale, parent)
        self.data = data
        self.frequencies = [float(value) for value in data.get("frequencies_hz", [])]
        self.plot_nets = [str(name) for name in data.get("plot_nets", [])]
        self.magnitudes = {name: [float(v) for v in values] for name, values in data.get("magnitudes", {}).items()}
        self.phases = {name: [float(v) for v in values] for name, values in data.get("phases_deg", {}).items()}
        warnings = [str(item) for item in data.get("warnings", [])]
        self.set_summary(
            [f"Small-signal AC analysis of {layout_name or 'layout'}"] + [f"warning: {w}" for w in warnings]
        )

        controls = QHBoxLayout()
        self.db_check = QCheckBox("Magnitude in dB")
        self.db_check.setChecked(True)
        self.db_check.toggled.connect(self._update_magnitude_mode)
        controls.addWidget(self.db_check)
        controls.addStretch(1)
        self.content_layout.addLayout(controls)

        self.magnitude_plot = pg.PlotWidget()
        self.magnitude_plot.setBackground(current_theme().surface)
        self.magnitude_plot.setLabel("left", "Magnitude (dB)")
        self.magnitude_plot.setLabel("bottom", "Frequency (Hz)")
        self.magnitude_plot.setLogMode(x=True, y=False)
        self.magnitude_plot.showGrid(x=True, y=True, alpha=0.2)
        self.magnitude_plot.addLegend(offset=(-10, 10))
        self.phase_plot = pg.PlotWidget()
        self.phase_plot.setBackground(current_theme().surface)
        self.phase_plot.setLabel("left", "Phase (deg)")
        self.phase_plot.setLabel("bottom", "Frequency (Hz)")
        self.phase_plot.setLogMode(x=True, y=False)
        self.phase_plot.showGrid(x=True, y=True, alpha=0.2)
        self.phase_plot.setXLink(self.magnitude_plot)

        self._magnitude_curves: dict[str, pg.PlotDataItem] = {}
        freqs = np.asarray(self.frequencies, dtype=float)
        positive = freqs > 0
        for index, name in enumerate(self.plot_nets):
            color = COLORS[index % len(COLORS)]
            pen = pg.mkPen(color, width=2)
            magnitudes = np.asarray(self.magnitudes.get(name, []), dtype=float)
            display = self._magnitude_values(magnitudes)
            self._magnitude_curves[name] = self.magnitude_plot.plot(
                freqs[positive],
                display[positive] if len(display) == len(freqs) else display,
                pen=pen,
                name=name,
            )
            phases = np.asarray(self.phases.get(name, []), dtype=float)
            self.phase_plot.plot(
                freqs[positive],
                phases[positive] if len(phases) == len(freqs) else phases,
                pen=pen,
                name=name,
            )

        headers = ["Frequency (Hz)"]
        for name in self.plot_nets:
            headers.extend((f"{name} magnitude", f"{name} phase (deg)"))
        rows = []
        for index, frequency in enumerate(self.frequencies):
            row: list[object] = [frequency]
            for name in self.plot_nets:
                magnitudes = self.magnitudes.get(name, [])
                phases = self.phases.get(name, [])
                row.extend(
                    (
                        magnitudes[index] if index < len(magnitudes) else None,
                        phases[index] if index < len(phases) else None,
                    )
                )
            rows.append(row)
        self.table = make_table(tuple(headers), rows)

        splitter = QSplitter(Qt.Orientation.Vertical, self)
        plot_widget = QWidget(splitter)
        plot_layout = QVBoxLayout(plot_widget)
        plot_layout.setContentsMargins(0, 0, 0, 0)
        plot_layout.addWidget(self.magnitude_plot, 1)
        plot_layout.addWidget(self.phase_plot, 1)
        splitter.addWidget(plot_widget)
        splitter.addWidget(self.table)
        self.add_body(splitter)

    def _magnitude_values(self, magnitudes: np.ndarray) -> np.ndarray:
        if self.db_check.isChecked():
            return 20.0 * np.log10(np.maximum(magnitudes, 1e-12))
        return magnitudes

    def _update_magnitude_mode(self, _checked: bool) -> None:
        self.magnitude_plot.setLabel("left", "Magnitude (dB)" if self.db_check.isChecked() else "Magnitude")
        for name, curve in self._magnitude_curves.items():
            magnitudes = np.asarray(self.magnitudes.get(name, []), dtype=float)
            freqs = np.asarray(self.frequencies, dtype=float)
            positive = freqs > 0
            display = self._magnitude_values(magnitudes)
            if len(display) == len(freqs):
                curve.setData(freqs[positive], display[positive])
            else:
                curve.setData(freqs[positive], display)

    def csv_text(self) -> str:
        headers = ["frequency_hz"]
        for name in self.plot_nets:
            headers.extend((f"{name}_magnitude", f"{name}_phase_deg"))
        rows = []
        for index, frequency in enumerate(self.frequencies):
            row: list[object] = [frequency]
            for name in self.plot_nets:
                magnitudes = self.magnitudes.get(name, [])
                phases = self.phases.get(name, [])
                row.extend(
                    (
                        magnitudes[index] if index < len(magnitudes) else None,
                        phases[index] if index < len(phases) else None,
                    )
                )
            rows.append(row)
        return _csv_text(tuple(headers), rows)


class FftWindow(AnalysisWindow):
    def __init__(
        self,
        signals: dict,
        converged: bool = True,
        layout_name: str = "",
        stale: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("FFT Spectrum", layout_name, stale, parent)
        self.signals = signals
        self.converged = converged
        self.set_summary([f"Converged: {converged}"])

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Signal:"))
        self.signal_combo = QComboBox()
        for name in signals:
            self.signal_combo.addItem(str(name))
        self.signal_combo.currentTextChanged.connect(self._show_signal)
        controls.addWidget(self.signal_combo, 1)
        self.content_layout.addLayout(controls)

        self.plot = pg.PlotWidget()
        self.plot.setBackground(current_theme().surface)
        self.plot.setLabel("left", "Magnitude")
        self.plot.setLabel("bottom", "Frequency (Hz)")
        self.plot.showGrid(x=True, y=True, alpha=0.2)
        self.table = make_table(("Frequency (Hz)", "Magnitude"), [])

        splitter = QSplitter(Qt.Orientation.Vertical, self)
        splitter.addWidget(self.plot)
        splitter.addWidget(self.table)
        self.add_body(splitter)
        if self.signal_combo.count():
            self._show_signal(self.signal_combo.currentText())
        else:
            self._set_spectrum(None)

    def _current_spectrum(self, name: str) -> dict:
        return self.signals.get(name, {}) if isinstance(self.signals, dict) else {}

    def _show_signal(self, name: str) -> None:
        self._set_spectrum(self._current_spectrum(name))

    def _set_spectrum(self, spectrum: dict | None) -> None:
        self.plot.clear()
        if not spectrum:
            self.table.setRowCount(0)
            return
        frequencies = spectrum.get("frequencies_hz", [])
        magnitudes = spectrum.get("magnitudes", [])
        if frequencies and magnitudes:
            self.plot.plot(
                np.asarray(frequencies, dtype=float),
                np.asarray(magnitudes, dtype=float),
                pen=pg.mkPen(COLORS[0], width=1.6),
            )
        dominant = spectrum.get("dominant", [])
        for item in dominant:
            frequency = float(item.get("frequency_hz", 0.0))
            line = pg.InfiniteLine(
                pos=frequency,
                angle=90,
                pen=pg.mkPen("#dc2626", style=Qt.PenStyle.DashLine),
            )
            self.plot.addItem(line)
        rows = [(float(item.get("frequency_hz", 0.0)), float(item.get("magnitude", 0.0))) for item in dominant]
        replacement = make_table(("Frequency (Hz)", "Magnitude"), rows)
        self.table.setRowCount(replacement.rowCount())
        self.table.setColumnCount(replacement.columnCount())
        self.table.setHorizontalHeaderLabels(
            [replacement.horizontalHeaderItem(index).text() for index in range(replacement.columnCount())]
        )
        for row in range(replacement.rowCount()):
            for column in range(replacement.columnCount()):
                self.table.setItem(row, column, replacement.item(row, column).clone())

    def csv_text(self) -> str:
        rows: list[tuple[str, float, float]] = []
        for signal, spectrum in self.signals.items():
            frequencies = spectrum.get("frequencies_hz", [])
            magnitudes = spectrum.get("magnitudes", [])
            for frequency, magnitude in zip(frequencies, magnitudes, strict=False):
                rows.append((str(signal), float(frequency), float(magnitude)))
        return _csv_text(("signal", "frequency_hz", "magnitude"), rows)


class MeasurementWindow(AnalysisWindow):
    def __init__(
        self,
        signals: dict,
        converged: bool = True,
        layout_name: str = "",
        stale: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("Measurements", layout_name, stale, parent)
        self.signals = signals
        self.converged = converged
        self.set_summary([f"Converged: {converged}"])
        rows: list[tuple[object, str, object]] = []
        for signal, values in signals.items():
            for metric, value in values.items():
                rows.append((str(signal), str(metric), value))
        self.table = make_table(("Signal", "Metric", "Value"), rows)
        self.add_body(self.table)

    def csv_text(self) -> str:
        rows = [
            (str(signal), str(metric), value)
            for signal, values in self.signals.items()
            for metric, value in values.items()
        ]
        return _csv_text(("signal", "metric", "value"), rows)


class ParasiticsWindow(AnalysisWindow):
    def __init__(self, data: dict, layout_name: str = "", stale: bool = False, parent: QWidget | None = None) -> None:
        super().__init__("Parasitics", layout_name, stale, parent)
        self.data = data
        self.set_summary([f"Estimated parasitics for {layout_name or 'layout'}"])
        rows = []
        layers: list[str] = []
        resistances: list[float] = []
        capacitances: list[float] = []
        for layer, entry in data.items():
            resistance = float(entry.get("squares_resistance_ohm", 0.0))
            capacitance = float(entry.get("cap_f", 0.0))
            rows.append((str(layer), resistance, capacitance))
            layers.append(str(layer))
            resistances.append(resistance)
            capacitances.append(capacitance)
        self.table = make_table(("Layer", "Resistance (ohm)", "Capacitance (F)"), rows)

        self.resistance_plot = pg.PlotWidget()
        self.resistance_plot.setBackground(current_theme().surface)
        self.resistance_plot.setLabel("left", "Resistance (ohm)")
        self.resistance_plot.setLabel("bottom", "Layer")
        self.resistance_plot.showGrid(x=False, y=True, alpha=0.2)
        if layers:
            self.resistance_plot.addItem(
                pg.BarGraphItem(
                    x=np.arange(len(layers)),
                    height=np.asarray(resistances, dtype=float),
                    width=0.6,
                    brush=COLORS[0],
                )
            )
            self.resistance_plot.getAxis("bottom").setTicks([[(index, layer) for index, layer in enumerate(layers)]])
        self.cap_plot = pg.PlotWidget()
        self.cap_plot.setBackground(current_theme().surface)
        self.cap_plot.setLabel("left", "Capacitance (F)")
        self.cap_plot.setLabel("bottom", "Layer")
        self.cap_plot.showGrid(x=False, y=True, alpha=0.2)
        if layers:
            self.cap_plot.addItem(
                pg.BarGraphItem(
                    x=np.arange(len(layers)),
                    height=np.asarray(capacitances, dtype=float),
                    width=0.6,
                    brush=COLORS[1],
                )
            )
            self.cap_plot.getAxis("bottom").setTicks([[(index, layer) for index, layer in enumerate(layers)]])

        splitter = QSplitter(Qt.Orientation.Vertical, self)
        plots = QWidget(splitter)
        plots_layout = QHBoxLayout(plots)
        plots_layout.setContentsMargins(0, 0, 0, 0)
        plots_layout.addWidget(self.resistance_plot, 1)
        plots_layout.addWidget(self.cap_plot, 1)
        splitter.addWidget(plots)
        splitter.addWidget(self.table)
        self.add_body(splitter)

    def csv_text(self) -> str:
        rows = [
            (
                str(layer),
                float(entry.get("squares_resistance_ohm", 0.0)),
                float(entry.get("cap_f", 0.0)),
            )
            for layer, entry in self.data.items()
        ]
        return _csv_text(("layer", "resistance_ohm", "cap_f"), rows)
