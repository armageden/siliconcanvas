"""Inspector panels: DRC browser and netlist view."""

from __future__ import annotations

import json

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..drc import Violation
from ..extract import Netlist, Passive, Transistor
from ..model import PALETTE_ORDER


def drc_report_text(
    violations: list[Violation],
    statuses: list[str] | None = None,
    reasons: list[str] | None = None,
) -> str:
    lines = [f"DRC report: {len(violations)} violation(s)"]
    for index, v in enumerate(violations):
        status = statuses[index] if statuses is not None and index < len(statuses) else "open"
        reason = reasons[index] if reasons is not None and index < len(reasons) else ""
        lines.append(f"{v.rule} [{v.layer}] ({v.x},{v.y},{v.w},{v.h}): {v.message} [{status}]")
        if v.hint:
            lines.append(f"  hint: {v.hint}")
        if status == "waived" and reason:
            lines.append(f"  waiver: {reason}")
    return "\n".join(lines) + "\n"


def drc_report_json(
    violations: list[Violation],
    statuses: list[str] | None = None,
    reasons: list[str] | None = None,
) -> str:
    payload = []
    for index, violation in enumerate(violations):
        item = violation.to_dict()
        item["status"] = statuses[index] if statuses is not None and index < len(statuses) else "open"
        item["waiver_reason"] = reasons[index] if reasons is not None and index < len(reasons) else ""
        payload.append(item)
    return json.dumps(payload, indent=2) + "\n"


class DrcTableModel(QAbstractTableModel):
    HEADERS = ("Rule", "Layer", "Location", "Message", "Hint", "Status")
    STATUS_COLUMN = 5

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._violations: list[Violation] = []
        self._statuses: list[str] = []
        self._reasons: list[str] = []

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._violations)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._violations)):
            return None
        v = self._violations[index.row()]
        if role == Qt.ItemDataRole.UserRole:
            return v
        if role == Qt.ItemDataRole.DisplayRole:
            column = index.column()
            if column == 0:
                return v.rule
            if column == 1:
                return v.layer
            if column == 2:
                return f"({v.x},{v.y},{v.w},{v.h})"
            if column == 3:
                return v.message
            if column == 4:
                return v.hint
            if column == 5:
                return self._statuses[index.row()]
        if role == Qt.ItemDataRole.ToolTipRole:
            tooltip = f"{v.rule}: {v.message}\nLayer {v.layer} at ({v.x},{v.y}) size {v.w}x{v.h}"
            if v.hint:
                tooltip += f"\nFix: {v.hint}"
            if index.row() < len(self._reasons) and self._reasons[index.row()]:
                tooltip += f"\nWaiver: {self._reasons[index.row()]}"
            return tooltip
        return None

    def set_violations(
        self,
        violations: list[Violation],
        statuses: list[str] | None = None,
        reasons: list[str] | None = None,
    ) -> None:
        self.beginResetModel()
        self._violations = list(violations)
        status_list = list(statuses) if statuses is not None else []
        reason_list = list(reasons) if reasons is not None else []
        self._statuses = [
            status_list[index] if index < len(status_list) else "open" for index in range(len(self._violations))
        ]
        self._reasons = [
            reason_list[index] if index < len(reason_list) else "" for index in range(len(self._violations))
        ]
        self.endResetModel()

    def violation(self, row: int) -> Violation | None:
        if 0 <= row < len(self._violations):
            return self._violations[row]
        return None

    def status(self, row: int) -> str:
        if 0 <= row < len(self._statuses):
            return self._statuses[row]
        return "open"

    def reason(self, row: int) -> str:
        if 0 <= row < len(self._reasons):
            return self._reasons[row]
        return ""

    def waived_count(self) -> int:
        return sum(1 for status in self._statuses if status == "waived")

    def set_status(self, row: int, status: str, reason: str | None = None) -> None:
        if 0 <= row < len(self._statuses):
            self._statuses[row] = status
            if reason is not None:
                self._reasons[row] = reason
            last = self.columnCount() - 1
            self.dataChanged.emit(self.index(row, 0), self.index(row, last))

    def mark_visited(self, row: int) -> None:
        if 0 <= row < len(self._statuses) and self._statuses[row] == "open":
            self.set_status(row, "visited")


