import unittest
from pathlib import Path

from siliconcanvas.rules import default_rules_path, load_rul, rules_for_layout

ROOT = Path(__file__).resolve().parents[1]


class RulesTests(unittest.TestCase):
    def test_packaged_default(self):
        tech = load_rul(default_rules_path())
        self.assertAlmostEqual(tech.lambda_um, 0.06)
        self.assertEqual(tech.metal_layers, 6)
        self.assertAlmostEqual(tech.rule_value("r501"), 3.0)
        self.assertEqual(tech.cif("metal").cif_layer, "23")
        self.assertAlmostEqual(tech.model_params("NMOS")["vto"], 0.35)
        self.assertLess(tech.model_params("PMOS")["vto"], 0)

    def test_reference_rules(self):
        if not (ROOT / "mw2").is_dir():
            self.skipTest("reference corpus not present")
        files = sorted((ROOT / "mw2").glob("*.rul"))
        self.assertEqual(len(files), 14)
        for path in files:
            tech = load_rul(path)
            self.assertTrue(tech.name)
            self.assertGreater(tech.lambda_um, 0)
            self.assertGreaterEqual(len(tech.sections), 2)
            self.assertGreaterEqual(len(tech.cif_layers), 10)

    def test_sibling_default_selected(self):
        if not (ROOT / "mw2" / "default.rul").is_file():
            self.skipTest("reference corpus not present")
        tech = rules_for_layout(ROOT / "mw2" / "Inverter.MSK")
        self.assertIn("0.12", tech.name)
        self.assertIn("µm", tech.name)


if __name__ == "__main__":
    unittest.main()
