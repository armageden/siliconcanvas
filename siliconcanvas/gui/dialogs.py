"""Report and analysis dialogs."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..model import Layout
from ..rules import Technology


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
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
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


class SimulationOptionsDialog(QDialog):
    """Options for background transient simulation."""

    def __init__(
        self,
        layout: Layout,
        tech: Technology,
        options: dict | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        options = options or {}
        self.setWindowTitle("Run Simulation")
        self.options: dict[str, object] = {}
        form = QFormLayout(self)

        info = QLabel(
            f"Technology: {tech.name}\nLambda: {tech.lambda_um:g} um. "
            "The simulation runs in the background and can be cancelled."
        )
        info.setWordWrap(True)
        form.addRow(info)

        self.tstop_spin = QDoubleSpinBox()
        self.tstop_spin.setRange(0.001, 1_000_000.0)
        self.tstop_spin.setDecimals(3)
        self.tstop_spin.setSuffix(" ns")
        self.tstop_spin.setValue(float(options.get("tstop_ns") or layout.simu_ns or 2.0))
        form.addRow("End time:", self.tstop_spin)

        self.dt_spin = QDoubleSpinBox()
        self.dt_spin.setRange(0.0, 1_000_000.0)
        self.dt_spin.setDecimals(3)
        self.dt_spin.setSuffix(" ps")
        self.dt_spin.setSpecialValueText("Auto")
        dt_ps = options.get("dt_ps")
        self.dt_spin.setValue(float(dt_ps) if dt_ps is not None else 0.0)
        form.addRow("Time step:", self.dt_spin)

        self.max_steps_spin = QSpinBox()
        self.max_steps_spin.setRange(1, 100_000)
        self.max_steps_spin.setSingleStep(50)
        self.max_steps_spin.setValue(int(options.get("max_steps") or 1500))
        form.addRow("Max steps:", self.max_steps_spin)

        self.tie_check = QCheckBox("Tie floating n-wells to VDD (layout is not modified)")
        self.tie_check.setChecked(bool(options.get("tie_floating_nwells", True)))
        form.addRow(self.tie_check)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _accept(self) -> None:
        self.options = {
            "tstop_ns": float(self.tstop_spin.value()),
            "dt_ps": None if self.dt_spin.value() <= 0 else float(self.dt_spin.value()),
            "max_steps": int(self.max_steps_spin.value()),
            "tie_floating_nwells": bool(self.tie_check.isChecked()),
        }
        self.accept()


class ShortcutsDialog(QDialog):
    """Read-only table of keyboard shortcuts gathered from window actions."""

    def __init__(self, rows: list[tuple[str, str]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.rows = rows
        self.setWindowTitle("Keyboard Shortcuts")
        self.resize(460, 520)
        layout = QVBoxLayout(self)
        table = QTableWidget(len(rows), 2, self)
        table.setHorizontalHeaderLabels(["Command", "Shortcut"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        for row, (command, shortcut) in enumerate(rows):
            table.setItem(row, 0, QTableWidgetItem(command))
            table.setItem(row, 1, QTableWidgetItem(shortcut))
        table.resizeColumnToContents(0)
        table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.table = table


class WelcomeDialog(QDialog):
    """First-run and Help > Welcome screen with quick actions."""

    actionRequested = Signal(str)

    def __init__(self, samples: list[tuple[str, str]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Welcome to SiliconCanvas")
        self.resize(560, 380)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)
        title = QLabel("SiliconCanvas")
        title.setStyleSheet("font-size: 18pt; font-weight: 700;")
        layout.addWidget(title)
        description = QLabel(
            "A clean-room CMOS layout editor and circuit simulator for legacy .MSK and .rul files.\n"
            "Draw or open a layout, run DRC, extract a netlist, and view transient waveforms."
        )
        description.setWordWrap(True)
        layout.addWidget(description)
        row = QHBoxLayout()
        self.new_button = QPushButton("New layout")
        self.new_button.clicked.connect(lambda: self._request("new"))
        self.open_button = QPushButton("Open layout...")
        self.open_button.clicked.connect(lambda: self._request("open"))
        self.tutorial_button = QPushButton("Open tutorial")
        self.tutorial_button.clicked.connect(lambda: self._request("tutorial"))
        row.addWidget(self.new_button)
        row.addWidget(self.open_button)
        row.addWidget(self.tutorial_button)
        layout.addLayout(row)
        if samples:
            layout.addWidget(QLabel("Or start with a bundled example:"))
            sample_row = QHBoxLayout()
            self.sample_combo = QComboBox()
            for label, path in samples:
                self.sample_combo.addItem(label, path)
            self.sample_button = QPushButton("Open sample")
            self.sample_button.clicked.connect(self._request_sample)
            sample_row.addWidget(self.sample_combo, 1)
            sample_row.addWidget(self.sample_button)
            layout.addLayout(sample_row)
        else:
            self.sample_combo = None
            self.sample_button = None
        layout.addStretch(1)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)
        layout.addWidget(close_button, alignment=Qt.AlignmentFlag.AlignRight)

    def _request(self, action: str) -> None:
        self.actionRequested.emit(action)
        self.accept()

    def _request_sample(self) -> None:
        if self.sample_combo is not None:
            path = self.sample_combo.currentData()
            if path:
                self.actionRequested.emit(f"sample:{path}")
                self.accept()
