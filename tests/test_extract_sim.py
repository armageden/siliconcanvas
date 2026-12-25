import unittest
from pathlib import Path

from siliconcanvas.drc import check_drc
from siliconcanvas.extract import extract_netlist
from siliconcanvas.msk import load_msk
from siliconcanvas.rules import default_rules_path, load_rul, rules_for_layout
from siliconcanvas.simulate import simulate
from siliconcanvas.verilog import compile_boolean

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "mw2"


class ExtractSimTests(unittest.TestCase):
    def setUp(self):
        self.tech = load_rul(default_rules_path())

    def test_compiled_inverter_extracts_and_simulates(self):
        layout = compile_boolean("out=/in", self.tech)
        layout.labels[0].stimulus = None
        # Add a clock on the input and supplies on vdd/vss.
        from siliconcanvas.model import Stimulus

        mapping = {lab.text: lab for lab in layout.labels}
        mapping["in"].stimulus = Stimulus("c", ("1000", "0", "0.50", "0.55", "1.05", "1.10"))
        mapping["vdd"].stimulus = Stimulus("1", ("1000", "0"))
        mapping["vss"].stimulus = Stimulus("0", ("1000", "0"))
        layout.simu_ns = 2.0
        nl = extract_netlist(layout, self.tech.lambda_um)
        self.assertEqual(len(nl.transistors), 2)
        self.assertEqual({t.kind for t in nl.transistors}, {"nmos", "pmos"})
        self.assertEqual(nl.floating_nwells, [])
        self.assertEqual(check_drc(layout, self.tech), [])
        result = simulate(layout, self.tech, nl, max_steps=300)
        self.assertTrue(result.converged)
        self.assertIn("out", result.voltages)
        vout = result.voltages["out"]
        vin = result.voltages["in"]
        late = result.time_ns > 1.2
        self.assertTrue((vout[late & (vin > 0.8)] < 0.2).any())
        self.assertTrue((vout[late & (vin < 0.2)] > 0.8).any())
        self.assertGreater(float(vout.max()), 0.9)
        self.assertLess(float(vout.min()), 0.1)
        dat = result.to_dat()
        self.assertIn("Time(ns)", dat)
        csv = result.to_csv()
        self.assertTrue(csv.startswith("time_ns,"))
        self.assertIn("out", csv.splitlines()[0])

    def test_compiled_nand_truth_table(self):
        from siliconcanvas.model import Stimulus
        from siliconcanvas.verilog import compile_verilog, parse_verilog

        module, errors = parse_verilog("module m(a,b,y); input a,b; output y; nand n1(y,a,b); endmodule")
        self.assertEqual(errors, [])
        layout = compile_verilog(module, self.tech)
        for lab in layout.labels:
            if lab.stimulus is not None:
                continue
            if lab.text == "a":
                lab.stimulus = Stimulus("c", ("1000", "0", "0.50", "0.55", "2.50", "2.55"))
            elif lab.text == "b":
                lab.stimulus = Stimulus("c", ("1000", "0", "1.50", "1.55", "3.50", "3.55"))
            elif lab.text == "vdd":
                lab.stimulus = Stimulus("1", ("1000", "0"))
            elif lab.text == "vss":
                lab.stimulus = Stimulus("0", ("1000", "0"))
            elif lab.text == "y":
                lab.stimulus = Stimulus("v", ("1000", "0"))
        layout.simu_ns = 4.0
        nl = extract_netlist(layout, self.tech.lambda_um)
        result = simulate(layout, self.tech, nl, max_steps=500)
        self.assertTrue(result.converged)
        import numpy as np

        def at(t):
            k = int(np.argmin(abs(result.time_ns - t)))
            return result.voltages["a"][k] > 0.5, result.voltages["b"][k] > 0.5, result.voltages["y"][k] > 0.5

        self.assertEqual(at(0.2), (False, False, True))
        self.assertEqual(at(0.8), (True, False, True))
        self.assertEqual(at(1.8), (True, True, False))
        self.assertEqual(at(2.8), (False, True, True))

    def test_reference_small_layouts(self):
        if not CORPUS.is_dir():
            self.skipTest("reference corpus not present")
        simple = load_msk(CORPUS / "SimpleMos.MSK")
        nl = extract_netlist(simple, 0.06)
        self.assertEqual(len(nl.transistors), 2)
        self.assertEqual([t.kind for t in nl.transistors], ["nmos", "pmos"])
        inv = load_msk(CORPUS / "Inverter.MSK")
        nl = extract_netlist(inv, 0.06)
        self.assertEqual(len(nl.transistors), 2)
        self.assertEqual(len(nl.floating_nwells), 1)
        cmos = load_msk(CORPUS / "cmos.MSK")
        nl = extract_netlist(cmos, 0.06)
        self.assertEqual(len(nl.transistors), 2)
        self.assertEqual(nl.floating_nwells, [])
        tech = rules_for_layout(CORPUS / "Inverter.MSK")
        result = simulate(inv, tech, netlist=extract_netlist(inv, tech.lambda_um), max_steps=300)
        self.assertTrue(result.converged)


if __name__ == "__main__":
    unittest.main()