class DrcFilterProxyModel(QSortFilterProxyModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._text = ""
        self._rule = ""
        self._layer = ""
        self.setDynamicSortFilter(True)

    def _refresh_filter(self) -> None:
        if hasattr(self, "beginFilterChange") and hasattr(self, "endFilterChange"):
            self.beginFilterChange()
            self.endFilterChange()
        else:
            self.invalidateFilter()

    def set_text(self, text: str) -> None:
        self._text = text.strip().casefold()
        self._refresh_filter()

    def set_rule(self, rule: str) -> None:
        self._rule = "" if rule in ("", "All rules") else rule
        self._refresh_filter()

    def set_layer(self, layer: str) -> None:
        self._layer = "" if layer in ("", "All layers") else layer
        self._refresh_filter()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        model = self.sourceModel()
        if not isinstance(model, DrcTableModel):
            return True
        v = model.violation(source_row)
        if v is None:
            return False
        if self._rule and v.rule != self._rule:
            return False
        if self._layer and v.layer != self._layer:
            return False
        if self._text:
            haystack = (
                f"{v.rule} {v.layer} {v.message} {v.hint} ({v.x},{v.y},{v.w},{v.h}) {model.status(source_row)}"
            ).casefold()
            if self._text not in haystack:
                return False
        return True


class DrcPanel(QWidget):
    violationActivated = Signal(object)
    exportRequested = Signal()
    overlaysToggled = Signal(bool)
    waiverUpdated = Signal(object, str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)
        self.summary_label = QLabel("No DRC run yet.")
        self.summary_label.setObjectName("drcSummary")
        layout.addWidget(self.summary_label)

        filters = QHBoxLayout()
        filters.setSpacing(4)
        self.rule_combo = QComboBox()
        self.rule_combo.addItem("All rules")
        self.rule_combo.currentTextChanged.connect(self._update_filter)
        self.layer_combo = QComboBox()
        self.layer_combo.addItem("All layers")
        self.layer_combo.currentTextChanged.connect(self._update_filter)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter...")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._update_filter)
        filters.addWidget(self.rule_combo, 1)
        filters.addWidget(self.layer_combo, 1)
        layout.addLayout(filters)
        filters2 = QHBoxLayout()
        filters2.setSpacing(4)
        filters2.addWidget(self.search_edit, 1)
        self.overlay_check = QCheckBox("Markers")
        self.overlay_check.setChecked(True)
        self.overlay_check.toggled.connect(self.overlaysToggled)
        filters2.addWidget(self.overlay_check)
        self.export_button = QPushButton("Export...")
        self.export_button.clicked.connect(self.exportRequested)
        filters2.addWidget(self.export_button)
        layout.addLayout(filters2)

        self.model = DrcTableModel(self)
        self.proxy = DrcFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self._stale = False
        self.table = QTableView(self)
        self.table.setAccessibleName("DRC violations")
        self.table.setAccessibleDescription("Filter, navigate, and waive design rule violations.")
        self.table.setModel(self.proxy)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 52)
        self.table.setColumnWidth(1, 46)
        self.table.setColumnWidth(2, 108)
        self.table.setColumnWidth(4, 220)
        self.table.setColumnWidth(5, 62)
        self.table.clicked.connect(self._activate_index)
        self.table.activated.connect(self._activate_index)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        layout.addWidget(self.table, 1)

    def _update_filter(self, *_args) -> None:
        self.proxy.set_text(self.search_edit.text())
        self.proxy.set_rule(self.rule_combo.currentText())
        self.proxy.set_layer(self.layer_combo.currentText())

    def set_violations(
        self,
        violations: list[Violation],
        stale: bool = False,
        statuses: list[str] | None = None,
        reasons: list[str] | None = None,
    ) -> None:
        self.model.set_violations(violations, statuses=statuses, reasons=reasons)
        current_rule = self.rule_combo.currentText()
        current_layer = self.layer_combo.currentText()
        rules = sorted({v.rule for v in violations})
        layers = sorted({v.layer for v in violations})
        self.rule_combo.blockSignals(True)
        self.rule_combo.clear()
        self.rule_combo.addItem("All rules")
        self.rule_combo.addItems(rules)
        if current_rule in rules:
            self.rule_combo.setCurrentText(current_rule)
        self.rule_combo.blockSignals(False)
        self.layer_combo.blockSignals(True)
        self.layer_combo.clear()
        self.layer_combo.addItem("All layers")
        self.layer_combo.addItems(layers)
        if current_layer in layers:
            self.layer_combo.setCurrentText(current_layer)
        self.layer_combo.blockSignals(False)
        self._update_filter()
        self._stale = bool(stale)
        self._refresh_summary()

    def clear(self, message: str = "No DRC run yet.") -> None:
        self.model.set_violations([])
        self.summary_label.setText(message)
        self.rule_combo.blockSignals(True)
        self.rule_combo.clear()
        self.rule_combo.addItem("All rules")
        self.rule_combo.blockSignals(False)
        self.layer_combo.blockSignals(True)
        self.layer_combo.clear()
        self.layer_combo.addItem("All layers")
        self.layer_combo.blockSignals(False)
        self._stale = False

    def _refresh_summary(self) -> None:
        count = self.model.rowCount()
        if count == 0:
            text = "No violations found."
        else:
            waived = self.model.waived_count()
            text = f"{count} violation(s) found"
            if waived:
                text += f" ({waived} waived)"
        if getattr(self, "_stale", False):
            text += " (stale: layout changed)"
        self.summary_label.setText(text)

    def filtered_rows(self) -> list[tuple[Violation, str, str]]:
        out: list[tuple[Violation, str, str]] = []
        for row in range(self.proxy.rowCount()):
            proxy_index = self.proxy.index(row, 0)
            source_row = self._source_row(proxy_index)
            violation = self.model.violation(source_row)
            if violation is not None:
                out.append((violation, self.model.status(source_row), self.model.reason(source_row)))
        return out

    def filtered_violations(self) -> list[Violation]:
        return [violation for violation, _, _ in self.filtered_rows()]

    def _source_row(self, proxy_index: QModelIndex) -> int:
        return self.proxy.mapToSource(proxy_index).row()

    def _activate_index(self, proxy_index: QModelIndex) -> None:
        if not proxy_index.isValid():
            return
        row = self._source_row(proxy_index)
        self.model.mark_visited(row)
        violation = self.model.violation(row)
        if violation is not None:
            self.violationActivated.emit(violation)

    def select_next(self) -> None:
        count = self.proxy.rowCount()
        if count == 0:
            return
        current = self.table.currentIndex().row()
        row = 0 if current < 0 else (current + 1) % count
        index = self.proxy.index(row, 0)
        self.table.setCurrentIndex(index)
        self.table.scrollTo(index)
        self._activate_index(index)

    def select_previous(self) -> None:
        count = self.proxy.rowCount()
        if count == 0:
            return
        current = self.table.currentIndex().row()
        row = count - 1 if current <= 0 else current - 1
        index = self.proxy.index(row, 0)
        self.table.setCurrentIndex(index)
        self.table.scrollTo(index)
        self._activate_index(index)

    def _apply_waiver(self, row: int, status: str, reason: str = "") -> None:
        violation = self.model.violation(row)
        if violation is None:
            return
        self.model.set_status(row, status, reason if status == "waived" else "")
        self.waiverUpdated.emit(violation, status, reason if status == "waived" else "")
        self._refresh_summary()

    def _context_menu(self, point) -> None:
        index = self.table.indexAt(point)
        if not index.isValid():
            return
        row = self._source_row(index)
        menu = QMenu(self)
        waive = menu.addAction("Mark waived...")
        reopen = menu.addAction("Reopen")
        focus = menu.addAction("Focus")
        chosen = menu.exec(self.table.viewport().mapToGlobal(point))
        if chosen == waive:
            reason, ok = QInputDialog.getText(self, "Waive violation", "Reason (optional):")
            if ok:
                self._apply_waiver(row, "waived", reason)
        elif chosen == reopen:
            self._apply_waiver(row, "open", "")
        elif chosen == focus:
            self._activate_index(index)


