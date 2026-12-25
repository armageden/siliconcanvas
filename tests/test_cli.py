import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "bin" / "siliconcanvas"
CORPUS = ROOT / "mw2"


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([str(CLI), *args], cwd=ROOT, text=True, capture_output=True)

    def test_info_and_version(self):
        r = self.run_cli("version")
        self.assertEqual(r.returncode, 0)
        self.assertIn("siliconcanvas", r.stdout)
        if (CORPUS / "Inverter.MSK").is_file():
            r = self.run_cli("info", "mw2/Inverter.MSK")
            self.assertEqual(r.returncode, 0)
            self.assertIn("Rectangles: 76", r.stdout)

    def test_drc_extract_simulate(self):
        if not (CORPUS / "Inverter.MSK").is_file():
            self.skipTest("reference corpus not present")
        r = self.run_cli("drc", "mw2/Inverter.MSK", "--rules", "mw2/default.rul")
        # The 0.4.0 contract returns 1 when findings are reported.
        self.assertEqual(r.returncode, 1)
        self.assertIn("Violations:", r.stdout)
        r = self.run_cli("extract", "mw2/Inverter.MSK", "--rules", "mw2/default.rul")
        self.assertEqual(r.returncode, 0)
        self.assertIn("M1", r.stdout)
        self.assertIn("nmos", r.stdout)
        r = self.run_cli("simulate", "mw2/Inverter.MSK", "--rules", "mw2/default.rul", "--max-steps", "300")
        self.assertEqual(r.returncode, 0)
        self.assertIn("Converged:   True", r.stdout)
        if (CORPUS / "Inverter.txt").is_file():
            import tempfile

            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "compiled.MSK"
                r = self.run_cli("compile-verilog", "mw2/Inverter.txt", "-o", str(out))
                self.assertEqual(r.returncode, 0)
                self.assertIn("Compiled 1 gates", r.stdout)
                self.assertTrue(out.is_file())


if __name__ == "__main__":
    unittest.main()
