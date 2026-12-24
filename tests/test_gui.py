import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
    from siliconcanvas.gui import MainWindow, WaveformDialog
    HAVE_QT = True
except Exception:
    HAVE_QT = False

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "mw2"


@unittest.skipUnless(HAVE_QT, "PySide6 not available")
class GuiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_open_drc_extract_simulate(self):
        if not (CORPUS / "Inverter.MSK").is_file():
            self.skipTest("reference corpus not present")
        win = MainWindow()
        win.resize(1000, 700)
        win.show()
        win.open_path(CORPUS / "Inverter.MSK")
        self.assertEqual(len(win.layout.rects), 76)
        win.run_drc()
        self.assertEqual(win.drc_list.count(), len(win.violations))
        win.run_extract()
        self.assertIn("nmos", win.netlist_view.toPlainText())
        result = win.run_simulate(interactive=False, show_dialog=False)
        self.assertIsNotNone(result)
        self.assertTrue(result.converged)
        dlg = WaveformDialog(result)
        dlg.show()
        self.app.processEvents()
        dlg.close()
        win.close()

    def test_modern_layers_panel(self):
        from PySide6.QtCore import Qt
        from siliconcanvas.gui import apply_theme
        from siliconcanvas.model import PALETTE_ORDER
        apply_theme(self.app)
        win = MainWindow()
        win.show()
        win.open_path(CORPUS / "Inverter.MSK") if (CORPUS / "Inverter.MSK").is_file() else None
        self.assertEqual(win.layers_tree.topLevelItemCount(), len(PALETTE_ORDER))
        self.assertIsNotNone(win.navigator)
        self.assertEqual(win.layers_tree.columnCount(), 3)
        item = win.layers_tree.topLevelItem(0)
        code = item.data(0, Qt.ItemDataRole.UserRole)
        item.setCheckState(1, Qt.CheckState.Unchecked)
        self.assertNotIn(code, win.canvas.visible_layers)
        item.setCheckState(1, Qt.CheckState.Checked)
        self.assertIn(code, win.canvas.visible_layers)
        item.setCheckState(2, Qt.CheckState.Checked)
        self.assertIn(code, win.canvas.locked_layers)
        item.setCheckState(2, Qt.CheckState.Unchecked)
        self.assertNotIn(code, win.canvas.locked_layers)
        win.layer_filter.setText("metal")
        app_visible = [win.layers_tree.topLevelItem(i).isHidden() for i in range(win.layers_tree.topLevelItemCount())]
        self.assertTrue(any(app_visible))
        win.close()

    def test_modern_analysis_and_cross_section(self):
        from PySide6.QtCore import Qt
        from siliconcanvas.gui import apply_theme
        apply_theme(self.app)
        win = MainWindow()
        win.resize(1440, 900)
        win.show()
        if not (CORPUS / "Inverter.MSK").is_file():
            self.skipTest("reference corpus not present")
        win.open_path(CORPUS / "Inverter.MSK")
        self.app.processEvents()
        # Layers column 0 is wide enough to show names.
        self.assertGreater(win.layers_tree.columnWidth(0), 120)
        self.assertGreaterEqual(win.layers_dock.width(), 280)
        # Cross-section dock toggles and computes segments.
        self.assertFalse(win.cross_section_dock.isVisible())
        win.act_cross_section.setChecked(True)
        win.toggle_cross_section()
        self.app.processEvents()
        self.assertTrue(win.cross_section_dock.isVisible())
        section = win.cross_section_widget_section() if hasattr(win, "cross_section_widget_section") else None
        # Ruler tool.
        win._set_tool("ruler")
        self.assertEqual(win.canvas.tool, "ruler")
        win.canvas._ruler_start = (0, 0)
        win.canvas._ruler = ((0, 0), (10, 10))
        win.canvas.update()
        win._set_tool("select")
        # Analysis report dialogs.
        win.show_operating_point()
        self.app.processEvents()
        self.assertIn("DC", win._report_dialog.windowTitle())
        self.assertIn("Node voltages", win._report_dialog.text_view.toPlainText())
        win.show_parasitics()
        self.app.processEvents()
        self.assertIn("parasitics", win._report_dialog.windowTitle().lower())
        win.close()

    def test_compile_and_undo(self):
        win = MainWindow()
        win.show()
        layout = win.compile_verilog_file(CORPUS / "Inverter.txt") if (CORPUS / "Inverter.txt").is_file() else None
        if layout is not None:
            self.assertEqual(len(layout.rects), 20)
            self.assertEqual(win.run_drc(), [])
        win.close()


if __name__ == "__main__":
    unittest.main()
