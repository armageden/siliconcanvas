"""Per-document state shared by the editor, jobs, and analysis views."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject

from ..drc import Violation
from ..drc_waivers import WaiverStore, sidecar_path
from ..extract import Netlist
from ..model import Layout
from ..rules import Technology
from ..simulate import SimulationResult
from .document import LayoutDocument


class DocumentSession:
    """Owns one editable document and the results derived from it."""

    def __init__(
        self,
        layout: Layout | None = None,
        tech: Technology | None = None,
        parent: QObject | None = None,
    ) -> None:
        self.document = LayoutDocument(layout, tech, parent)
        self.violations: list[Violation] = []
        self.netlist: Netlist | None = None
        self.simulation: SimulationResult | None = None
        self.ac: dict | None = None
        self.result_stale = False
        self.analysis_windows: list[object] = []
        self.waiver_store = WaiverStore()

    @property
    def layout(self) -> Layout:
        return self.document.layout

    @property
    def tech(self) -> Technology:
        return self.document.tech

    @property
    def path(self) -> Path | None:
        return self.document.path

    @property
    def dirty(self) -> bool:
        return self.document.dirty

    @property
    def revision(self) -> int:
        return self.document.revision

    @property
    def undo_stack(self):
        return self.document.undo_stack

    def set_path(self, path: Path | None) -> None:
        self.document.set_path(path)

    def clear_results(self) -> None:
        self.violations = []
        self.netlist = None
        self.simulation = None
        self.ac = None
        self.result_stale = False

    def load_waivers(self, path: Path | None) -> None:
        self.waiver_store = WaiverStore.load(sidecar_path(path))

    def persist_waivers(self) -> Path | None:
        target = sidecar_path(self.path)
        if target is None:
            return None
        if not self.waiver_store:
            try:
                target.unlink()
            except FileNotFoundError:
                pass
            return target
        self.waiver_store.save_atomic(target)
        return target
