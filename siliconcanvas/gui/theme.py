"""Theme tokens, palettes, and application styling."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

LAYER_FILL_ALPHA = 172
CANVAS_BG = "#f8faff"
GRID_MINOR = "#edf2f8"
GRID_MAJOR = "#dce5f0"
AXIS_COLOR = "#b8c4d6"
ACCENT = "#2563eb"
ACCENT_SOFT = "#e8f0fe"
SELECTION_COLOR = "#0ea5e9"


@dataclass(frozen=True)
class Theme:
    name: str
    canvas_bg: str
    grid_minor: str
    grid_major: str
    axis: str
    accent: str
    accent_soft: str
    selection: str
    window_bg: str
    surface: str
    text: str
    muted: str
    border: str
    label: str
    layer_fill_alpha: int = LAYER_FILL_ALPHA


LIGHT = Theme(
    name="light",
    canvas_bg="#f8faff",
    grid_minor="#edf2f8",
    grid_major="#dce5f0",
    axis="#b8c4d6",
    accent="#2563eb",
    accent_soft="#e8f0fe",
    selection="#0ea5e9",
    window_bg="#f3f5f9",
    surface="#ffffff",
    text="#1e293b",
    muted="#64748b",
    border="#d6dfeb",
    label="#334155",
)
DARK = Theme(
    name="dark",
    canvas_bg="#0b1220",
    grid_minor="#172033",
    grid_major="#243044",
    axis="#475569",
    accent="#60a5fa",
    accent_soft="#1e3a8a",
    selection="#38bdf8",
    window_bg="#0f172a",
    surface="#111827",
    text="#e2e8f0",
    muted="#94a3b8",
    border="#334155",
    label="#cbd5e1",
)
_active: Theme = LIGHT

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

_DARK_COLOR_MAP = {
    "#f3f5f9": "#0f172a",
    "#1e293b": "#e2e8f0",
    "#ffffff": "#111827",
    "#dfe6ef": "#1f2937",
    "#e8f0fe": "#1e3a8a",
    "#1d4ed8": "#bfdbfe",
    "#d6dfeb": "#334155",
    "#e5ebf3": "#1f2937",
    "#eef4ff": "#172554",
    "#d6e4ff": "#1e40af",
    "#dbeafe": "#1e3a8a",
    "#bfdbfe": "#3b82f6",
    "#64748b": "#94a3b8",
    "#2563eb": "#60a5fa",
    "#f1f6ff": "#172554",
    "#475569": "#cbd5e1",
    "#f1f5f9": "#0b1220",
    "#334155": "#e2e8f0",
    "#cbd5e1": "#334155",
    "#94a3b8": "#64748b",
    "#f8fafc": "#0b1220",
    "#93c5fd": "#60a5fa",
}


def _dark_qss(light_qss: str) -> str:
    pattern = re.compile(r"#[0-9a-fA-F]{6}")
    return pattern.sub(lambda match: _DARK_COLOR_MAP.get(match.group(0).lower(), match.group(0)), light_qss)


DARK_QSS = _dark_qss(THEME_QSS)


def current_theme() -> Theme:
    return _active


def theme_for(name: str) -> Theme:
    return DARK if name == "dark" else LIGHT


def resolve_mode(app: QApplication, mode: str = "system") -> str:
    if mode in ("light", "dark"):
        return mode
    try:
        hints = app.styleHints()
        scheme = hints.colorScheme()
        if scheme.name.lower() == "dark":
            return "dark"
    except Exception:
        pass
    return "light"


def apply_theme(app: QApplication, mode: str = "system") -> str:
    global _active
    resolved = resolve_mode(app, mode)
    theme = DARK if resolved == "dark" else LIGHT
    _active = theme
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(theme.window_bg))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(theme.text))
    palette.setColor(QPalette.ColorRole.Base, QColor(theme.surface))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(theme.window_bg))
    palette.setColor(QPalette.ColorRole.Text, QColor(theme.text))
    palette.setColor(QPalette.ColorRole.Button, QColor(theme.surface))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(theme.text))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(theme.accent))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff" if resolved == "light" else "#0b1220"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(theme.text))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(theme.surface))
    app.setPalette(palette)
    app.setStyleSheet(DARK_QSS if resolved == "dark" else THEME_QSS)
    return resolved


def app_icon_path() -> Path:
    return Path(__file__).resolve().parent.parent / "data" / "siliconcanvas.svg"
