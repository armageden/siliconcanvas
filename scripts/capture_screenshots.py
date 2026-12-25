#!/usr/bin/env python3
"""Capture documentation screenshots without a display server."""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from siliconcanvas.gui import MainWindow  # noqa: E402
from siliconcanvas.gui.theme import apply_theme  # noqa: E402
from siliconcanvas.gui.waveform import WaveformDialog  # noqa: E402


def main() -> int:
    assets = ROOT / "docs" / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    apply_theme(app, "light")
    app.setApplicationName("SiliconCanvas")
    app.setOrganizationName("SiliconCanvas")

    window = MainWindow()
    window.resize(1440, 900)
    window.show()
    app.processEvents()
    window.open_path(ROOT / "examples" / "Inverter.MSK")
    app.processEvents()
    window.grab().save(str(assets / "editor.png"), "PNG")

    window.open_path(ROOT / "examples" / "DRC-Violations.MSK")
    window.run_drc(wait=True)
    window.inspector_tabs.setCurrentWidget(window.drc_panel)
    app.processEvents()
    window.grab().save(str(assets / "drc.png"), "PNG")

    window.open_path(ROOT / "examples" / "Inverter.MSK")
    app.processEvents()
    result = window.run_simulate(interactive=False, show_dialog=False, wait=True)
    if result is not None:
        dialog = WaveformDialog(result, window, layout_name="Inverter")
        dialog.resize(960, 600)
        dialog.show()
        app.processEvents()
        dialog.set_cursor_time(0.5)
        app.processEvents()
        dialog.grab().save(str(assets / "waveform.png"), "PNG")
        dialog.close()
    window.close()
    print("captured", ", ".join(p.name for p in sorted(assets.glob("*.png"))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
