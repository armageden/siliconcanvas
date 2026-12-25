"""Main window and application actions."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEventLoop, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QActionGroup, QColor, QDesktopServices, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDockWidget,
    QFileDialog,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStyle,
    QTabWidget,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..cif import import_cif, save_cif
from ..drc import Violation
from ..extract import Netlist
from ..fileio import atomic_write_text
from ..gdsii import save_gds
from ..model import PALETTE_ORDER, UNKNOWN_LAYER, Layout, layer_info
from ..msk import dumps_msk, load_msk
from ..rules import Technology, rules_for_layout
from ..serialization import (
    netlist_from_wire,
    simulation_result_from_wire,
    simulation_result_to_wire,
    violations_from_wire,
)
from ..simulate import SimulationResult, export_spice
from .canvas import LayoutCanvas
from .commands import ResizeRectCommand, SetRectsLayerCommand
from .cross_section_view import CrossSectionWidget
from .dialogs import ShortcutsDialog, SimulationOptionsDialog, TextReportDialog, WelcomeDialog, _AcDialog
from .document import LayoutDocument
from .errors import get_logger, show_error
from .inspector import DrcPanel, NetlistPanel, PropertiesPanel, drc_report_json, drc_report_text
from .jobs_ui import JobRunner
from .navigator import NavigatorWidget
from .paths import examples_dir, log_file_path
from .recovery import AutosaveManager
from .settings import AppSettings
from .theme import app_icon_path, apply_theme
from .waveform import WaveformDialog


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


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.layout = Layout(name="untitled")
        self.tech = rules_for_layout()
        self.path: Path | None = None
        self.document = LayoutDocument(self.layout, self.tech, self)
        self.settings = AppSettings()
        self.autosave = AutosaveManager(self.document, self)
        self.violations: list[Violation] = []
        self.last_netlist: Netlist | None = None
        self.last_result: SimulationResult | None = None
        self.last_ac = None
        self._last_result_stale = False
        self.job_runner = JobRunner(self)
        self._active_job_id = ""
        self._active_job_kind = ""
        self._active_show_dialog = False
        self._active_layout_name = ""
        self._job_revision = 0
        self._job_done = True
        self._job_success = False
        self._wait_loop: QEventLoop | None = None
        self.setWindowTitle("SiliconCanvas")
        self.setMinimumSize(1000, 650)
        self.resize(1440, 900)
        self.setAcceptDrops(True)
        if app_icon_path().is_file():
            self.setWindowIcon(QIcon(str(app_icon_path())))
        self._build_ui()
        self.document.changed.connect(self._on_document_changed)
        self.document.dirty_changed.connect(self._on_dirty_changed)
        self.document.results_invalidated.connect(self._invalidate_results)
        self.job_runner.progress.connect(self._on_job_progress)
        self.job_runner.finished.connect(self._on_job_finished)
        self.job_runner.failed.connect(self._on_job_failed)
        self.job_runner.cancelled.connect(self._on_job_cancelled)
        self.job_runner.busy_changed.connect(self._on_job_busy)
        self.settings.restore_window(self)
        self._apply_loaded_settings()
        self.set_theme_mode(self.settings.theme_mode(), persist=False)
        self._rebuild_recent_menu()
        self.autosave.start()
        self._sync_actions()
        self._check_recovery()

    @property
    def dirty(self) -> bool:
        return self.document.dirty

    def _build_ui(self) -> None:
        self.canvas = LayoutCanvas(self.layout, self.tech, self, document=self.document)
        self.canvas.on_coords = self._on_coords
        self.canvas.on_selection = self._on_selection
        self.canvas.on_view_changed = self._view_changed
        self.canvas.on_status = self.statusBar().showMessage
        self.canvas.setAccessibleName("Layout canvas")
        self.canvas.setAccessibleDescription("Draw, select, move, and resize layout rectangles in lambda units.")
        self.canvas.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.canvas.customContextMenuRequested.connect(self._canvas_context_menu)
        self.setCentralWidget(self.canvas)

        self.coord_label = QLabel("x=0 y=0")
        self.status_layer_label = QLabel("Layer: ME")
        self.tool_label = QLabel("Tool: Select")
        self.zoom_label = QLabel("")
        for label in (self.coord_label, self.status_layer_label, self.tool_label, self.zoom_label):
            label.setObjectName("statusChip")
        self.statusBar().addPermanentWidget(self.coord_label)
        self.statusBar().addPermanentWidget(self.status_layer_label)
        self.statusBar().addPermanentWidget(self.tool_label)
        self.statusBar().addPermanentWidget(self.zoom_label)
        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedWidth(150)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setVisible(False)
        self.statusBar().addPermanentWidget(self.progress_bar)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setVisible(False)
        self.cancel_button.clicked.connect(self.cancel_job)
        self.statusBar().addPermanentWidget(self.cancel_button)
        self.statusBar().showMessage("Ready")

        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_dock()

    def _std_icon(self, name: str) -> QIcon:
        pixmap = getattr(QStyle.StandardPixmap, name, None)
        return self.style().standardIcon(pixmap) if pixmap is not None else QIcon()

    def _action(
        self, text: str, slot, shortcut: str | None = None, checkable: bool = False, icon: str | None = None
    ) -> QAction:
        action = QAction(text, self)
        action.setCheckable(checkable)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        if icon:
            action.setIcon(self._std_icon(icon))
        action.setToolTip(text.replace("&", ""))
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
        self.act_copy = self._action("&Copy", self.canvas.copy_selected, "Ctrl+C")
        self.act_cut = self._action("Cu&t", self.canvas.cut_selected, "Ctrl+X")
        self.act_paste = self._action("&Paste", self.canvas.paste, "Ctrl+V")
        self.act_duplicate = self._action("&Duplicate", self.canvas.duplicate_selected, "Ctrl+Shift+D")
        self.act_select_all = self._action("Select &All", self.canvas.select_all, "Ctrl+A")

        self.act_zoom_in = self._action("Zoom &In", lambda: self._zoom(1.25), "Ctrl+=")
        self.act_zoom_out = self._action("Zoom &Out", lambda: self._zoom(1 / 1.25), "Ctrl+-")
        self.act_fit = self._action("&Fit view", self.canvas.fit, "F")
        self.act_fit_selection = self._action("Fit &Selection", self.fit_selection, "Shift+F")
        self.act_zoom_reset = self._action("Zoom &100%", self.zoom_reset, "Ctrl+0")
        self.act_goto = self._action("&Go to Coordinate...", self.go_to_coordinate, "Ctrl+G")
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

        self.act_drc = self._action("Design Rule &Checker", lambda: self.run_drc(), "Ctrl+D")
        self.act_next_violation = self._action("&Next DRC Violation", self._next_violation, "F8")
        self.act_prev_violation = self._action("&Previous DRC Violation", self._prev_violation, "Shift+F8")
        self.act_export_drc = self._action("Export DRC &Report...", self.export_drc_report)
        self.act_extract = self._action("&Extract Netlist", lambda: self.run_extract(), "Ctrl+E")
        self.act_simulate = self._action(
            "Run &Simulation", lambda: self.run_simulate(True), "Ctrl+R", icon="SP_MediaPlay"
        )
        self.act_op = self._action("DC Operating &Point", self.show_operating_point)
        self.act_ac = self._action("&AC Analysis...", self.show_ac_analysis)
        self.act_measure = self._action("&Measure Waveforms", self.show_measurements)
        self.act_fft = self._action("&FFT Spectrum", self.show_fft)
        self.act_parasitics = self._action("Estimate &Parasitics", self.show_parasitics)
        self.act_export_spice = self._action("Export &SPICE Deck...", self.export_spice_dialog)
        self.act_cross_section = self._action(
            "Cross-&Section", self.toggle_cross_section, "Ctrl+Shift+X", checkable=True
        )
        self.act_verilog = self._action("Compile &Verilog...", self.compile_verilog_dialog)
        self.act_one_line = self._action("Compile &One Line...", self.compile_one_line_dialog)
        self.act_theme_system = self._action("Follow &System", lambda: self.set_theme_mode("system"), checkable=True)
        self.act_theme_light = self._action("&Light", lambda: self.set_theme_mode("light"), checkable=True)
        self.act_theme_dark = self._action("&Dark", lambda: self.set_theme_mode("dark"), checkable=True)
        self.theme_group = QActionGroup(self)
        self.theme_group.setExclusive(True)
        for action in (self.act_theme_system, self.act_theme_light, self.act_theme_dark):
            self.theme_group.addAction(action)
        self.act_welcome = self._action("&Welcome and Samples", self.show_welcome)
        self.act_shortcuts = self._action("&Keyboard Shortcuts", self.show_shortcuts, "F1")
        self.act_about = self._action("&About SiliconCanvas", self.show_about)
        self.act_cancel_job = self._action("Cancel Running &Job", self.cancel_job)
        self.act_cancel_job.setEnabled(False)

    def _build_menus(self) -> None:
        mb = self.menuBar()
        m_file = mb.addMenu("&File")
        for a in (
            self.act_new,
            self.act_open,
            self.act_save,
            self.act_save_as,
            self.act_export_cif,
            self.act_export_gds,
        ):
            m_file.addAction(a)
        self.recent_menu = m_file.addMenu("Open &Recent")
        m_file.addSeparator()
        m_file.addAction(self.act_rules)
        m_file.addSeparator()
        m_file.addAction(self.act_quit)

        m_edit = mb.addMenu("&Edit")
        for a in (self.act_undo, self.act_redo, self.act_delete):
            m_edit.addAction(a)
        m_edit.addSeparator()
        for a in (self.act_copy, self.act_cut, self.act_paste, self.act_duplicate, self.act_select_all):
            m_edit.addAction(a)

        m_view = mb.addMenu("&View")
        for a in (self.act_zoom_in, self.act_zoom_out, self.act_fit, self.act_fit_selection, self.act_zoom_reset):
            m_view.addAction(a)
        m_view.addSeparator()
        for a in (self.act_grid, self.act_cross_section, self.act_goto):
            m_view.addAction(a)
        m_theme = m_view.addMenu("&Theme")
        for a in (self.act_theme_system, self.act_theme_light, self.act_theme_dark):
            m_theme.addAction(a)

        m_tools = mb.addMenu("&Tools")
        for a in (self.act_drc, self.act_extract, self.act_simulate):
            m_tools.addAction(a)
        for a in (self.act_next_violation, self.act_prev_violation, self.act_export_drc):
            m_tools.addAction(a)
        m_tools.addSeparator()
        for a in (self.act_op, self.act_ac, self.act_measure, self.act_fft, self.act_parasitics):
            m_tools.addAction(a)
        m_tools.addSeparator()
        for a in (self.act_export_spice, self.act_verilog, self.act_one_line):
            m_tools.addAction(a)
        m_tools.addSeparator()
        m_tools.addAction(self.act_cancel_job)

        m_help = mb.addMenu("&Help")
        m_help.addAction(self.act_welcome)
        m_help.addAction(self.act_shortcuts)
        m_help.addSeparator()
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

        self.drc_panel = DrcPanel(self)
        self.drc_panel.violationActivated.connect(self._focus_violation)
        self.drc_panel.exportRequested.connect(self.export_drc_report)
        self.drc_panel.overlaysToggled.connect(self._set_overlays_visible)
        tabs.addTab(self.drc_panel, "DRC")
        self.drc_summary = self.drc_panel.summary_label

        self.netlist_panel = NetlistPanel(self)
        self.netlist_panel.deviceActivated.connect(self._device_activated)
        self.netlist_panel.netSelected.connect(self._net_selected)
        tabs.addTab(self.netlist_panel, "Netlist")
        self.netlist_view = self.netlist_panel.spice_view
        self.properties_panel = PropertiesPanel(self)
        self.properties_panel.applyRequested.connect(self._apply_properties)
        tabs.addTab(self.properties_panel, "Properties")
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
        self.act_undo.setEnabled(self.document.undo_stack.canUndo())
        self.act_redo.setEnabled(self.document.undo_stack.canRedo())
        self.status_layer_label.setText(f"Layer: {self.canvas.active_layer}")
        self._update_info()

    def _filter_layers(self, text: str) -> None:
        needle = text.strip().casefold()
        for i in range(self.layers_tree.topLevelItemCount()):
            item = self.layers_tree.topLevelItem(i)
            code = item.data(0, Qt.ItemDataRole.UserRole) or ""
            name = layer_info(code).name
            item.setHidden(bool(needle) and needle not in f"{code} {name}".casefold())

    def _layer_selection_changed(
        self, current: QTreeWidgetItem | None, previous: QTreeWidgetItem | None = None
    ) -> None:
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
            else:
                self.canvas.locked_layers.discard(code)
        self.canvas.update()
        if hasattr(self, "navigator"):
            self.navigator.update()

    def _view_changed(self) -> None:
        if hasattr(self, "navigator"):
            self.navigator.update()
        if hasattr(self, "zoom_label"):
            self.zoom_label.setText(f"zoom {self.canvas.zoom:.1f}x")

    def _set_tool(self, tool: str) -> None:
        self.canvas.set_tool(tool)
        mapping = {"select": self.act_select, "draw": self.act_draw, "ruler": self.act_ruler}
        mapping.get(tool, self.act_select).setChecked(True)
        names = {"select": "Select", "draw": "Draw rectangle", "ruler": "Ruler"}
        self.tool_label.setText(f"Tool: {names.get(tool, tool)}")

    def fit_selection(self) -> None:
        selected = self.canvas.selected_rects()
        if not selected:
            self.canvas.fit()
            return
        x0 = min(rect.x for rect in selected)
        y0 = min(rect.y for rect in selected)
        x1 = max(rect.x2 for rect in selected)
        y1 = max(rect.y2 for rect in selected)
        self.canvas.focus_bounds(x0, y0, x1 - x0, y1 - y0, margin=max(2.0, max(x1 - x0, y1 - y0) * 0.2))

    def zoom_reset(self) -> None:
        if self.canvas.zoom <= 0:
            return
        self._zoom(8.0 / self.canvas.zoom)

    def go_to_coordinate(self) -> None:
        text, ok = QInputDialog.getText(self, "Go to coordinate", "Enter x,y in lambda units:", text="0,0")
        if not ok or not text.strip():
            return
        parts = text.replace(",", " ").split()
        if len(parts) != 2:
            self.statusBar().showMessage("Enter two integers, for example 40,60")
            return
        try:
            x, y = int(float(parts[0])), int(float(parts[1]))
        except ValueError:
            self.statusBar().showMessage("Enter two integers, for example 40,60")
            return
        self.canvas.center_on(x, y)
        self.statusBar().showMessage(f"Centered on ({x},{y}) lambda")

    def _welcome_samples(self) -> list[tuple[str, str]]:
        directory = examples_dir()
        if directory is None:
            return []
        samples: list[tuple[str, str]] = []
        for name, label in (
            ("Inverter.MSK", "Inverter (DRC-clean, simulates)"),
            ("NAND2.MSK", "NAND2 cell"),
            ("DRC-Violations.MSK", "DRC violations demo"),
        ):
            path = directory / name
            if path.is_file():
                samples.append((label, str(path)))
        return samples

    def show_welcome(self) -> None:
        dialog = WelcomeDialog(self._welcome_samples(), self)
        dialog.actionRequested.connect(self._handle_welcome_action)
        dialog.show()
        self._welcome_dialog = dialog
        self.settings.set_welcome_seen()

    def _handle_welcome_action(self, action: str) -> None:
        if action == "new":
            self.new_layout()
        elif action == "open":
            self.open_dialog()
        elif action == "tutorial":
            directory = examples_dir()
            tutorial = directory / "README.md" if directory else None
            if tutorial is not None and tutorial.is_file():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(tutorial)))
            else:
                self.statusBar().showMessage("Tutorial: see examples/README.md or the documentation site")
        elif action.startswith("sample:"):
            path = action.split(":", 1)[1]
            if self.maybe_save_changes():
                self.open_path(path)

    def show_shortcuts(self) -> None:
        rows: list[tuple[str, str]] = []
        seen: set[str] = set()
        for action in self.findChildren(QAction):
            shortcut = action.shortcut().toString()
            text = action.text().replace("&", "").strip()
            if not shortcut or not text or shortcut in seen:
                continue
            seen.add(shortcut)
            rows.append((text, shortcut))
        rows.sort(key=lambda item: item[0].casefold())
        dialog = ShortcutsDialog(rows, self)
        dialog.show()
        self._shortcuts_dialog = dialog

    def set_theme_mode(self, mode: str, persist: bool = True) -> None:
        mode = mode if mode in ("system", "light", "dark") else "system"
        if persist:
            self.settings.set_theme_mode(mode)
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, mode)
        mapping = {"system": self.act_theme_system, "light": self.act_theme_light, "dark": self.act_theme_dark}
        mapping[mode].setChecked(True)
        self.canvas.update()
        if hasattr(self, "navigator"):
            self.navigator.update()
        if hasattr(self, "_waveform_dialog") and hasattr(self._waveform_dialog, "plot"):
            from .theme import current_theme

            self._waveform_dialog.plot.setBackground(current_theme().surface)

    def _apply_properties(self, layer: str, x: int, y: int, w: int, h: int) -> None:
        selected = self.canvas.selected_rects()
        if not selected:
            return
        locked = sorted({rect.layer for rect in selected if rect.layer in self.canvas.locked_layers})
        if locked:
            self.statusBar().showMessage(f"Layer {', '.join(locked)} is locked; unlock it before editing.")
            return
        layer = layer.upper()
        if len(selected) != 1:
            layers = [rect.layer for rect in selected]
            if any(item != layer for item in layers):
                command = SetRectsLayerCommand(self.layout, selected, layers, layer)
                if self.document is not None:
                    self.document.apply(command)
                else:
                    command.redo()
            self.properties_panel.set_selection(self.canvas.selected_rects(), self.tech.lambda_um)
            return
        rect = selected[0]
        old_geometry = (rect.x, rect.y, rect.w, rect.h)
        new_geometry = (int(x), int(y), max(1, int(w)), max(1, int(h)))
        old_layer = rect.layer
        geometry_changed = new_geometry != old_geometry
        layer_changed = layer != old_layer
        if not geometry_changed and not layer_changed:
            return
        if self.document is not None:
            self.document.begin_macro("Edit properties")
            try:
                if geometry_changed:
                    self.document.apply(ResizeRectCommand(self.layout, rect, old_geometry, new_geometry))
                if layer_changed:
                    self.document.apply(SetRectsLayerCommand(self.layout, [rect], [old_layer], layer))
            finally:
                self.document.end_macro()
        else:
            if geometry_changed:
                rect.x, rect.y, rect.w, rect.h = new_geometry
            if layer_changed:
                rect.layer = layer
        self.properties_panel.set_selection(self.canvas.selected_rects(), self.tech.lambda_um)

    def _canvas_context_menu(self, pos) -> None:
        wx, wy = self.canvas.screen_to_world(pos.x(), pos.y())
        hit = self.canvas._hit_test(wx, wy)
        if hit is not None and not self.canvas.is_selected(hit):
            self.canvas.set_selected([hit])
        menu = QMenu(self)
        copy_action = menu.addAction("Copy")
        cut_action = menu.addAction("Cut")
        paste_action = menu.addAction("Paste")
        duplicate_action = menu.addAction("Duplicate")
        delete_action = menu.addAction("Delete")
        menu.addSeparator()
        properties_action = menu.addAction("Properties")
        chosen = menu.exec(self.canvas.mapToGlobal(pos))
        if chosen == copy_action:
            self.canvas.copy_selected()
        elif chosen == cut_action:
            self.canvas.cut_selected()
        elif chosen == paste_action:
            self.canvas.paste()
        elif chosen == duplicate_action:
            self.canvas.duplicate_selected()
        elif chosen == delete_action:
            self.canvas.delete_selected()
        elif chosen == properties_action:
            self.inspector_tabs.setCurrentWidget(self.properties_panel)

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
        selected = self.canvas.selected_rects()
        n = len(selected)
        if n == 0:
            self.statusBar().showMessage("Ready")
        elif n == 1:
            r = selected[0]
            self.statusBar().showMessage(f"Selected {r.layer} ({r.x},{r.y},{r.w},{r.h})")
        else:
            self.statusBar().showMessage(f"{n} rectangles selected")
        if hasattr(self, "properties_panel"):
            self.properties_panel.set_selection(selected, self.tech.lambda_um)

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
            "Keys: R draw, Esc select, F fit, G grid, Del delete, mouse wheel zoom",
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

    def _apply_loaded_settings(self) -> None:
        visible, locked, active = self.settings.layer_state()
        if visible is not None:
            self.canvas.visible_layers = {code for code in visible if code in PALETTE_ORDER}
        if locked is not None:
            self.canvas.locked_layers = set(locked)
        if active:
            self.canvas.set_layer(active)
        self._sync_layer_tree()
        self._refresh_layer_palette()

    def _sync_layer_tree(self) -> None:
        if not hasattr(self, "layers_tree"):
            return
        self.layers_tree.blockSignals(True)
        for index in range(self.layers_tree.topLevelItemCount()):
            item = self.layers_tree.topLevelItem(index)
            code = item.data(0, Qt.ItemDataRole.UserRole)
            if not code:
                continue
            item.setCheckState(
                1, Qt.CheckState.Checked if code in self.canvas.visible_layers else Qt.CheckState.Unchecked
            )
            item.setCheckState(
                2, Qt.CheckState.Checked if code in self.canvas.locked_layers else Qt.CheckState.Unchecked
            )
            if code == self.canvas.active_layer:
                self.layers_tree.setCurrentItem(item)
        self.layers_tree.blockSignals(False)

    def _refresh_layer_palette(self) -> None:
        if not hasattr(self, "layers_tree"):
            return
        existing = {
            self.layers_tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole)
            for i in range(self.layers_tree.topLevelItemCount())
        }
        unknown = sorted({rect.layer for rect in self.layout.rects if rect.layer not in existing})
        if not unknown:
            return
        self.layers_tree.blockSignals(True)
        for code in unknown:
            info = layer_info(code) if code != "??" else UNKNOWN_LAYER
            pix = QPixmap(18, 18)
            pix.fill(QColor(info.color))
            label = f"{code}   {info.name}" if info.name != "Unknown" else f"{code}   Other"
            item = QTreeWidgetItem([label, "", ""])
            item.setIcon(0, QIcon(pix))
            item.setData(0, Qt.ItemDataRole.UserRole, code)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsSelectable)
            item.setToolTip(0, "Layer not defined in the palette; visibility and lock still work")
            item.setToolTip(1, "Show or hide this layer")
            item.setToolTip(2, "Lock this layer against editing")
            self.canvas.visible_layers.add(code)
            item.setCheckState(1, Qt.CheckState.Checked)
            item.setCheckState(
                2, Qt.CheckState.Checked if code in self.canvas.locked_layers else Qt.CheckState.Unchecked
            )
            self.layers_tree.addTopLevelItem(item)
        self.layers_tree.blockSignals(False)
        self._filter_layers(self.layer_filter.text())

    def _rebuild_recent_menu(self) -> None:
        if not hasattr(self, "recent_menu"):
            return
        self.recent_menu.clear()
        files = self.settings.recent_files()
        if not files:
            action = self.recent_menu.addAction("No recent files")
            action.setEnabled(False)
            return
        for file_path in files:
            action = self.recent_menu.addAction(file_path)
            action.triggered.connect(lambda checked=False, p=file_path: self._open_recent(p))
        self.recent_menu.addSeparator()
        clear = self.recent_menu.addAction("Clear Recent")
        clear.triggered.connect(self._clear_recent)

    def _open_recent(self, path: str) -> None:
        if self.maybe_save_changes():
            self.open_path(path)

    def _clear_recent(self) -> None:
        self.settings.clear_recent_files()
        self._rebuild_recent_menu()

    def _check_recovery(self) -> None:
        meta = self.autosave.pending()
        if not meta:
            return
        name = meta.get("layout_name") or "unsaved layout"
        saved_at = meta.get("saved_at", "")
        reply = QMessageBox.question(
            self,
            "Recover layout",
            f"An autosaved layout '{name}' from {saved_at} was found. Restore it?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.restore_recovery()
        else:
            self.autosave.clear()

    def restore_recovery(self) -> bool:
        layout, original = self.autosave.load_snapshot()
        if layout is None:
            return False
        self.path = original
        self.tech = rules_for_layout(original, None) if original else rules_for_layout()
        self.layout = layout
        self._replace_layout(layout, dirty=True)
        self.autosave.clear()
        self.statusBar().showMessage("Recovered autosaved layout")
        return True

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self.maybe_save_changes():
            event.ignore()
            return
        self.job_runner.shutdown()
        self.settings.save_window(self)
        self.settings.save_layer_state(
            self.canvas.visible_layers,
            self.canvas.locked_layers,
            self.canvas.active_layer,
        )
        self.autosave.stop()
        if not self.dirty:
            self.autosave.clear()
        event.accept()

    def _on_document_changed(self) -> None:
        self.canvas.update()
        self._refresh_layer_palette()
        if hasattr(self, "properties_panel"):
            self.properties_panel.set_selection(self.canvas.selected_rects(), self.tech.lambda_um)
        self._title()
        self._sync_actions()
        if hasattr(self, "cross_section") and self.cross_section_dock.isVisible():
            self.cross_section.set_layout(self.layout, self.tech)

    def _on_dirty_changed(self, _dirty: bool) -> None:
        self._title()
        self._sync_actions()

    def _invalidate_results(self) -> None:
        self.violations = []
        self.last_netlist = None
        self.last_result = None
        self.last_ac = None
        self._last_result_stale = False
        if hasattr(self, "drc_panel"):
            self.drc_panel.clear("Layout changed. Run DRC again.")
        if hasattr(self, "netlist_panel"):
            self.netlist_panel.clear_netlist("Layout changed. Extract the netlist again.")
        self.canvas.overlays.clear()
        self.canvas.clear_net_highlight()
        self.canvas.update()

    def _replace_layout(self, layout: Layout, keep_view: bool = False, dirty: bool = False) -> None:
        self.layout = layout
        self.canvas.set_layout(layout, self.tech, keep_view=keep_view)
        self.document.replace_layout(layout, self.tech, path=self.path, dirty=dirty)
        self.violations = []
        if hasattr(self, "drc_panel"):
            self.drc_panel.clear("No DRC run yet.")
            self.netlist_panel.clear_netlist()
        self.canvas.overlays.clear()
        self.canvas.clear_net_highlight()
        self.inspector_tabs.setCurrentIndex(0)
        if hasattr(self, "cross_section"):
            self.cross_section.set_layout(layout, self.tech)
        self._title()
        self._sync_actions()

    def undo(self) -> None:
        self.document.undo()

    def redo(self) -> None:
        self.document.redo()

    def _ask_save_changes(self) -> QMessageBox.StandardButton:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Unsaved changes")
        name = self.path.name if self.path else self.layout.name
        box.setText(f"Save changes to {name} before continuing?")
        box.setStandardButtons(
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel
        )
        box.setDefaultButton(QMessageBox.StandardButton.Save)
        box.exec()
        return box.standardButton(box.clickedButton())

    def maybe_save_changes(self) -> bool:
        if not self.dirty:
            return True
        clicked = self._ask_save_changes()
        if clicked == QMessageBox.StandardButton.Save:
            return self.save_file()
        if clicked == QMessageBox.StandardButton.Discard:
            self.autosave.clear()
            return True
        return False

    def _maybe_discard(self) -> bool:
        return self.maybe_save_changes()

    def new_layout(self) -> None:
        if not self.maybe_save_changes():
            return
        self.path = None
        self.layout = Layout(name="untitled")
        self.tech = rules_for_layout()
        self.autosave.clear()
        self._replace_layout(self.layout, dirty=False)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        urls = event.mimeData().urls() if event.mimeData().hasUrls() else []
        if any(Path(url.toLocalFile()).suffix.lower() in (".msk", ".cif") for url in urls):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        for url in event.mimeData().urls():
            path = Path(url.toLocalFile())
            if path.suffix.lower() in (".msk", ".cif") and path.is_file():
                if self.maybe_save_changes():
                    self.open_path(path)
                    event.acceptProposedAction()
                return

    def open_dialog(self) -> None:
        if not self.maybe_save_changes():
            return
        start = self.settings.last_directory() or str(self.path.parent if self.path else Path.cwd())
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open layout",
            start,
            "SiliconCanvas layouts (*.MSK *.msk *.CIF *.cif);;All files (*)",
        )
        if path:
            self.open_path(path)

    def open_path(self, path: str | Path) -> bool:
        path = Path(path)
        try:
            if path.suffix.lower() == ".cif":
                tech = rules_for_layout(path)
                layout = import_cif(path.read_bytes(), tech, name=path.stem)
                layout.path = path
            else:
                layout = load_msk(path)
                tech = rules_for_layout(path)
        except (OSError, ValueError, RuntimeError) as exc:
            show_error(self, "Open layout", exc, f"Failed to open {path}")
            return False
        self.path = path
        self.tech = tech
        self.layout = layout
        self.netlist_panel.clear_netlist()
        self._replace_layout(layout, dirty=False)
        self.settings.add_recent_file(path)
        self.settings.set_last_directory(path.parent)
        self._rebuild_recent_menu()
        self.autosave.clear()
        return True

    def save_file(self) -> bool:
        if self.path is None or self.path.suffix.lower() == ".cif":
            return self.save_as()
        return self._write_msk(self.path)

    def save_as(self) -> bool:
        start = self.settings.last_directory()
        default = (
            str(self.path)
            if self.path
            else str(Path(start) / f"{self.layout.name}.MSK")
            if start
            else f"{self.layout.name}.MSK"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Save layout", default, "SiliconCanvas layout (*.MSK *.msk);;All files (*)"
        )
        if not path:
            return False
        p = Path(path)
        if p.suffix == "":
            p = p.with_suffix(".MSK")
        return self._write_msk(p)

    def _write_msk(self, path: Path) -> bool:
        old = (
            self.layout.version,
            self.layout.fig_path,
            self.layout.ffig_path,
            self.layout.path,
            self.layout.name,
        )
        try:
            self.layout.version = datetime.now().strftime("%d/%m/%y %H:%M:%S")
            self.layout.fig_path = str(path)
            self.layout.ffig_path = str(path)
            self.layout.path = path
            self.layout.name = path.stem
            text = dumps_msk(self.layout, path)
            atomic_write_text(path, text)
        except OSError as exc:
            (
                self.layout.version,
                self.layout.fig_path,
                self.layout.ffig_path,
                self.layout.path,
                self.layout.name,
            ) = old
            show_error(self, "Save layout", exc, f"Could not save {path}")
            return False
        self.path = path
        self.document.set_path(path)
        self.document.mark_clean()
        self.settings.add_recent_file(path)
        self.settings.set_last_directory(path.parent)
        self._rebuild_recent_menu()
        self.autosave.clear()
        self._title()
        self.statusBar().showMessage(f"Saved {path}")
        return True

    def export_cif(self) -> None:
        default = str(self.path.with_suffix(".cif")) if self.path else f"{self.layout.name}.cif"
        path, _ = QFileDialog.getSaveFileName(self, "Export CIF", default, "CIF files (*.cif);;All files (*)")
        if path:
            p = Path(path)
            if p.suffix == "":
                p = p.with_suffix(".cif")
            try:
                save_cif(self.layout, self.tech, p)
            except (OSError, ValueError, RuntimeError) as exc:
                show_error(self, "Export CIF", exc, f"Could not export {p}")
                return
            self.statusBar().showMessage(f"Exported {p}")

    def export_gds(self) -> None:
        default = str(self.path.with_suffix(".gds")) if self.path else f"{self.layout.name}.gds"
        path, _ = QFileDialog.getSaveFileName(self, "Export GDSII", default, "GDSII stream (*.gds);;All files (*)")
        if path:
            p = Path(path)
            if p.suffix == "":
                p = p.with_suffix(".gds")
            try:
                save_gds(self.layout, self.tech, p)
            except (OSError, ValueError, RuntimeError) as exc:
                show_error(self, "Export GDSII", exc, f"Could not export {p}")
                return
            self.statusBar().showMessage(f"Exported GDSII {p}")

    def load_rules_dialog(self) -> None:
        start = self.settings.last_directory("files/last_rules_dir") or str(Path.cwd())
        path, _ = QFileDialog.getOpenFileName(self, "Load rule file", start, "Rule files (*.rul *.RUL);;All files (*)")
        if path:
            try:
                tech = rules_for_layout(None, path)
            except (OSError, ValueError, RuntimeError) as exc:
                show_error(self, "Load rule file", exc, f"Could not load {path}")
                return
            self.set_technology(tech)
            self.settings.set_last_directory(Path(path).parent, "files/last_rules_dir")
            self.statusBar().showMessage(f"Loaded technology: {self.tech.name}")

    def set_technology(self, tech: Technology) -> None:
        self.tech = tech
        self.canvas.tech = tech
        self.document.set_technology(tech)
        if hasattr(self, "cross_section"):
            self.cross_section.set_layout(self.layout, tech)
        self._update_info()
        self.canvas.update()

    def _focus_violation(self, violation: Violation) -> None:
        margin = max(2.0, max(violation.w, violation.h) * 0.75)
        self.canvas.focus_bounds(violation.x, violation.y, violation.w, violation.h, margin=margin)

    def _next_violation(self) -> None:
        self.drc_panel.select_next()

    def _prev_violation(self) -> None:
        self.drc_panel.select_previous()

    def _set_overlays_visible(self, visible: bool) -> None:
        self.canvas.show_overlays = bool(visible)
        self.canvas.update()

    def _device_activated(self, device) -> None:
        x, y, w, h = self.netlist_panel.device_bbox(device)
        margin = max(4.0, max(w, h) * 0.75)
        self.canvas.focus_bounds(x, y, w, h, margin=margin)
        self.statusBar().showMessage(f"Focused device {device.name}")

    def _net_selected(self, net: str) -> None:
        if not net or self.last_netlist is None:
            self.canvas.clear_net_highlight()
            return
        self.canvas.set_net_highlight(net, self.last_netlist)
        self.statusBar().showMessage(f"Showing net {net} ({len(self.canvas.highlight_label_indices)} label(s))")

    def export_drc_report(self) -> None:
        if self.drc_panel.model.rowCount() == 0:
            return
        default = str((self.path.with_suffix(".drc.json")) if self.path else Path.cwd() / "drc-report.json")
        path, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Export DRC report",
            default,
            "JSON (*.json);;Text (*.txt)",
        )
        if not path:
            return
        target = Path(path)
        as_json = target.suffix.lower() == ".json" or "json" in selected_filter.lower()
        violations = self.drc_panel.filtered_violations()
        try:
            text = drc_report_json(violations) if as_json else drc_report_text(violations)
            atomic_write_text(target, text)
        except OSError as exc:
            show_error(self, "Export DRC report", exc, f"Could not export {target}")
            return
        self.statusBar().showMessage(f"Exported DRC report: {target}")

    def _rules_snapshot(self) -> str | None:
        if self.tech.raw_text:
            return self.tech.raw_text
        if self.tech.path and self.tech.path.is_file():
            try:
                return self.tech.path.read_text(encoding="latin-1")
            except OSError:
                return None
        return None

    def _submit_job(self, kind: str, options: dict | None = None, show_dialog: bool = False) -> str:
        if self.job_runner.is_running:
            self.statusBar().showMessage("A background job is already running; wait or cancel it first.")
            return ""
        layout_text = dumps_msk(self.layout, self.path)
        job_id = self.job_runner.run(kind, options or {}, layout_text, self._rules_snapshot())
        if not job_id:
            self.statusBar().showMessage("Could not start background job.")
            return ""
        self._active_job_id = job_id
        self._active_job_kind = kind
        self._active_show_dialog = show_dialog
        self._active_layout_name = self.layout.name
        self._job_revision = self.document.revision
        self._job_done = False
        self._job_success = False
        labels = {
            "drc": "DRC",
            "extract": "Extraction",
            "simulate": "Simulation",
            "op": "DC operating point",
            "ac": "AC analysis",
            "measure": "Measurements",
            "fft": "FFT",
            "parasitics": "Parasitics",
        }
        self.statusBar().showMessage(f"Running {labels.get(kind, kind)}...")
        return job_id

    def cancel_job(self) -> None:
        if self.job_runner.is_running:
            self.statusBar().showMessage("Cancelling background job...")
            self.job_runner.cancel()

    def wait_for_job(self, timeout_ms: int = 60_000) -> bool:
        if self._job_done:
            return self._job_success
        loop = QEventLoop(self)
        self._wait_loop = loop
        QTimer.singleShot(timeout_ms, loop.quit)
        loop.exec()
        self._wait_loop = None
        if not self._job_done and self.job_runner.is_running:
            self.cancel_job()
        return self._job_success

    def _finish_wait_loop(self) -> None:
        if self._wait_loop is not None:
            self._wait_loop.quit()

    def _on_job_busy(self, busy: bool) -> None:
        self.progress_bar.setVisible(busy)
        self.cancel_button.setVisible(busy)
        if hasattr(self, "act_cancel_job"):
            self.act_cancel_job.setEnabled(busy)
        if not busy:
            self.progress_bar.setRange(0, 1)
            self.progress_bar.setValue(0)

    def _on_job_progress(self, job_id: str, _kind: str, done: int, total: int, message: str) -> None:
        if job_id != self._active_job_id:
            return
        if total > 0:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(min(done, total))
            if message:
                self.statusBar().showMessage(f"{message} {done}/{total}")
        else:
            self.progress_bar.setRange(0, 0)
            if message:
                self.statusBar().showMessage(f"{message}...")

    def _on_job_finished(self, job_id: str, kind: str, data: dict) -> None:
        if job_id != self._active_job_id:
            return
        stale = self.document.revision != self._job_revision
        self._job_success = True
        self._job_done = True
        try:
            self._handle_job_result(kind, data, stale)
        except Exception as exc:
            self._job_success = False
            show_error(self, f"{kind.title()} result", exc, f"Could not display {kind} result")
        finally:
            self._finish_wait_loop()
            self._sync_actions()

    def _handle_job_result(self, kind: str, data: dict, stale: bool) -> None:
        suffix = " (stale: layout changed)" if stale else ""
        if kind == "drc":
            self.violations = violations_from_wire(data)
            self.canvas.overlays = [(v.x, v.y, v.w, v.h, v.rule) for v in self.violations]
            self.drc_panel.overlay_check.setChecked(True)
            self.canvas.show_overlays = True
            self.drc_panel.set_violations(self.violations, stale=stale)
            self.inspector_tabs.setCurrentIndex(1)
            self.canvas.update()
            self.statusBar().showMessage(f"DRC: {len(self.violations)} violation(s){suffix}")
        elif kind == "extract":
            self.last_netlist = netlist_from_wire(data, self.tech.lambda_um)
            self.netlist_panel.set_netlist(self.last_netlist, _spice_text(self.last_netlist), self.tech.lambda_um)
            self.inspector_tabs.setCurrentIndex(2)
            self.statusBar().showMessage(
                f"Extracted {len(self.last_netlist.transistors)} transistor(s), "
                f"{len(self.last_netlist.nets)} net(s){suffix}"
            )
        elif kind == "simulate":
            result = simulation_result_from_wire(data)
            self.last_result = result
            self._last_result_stale = stale
            self.statusBar().showMessage(
                f"Simulation: {len(result.time_ns) - 1} steps, converged={result.converged}, "
                f"warnings={len(result.warnings)}{suffix}"
            )
            if self._active_show_dialog:
                dlg = WaveformDialog(result, self, layout_name=self._active_layout_name, stale=stale)
                dlg.show()
                self._waveform_dialog = dlg
        elif kind == "op":
            self._render_operating_point(data, suffix)
            self.statusBar().showMessage(f"DC operating point complete{suffix}")
        elif kind == "ac":
            self.last_ac = data
            self._render_ac(data, suffix)
            self.statusBar().showMessage(f"AC analysis complete{suffix}")
        elif kind == "measure":
            self.last_result = simulation_result_from_wire(data["simulation"])
            self._last_result_stale = stale
            self._render_measurements(data.get("signals", {}), bool(data.get("converged", True)), suffix)
            self.statusBar().showMessage(f"Measurements complete{suffix}")
        elif kind == "fft":
            self.last_result = simulation_result_from_wire(data["simulation"])
            self._last_result_stale = stale
            self._render_fft(data.get("signals", {}), bool(data.get("converged", True)), suffix)
            self.statusBar().showMessage(f"FFT complete{suffix}")
        elif kind == "parasitics":
            self._render_parasitics(data, suffix)
            self.statusBar().showMessage(f"Parasitics complete{suffix}")

    def _on_job_failed(self, job_id: str, kind: str, message: str, details: str) -> None:
        if job_id != self._active_job_id:
            return
        self._job_success = False
        self._job_done = True
        label = {
            "drc": "DRC",
            "extract": "Extraction",
            "simulate": "Simulation",
            "op": "DC operating point",
            "ac": "AC analysis",
            "measure": "Measurements",
            "fft": "FFT",
            "parasitics": "Parasitics",
        }.get(kind, kind)
        get_logger().error("Background %s failed: %s\n%s", kind, message, details)
        show_error(self, f"{label} failed", RuntimeError(message), f"{label} failed")
        self.statusBar().showMessage(f"{label} failed")
        self._finish_wait_loop()

    def _on_job_cancelled(self, job_id: str, _kind: str) -> None:
        if job_id != self._active_job_id:
            return
        self._job_success = False
        self._job_done = True
        self.statusBar().showMessage("Background job cancelled")
        self._finish_wait_loop()

    def run_drc(self, wait: bool = False) -> list[Violation] | None:
        if not self._submit_job("drc"):
            return [] if wait else None
        if wait:
            self.wait_for_job()
            return list(self.violations)
        return None

    def run_extract(self, wait: bool = False) -> Netlist | None:
        if not self._submit_job("extract"):
            return None
        if wait:
            self.wait_for_job()
            return self.last_netlist
        return None

    def run_simulate(
        self,
        interactive: bool = True,
        show_dialog: bool = True,
        wait: bool = False,
    ) -> SimulationResult | None:
        if not self.layout.rects:
            if interactive:
                QMessageBox.information(self, "Simulation", "The layout is empty.")
            return None
        options = self.settings.simulation_options()
        if interactive:
            dlg = SimulationOptionsDialog(self.layout, self.tech, options, self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return None
            options = dlg.options
            self.settings.save_simulation_options(options)
        if not self._submit_job("simulate", options, show_dialog=show_dialog):
            return None
        if wait:
            self.wait_for_job()
            return self.last_result
        return None

    def compile_verilog_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Verilog netlist", str(Path.cwd()), "Verilog text (*.txt *.v);;All files (*)"
        )
        if not path:
            return
        try:
            self.compile_verilog_file(Path(path))
        except Exception as exc:
            show_error(self, "Verilog compiler", exc, f"Could not compile {path}")

    def compile_verilog_file(self, path: Path, out: Path | None = None) -> Layout:
        from ..verilog import compile_verilog, parse_verilog

        module, errors = parse_verilog(path.read_text(encoding="latin-1"))
        if errors:
            raise ValueError("; ".join(errors[:3]))
        layout = compile_verilog(module, self.tech)
        layout.name = path.stem
        self.path = out
        self.layout = layout
        self._replace_layout(layout, dirty=out is None)
        if out is not None:
            self._write_msk(out)
        return layout

    def compile_one_line_dialog(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        from ..verilog import compile_boolean

        text, ok = QInputDialog.getText(self, "Compile one line", "Equation (for example inv=/in or nand2=/(a.b)):")
        if not ok or not text.strip():
            return
        try:
            layout = compile_boolean(text.strip(), self.tech)
        except Exception as exc:
            show_error(self, "Cell compiler", exc, "Could not compile the equation")
            return
        layout.name = "compiled"
        self.path = None
        self.layout = layout
        self._replace_layout(layout, dirty=True)

    # ------------------------------------------------------------------
    # Analysis helpers
    # ------------------------------------------------------------------
    def _require_layout(self) -> bool:
        if not self.layout.rects:
            QMessageBox.information(self, "Analysis", "The layout is empty.")
            return False
        return True

    def show_operating_point(self, wait: bool = False) -> None:
        if not self._require_layout():
            return
        if not self._submit_job("op", {"time_ns": 0.0}):
            return
        if wait:
            self.wait_for_job()

    def show_ac_analysis(self, wait: bool = False) -> None:
        if not self._require_layout():
            return
        dlg = _AcDialog(self.layout, self.tech, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        options = {
            "f_start_hz": dlg.f_start,
            "f_stop_hz": dlg.f_stop,
            "points": dlg.points,
            "input_net": dlg.input_net or None,
            "time_ns": dlg.time_ns,
        }
        if not self._submit_job("ac", options):
            return
        if wait:
            self.wait_for_job()

    def _analysis_simulation_options(self) -> dict:
        options = dict(self.settings.simulation_options())
        if self.last_result is not None:
            options["simulation"] = simulation_result_to_wire(self.last_result)
        return options

    def show_measurements(self, wait: bool = False) -> None:
        if not self._require_layout():
            return
        if not self._submit_job("measure", self._analysis_simulation_options()):
            return
        if wait:
            self.wait_for_job()

    def show_fft(self, wait: bool = False) -> None:
        if not self._require_layout():
            return
        options = self._analysis_simulation_options()
        options["top_n"] = 5
        if not self._submit_job("fft", options):
            return
        if wait:
            self.wait_for_job()

    def show_parasitics(self, wait: bool = False) -> None:
        if not self._require_layout():
            return
        if not self._submit_job("parasitics"):
            return
        if wait:
            self.wait_for_job()

    def _render_operating_point(self, data: dict, suffix: str = "") -> None:
        lines = [
            f"DC operating point for {self._active_layout_name}",
            f"Converged: {data.get('converged', True)}",
        ]
        for warning in data.get("warnings", []):
            lines.append(f"warning: {warning}")
        lines.append("")
        lines.append("Node voltages (V):")
        for name, value in data.get("voltages", {}).items():
            lines.append(f"  {name:16s} {value:.6g}")
        lines.append("")
        lines.append("Device currents (A):")
        for name, value in data.get("currents", {}).items():
            lines.append(f"  {name:16s} {value:.6g}")
        self._report("DC Operating Point" + suffix, "\n".join(lines))

    def _render_ac(self, data: dict, suffix: str = "") -> None:
        lines = [f"Small-signal AC analysis of {self._active_layout_name}"]
        for warning in data.get("warnings", []):
            lines.append(f"warning: {warning}")
        plot_nets = data.get("plot_nets", [])
        frequencies = data.get("frequencies_hz", [])
        magnitudes = data.get("magnitudes", {})
        lines.append(f"{'freq(Hz)':>14s}" + "".join(f"{name:>16s}" for name in plot_nets))
        for index, freq in enumerate(frequencies):
            lines.append(f"{freq:14.5g}" + "".join(f"{magnitudes[name][index]:16.6g}" for name in plot_nets))
        self._report("AC Analysis" + suffix, "\n".join(lines))

    def _render_measurements(self, signals: dict, converged: bool, suffix: str = "") -> None:
        lines = [
            f"Waveform measurements for {self._active_layout_name}",
            f"Converged: {converged}",
        ]
        for name, values in signals.items():
            lines.append(f"  {name}:")
            for key, value in values.items():
                lines.append(f"    {key:14s} {value if value is not None else 'n/a'}")
        self._report("Measurements" + suffix, "\n".join(lines))

    def _render_fft(self, signals: dict, converged: bool, suffix: str = "") -> None:
        lines = [
            f"FFT spectrum for {self._active_layout_name}",
            f"Converged: {converged}",
        ]
        for name, spectrum in signals.items():
            lines.append(f"  {name}:")
            for item in spectrum.get("dominant", []):
                lines.append(f"    {item['frequency_hz']:14.6g} Hz  magnitude={item['magnitude']:.6g}")
        self._report("FFT Spectrum" + suffix, "\n".join(lines))

    def _render_parasitics(self, data: dict, suffix: str = "") -> None:
        lines = [f"Estimated parasitics for {self._active_layout_name}"]
        for layer, entry in data.items():
            lines.append(f"  {layer:4s} resistance={entry['squares_resistance_ohm']:g} ohm  cap={entry['cap_f']:g} F")
        self._report("Parasitics" + suffix, "\n".join(lines))

    def export_spice_dialog(self) -> None:
        if not self._require_layout():
            return
        default = str(self.path.with_suffix(".cir")) if self.path else f"{self.layout.name}.cir"
        path, _ = QFileDialog.getSaveFileName(
            self, "Export SPICE deck", default, "SPICE deck (*.cir *.sp *.net);;All files (*)"
        )
        if not path:
            return
        p = Path(path)
        if p.suffix == "":
            p = p.with_suffix(".cir")
        try:
            atomic_write_text(p, export_spice(self.layout, self.tech))
        except (OSError, ValueError, RuntimeError) as exc:
            show_error(self, "Export SPICE deck", exc, f"Could not export {p}")
            return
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
            f"SiliconCanvas {__version__}\n\n"
            "A modern, clean-room open-source CMOS layout editor and simulator "
            "for legacy .MSK and .rul designs.\n\n"
            f"Log file: {log_file_path()}",
        )