class NetlistModel(QAbstractTableModel):
    HEADERS = ("Device", "Type", "Nets", "Location", "Size")

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._netlist: Netlist | None = None
        self._devices: list[Transistor | Passive] = []

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._devices)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._devices)):
            return None
        device = self._devices[index.row()]
        if role == Qt.ItemDataRole.UserRole:
            return device
        if role == Qt.ItemDataRole.DisplayRole:
            col = index.column()
            if isinstance(device, Transistor):
                if col == 0:
                    return device.name
                if col == 1:
                    return device.kind
                if col == 2:
                    return f"G:{device.gate} S:{device.source} D:{device.drain} B:{device.bulk}"
                if col == 3:
                    return f"({device.x},{device.y})"
                if col == 4:
                    return f"W={device.width} L={device.length} λ"
            else:
                if col == 0:
                    return device.name
                if col == 1:
                    return device.kind
                if col == 2:
                    return device.net
                if col == 3:
                    return f"({device.x},{device.y})"
                if col == 4:
                    return device.raw_spec
        if role == Qt.ItemDataRole.ToolTipRole:
            if isinstance(device, Transistor):
                return (
                    f"{device.name} {device.kind}\nGate={device.gate} Source={device.source} "
                    f"Drain={device.drain} Bulk={device.bulk}\n"
                    f"W={device.channel_width_um:g} um L={device.channel_length_um:g} um"
                )
            return f"{device.name} {device.kind} {device.raw_spec} on {device.net}"
        return None

    def set_netlist(self, netlist: Netlist | None) -> None:
        self.beginResetModel()
        self._netlist = netlist
        if netlist is None:
            self._devices = []
        else:
            self._devices = [*netlist.transistors, *netlist.passives]
        self.endResetModel()

    def device(self, row: int):
        if 0 <= row < len(self._devices):
            return self._devices[row]
        return None


