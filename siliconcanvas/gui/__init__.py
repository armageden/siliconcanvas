"""PySide6 desktop editor package.

Compatibility imports re-export the public names used by scripts and tests.
"""

from __future__ import annotations

from .analysis_views import (
    AcWindow,
    AnalysisWindow,
    FftWindow,
    MeasurementWindow,
    OperatingPointWindow,
    ParasiticsWindow,
)
from .app import run_gui
from .canvas import LayoutCanvas
from .dialogs import TextReportDialog, _AcDialog
from .main_window import MainWindow
from .navigator import NavigatorWidget
from .theme import apply_theme
from .waveform import WaveformDialog, WaveformPlot

__all__ = [
    "AcWindow",
    "AnalysisWindow",
    "FftWindow",
    "LayoutCanvas",
    "MainWindow",
    "MeasurementWindow",
    "NavigatorWidget",
    "OperatingPointWindow",
    "ParasiticsWindow",
    "TextReportDialog",
    "WaveformDialog",
    "WaveformPlot",
    "_AcDialog",
    "apply_theme",
    "run_gui",
]