class NetlistPanel(QWidget):
    deviceActivated = Signal(object)
    netSelected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)
        self.tabs = QTabWidget(self)

        devices_page = QWidget(self)
        devices_layout = QVBoxLayout(devices_page)
        devices_layout.setContentsMargins(0, 0, 0, 0)
        devices_layout.setSpacing(4)
        net_row = QHBoxLayout()
        net_row.addWidget(QLabel("Net:"))
        self.net_combo = QComboBox()
        self.net_combo.addItem("All nets")
        self.net_combo.currentTextChanged.connect(self._net_changed)
        net_row.addWidget(self.net_combo, 1)
        devices_layout.addLayout(net_row)

        self.model = NetlistModel(self)
        self.table = QTableView(self)
        self.table.setAccessibleName("Netlist devices")
        self.table.setAccessibleDescription("Extracted transistors and passive components.")
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 58)
        self.table.setColumnWidth(1, 52)
        self.table.setColumnWidth(3, 78)
        self.table.setColumnWidth(4, 88)
        self.table.clicked.connect(self._activate_index)
        self.table.activated.connect(self._activate_index)
        devices_layout.addWidget(self.table, 1)
        self.tabs.addTab(devices_page, "Devices")

        self.spice_view = QPlainTextEdit()
        self.spice_view.setReadOnly(True)
        self.spice_view.setAccessibleName("Extracted SPICE netlist")
        self.tabs.addTab(self.spice_view, "SPICE")
        layout.addWidget(self.tabs, 1)
        self._lambda_um = 0.1

    def set_netlist(self, netlist: Netlist, spice_text: str, lambda_um: float = 0.1) -> None:
        self._lambda_um = lambda_um
        self.model.set_netlist(netlist)
        self.net_combo.blockSignals(True)
        self.net_combo.clear()
        self.net_combo.addItem("All nets")
        self.net_combo.addItems(sorted(netlist.nets))
        self.net_combo.blockSignals(False)
        self.spice_view.setPlainText(spice_text)

    def clear_netlist(self, message: str = "") -> None:
        self.model.set_netlist(None)
        self.net_combo.blockSignals(True)
        self.net_combo.clear()
        self.net_combo.addItem("All nets")
        self.net_combo.blockSignals(False)
        self.spice_view.setPlainText(message)

    def select_net(self, net: str) -> None:
        index = self.net_combo.findText(net)
        if index >= 0:
            self.net_combo.setCurrentIndex(index)

    def _net_changed(self, text: str) -> None:
        self.netSelected.emit("" if text == "All nets" else text)

    def _activate_index(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        device = self.model.device(index.row())
        if device is not None:
            self.deviceActivated.emit(device)

    def device_bbox(self, device) -> tuple[int, int, int, int]:
        if isinstance(device, Transistor):
            return device.x, device.y, device.w, device.h
        return device.x, device.y, 4, 4


class PropertiesPanel(QWidget):
    """Editable layer and geometry fields for the current selection."""

    applyRequested = Signal(str, int, int, int, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._updating = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)
        self.hint_label = QLabel("Select a rectangle to edit its properties.")
        self.hint_label.setWordWrap(True)
        layout.addWidget(self.hint_label)
        form = QFormLayout()
        self.layer_combo = QComboBox()
        self.layer_combo.addItems(list(PALETTE_ORDER))
        form.addRow("Layer:", self.layer_combo)
        self.x_spin = QSpinBox()
        self.y_spin = QSpinBox()
        self.w_spin = QSpinBox()
        self.h_spin = QSpinBox()
        for spin in (self.x_spin, self.y_spin, self.w_spin, self.h_spin):
            spin.setRange(-1_000_000, 1_000_000)
            spin.editingFinished.connect(self._emit_apply)
        self.w_spin.setRange(1, 1_000_000)
        self.h_spin.setRange(1, 1_000_000)
        form.addRow("X (lambda):", self.x_spin)
        form.addRow("Y (lambda):", self.y_spin)
        form.addRow("Width:", self.w_spin)
        form.addRow("Height:", self.h_spin)
        self.size_label = QLabel("")
        form.addRow("Physical:", self.size_label)
        self.layer_combo.currentTextChanged.connect(lambda _text: self._emit_apply())
        layout.addLayout(form)
        layout.addStretch(1)
        self.set_selection([], 0.1)

    def set_selection(self, rects: list, lambda_um: float) -> None:
        self._updating = True
        try:
            if not rects:
                self.hint_label.setText("Select a rectangle to edit its properties.")
                self.layer_combo.setEnabled(False)
                for spin in (self.x_spin, self.y_spin, self.w_spin, self.h_spin):
                    spin.setEnabled(False)
                    spin.setValue(0)
                self.size_label.setText("")
                return
            self.layer_combo.setEnabled(True)
            layers = {rect.layer for rect in rects}
            if len(layers) == 1:
                layer = next(iter(layers))
                index = self.layer_combo.findText(layer)
                if index >= 0:
                    self.layer_combo.setCurrentIndex(index)
            if len(rects) == 1:
                rect = rects[0]
                self.hint_label.setText(f"Editing one {rect.layer} rectangle")
                self.x_spin.setEnabled(True)
                self.y_spin.setEnabled(True)
                self.w_spin.setEnabled(True)
                self.h_spin.setEnabled(True)
                self.x_spin.setValue(rect.x)
                self.y_spin.setValue(rect.y)
                self.w_spin.setValue(rect.w)
                self.h_spin.setValue(rect.h)
                self.size_label.setText(
                    f"{rect.x * lambda_um:.3f}, {rect.y * lambda_um:.3f} um  |  "
                    f"{rect.w * lambda_um:.3f} x {rect.h * lambda_um:.3f} um"
                )
            else:
                self.hint_label.setText(f"{len(rects)} rectangles selected; layer change applies to all")
                for spin in (self.x_spin, self.y_spin, self.w_spin, self.h_spin):
                    spin.setEnabled(False)
                self.size_label.setText("")
        finally:
            self._updating = False

    def _emit_apply(self) -> None:
        if self._updating or not self.layer_combo.isEnabled():
            return
        self.applyRequested.emit(
            self.layer_combo.currentText(),
            int(self.x_spin.value()),
            int(self.y_spin.value()),
            int(self.w_spin.value()),
            int(self.h_spin.value()),
        )
