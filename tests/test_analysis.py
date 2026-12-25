import unittest
from pathlib import Path

from siliconcanvas.analysis import (
    ac_analysis,
    cross_validate_ngspice,
    dc_operating_point,
    estimate_parasitics,
    fft_spectrum,
    measure_waveform,
)
from siliconcanvas.model import Stimulus
from siliconcanvas.msk import load_msk
from siliconcanvas.rules import default_rules_path, load_rul, rules_for_layout
from siliconcanvas.simulate import export_spice, simulate
from siliconcanvas.verilog import compile_boolean

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "mw2"


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.tech = load_rul(default_rules_path())

    def test_operating_point_of_compiled_inverter(self):
        layout = compile_boolean("out=/in", self.tech)
        for lab in layout.labels:
            if lab.text == "in":
                lab.stimulus = Stimulus("0", ("1000", "0"))
            elif lab.text == "vdd":
                lab.stimulus = Stimulus("1", ("1000", "0"))
            elif lab.text == "vss":
                lab.stimulus = Stimulus("0", ("1000", "0"))
        op = dc_operating_point(layout, self.tech)
        self.assertTrue(op.converged)
        self.assertAlmostEqual(op.voltages["vdd"], 1.0, places=3)
        self.assertAlmostEqual(op.voltages["vss"], 0.0, places=3)
        # in=0 -> out=1 for an inverter
        self.assertGreater(op.voltages["out"], 0.9)
        data = op.to_dict()
        self.assertIn("voltages", data)
        self.assertIn("currents", data)

    def test_ac_analysis_gain(self):
        if not (CORPUS / "Inverter.MSK").is_file():
            self.skipTest("reference corpus not present")
        tech = rules_for_layout(CORPUS / "Inverter.MSK")
        layout = load_msk(CORPUS / "Inverter.MSK")
        # At t=0.98 ns the input A is at ~0.6 V, in the high-gain region.
        ac = ac_analysis(layout, tech, input_net="A", time_ns=0.98, f_start_hz=1e5, f_stop_hz=1e9, points=5)
        self.assertEqual(ac.frequencies_hz[0], 1e5)
        self.assertIn("nA", ac.plot_nets)
        # Gain at low frequency should be large and the output inverted (phase ~180).
        self.assertGreater(float(ac.magnitudes["nA"][0]), 10.0)
        self.assertGreater(abs(float(ac.phases_deg["nA"][0])), 170.0)
        # Gain drops at 1 GHz.
        self.assertLess(float(ac.magnitudes["nA"][-1]), float(ac.magnitudes["nA"][0]))

    def test_measurements_and_fft(self):
        if not (CORPUS / "Inverter.MSK").is_file():
            self.skipTest("reference corpus not present")
        tech = rules_for_layout(CORPUS / "Inverter.MSK")
        layout = load_msk(CORPUS / "Inverter.MSK")
        result = simulate(layout, tech, max_steps=600)
        m = measure_waveform(result, "nA").to_dict()
        self.assertAlmostEqual(m["min"], 0.0, places=2)
        self.assertAlmostEqual(m["max"], 1.0, places=2)
        self.assertIsNotNone(m["delay_rise_ns"])
        self.assertIsNotNone(m["delay_fall_ns"])
        self.assertGreater(m["rise_ns"], 0.0)
        spec = fft_spectrum(result, "nA", top_n=3)
        self.assertEqual(len(spec["dominant"]), 3)
        self.assertGreater(spec["dominant"][0]["frequency_hz"], 0.0)

    def test_spice_export_and_ngspice_cross_validation(self):
        if not (CORPUS / "Inverter.MSK").is_file():
            self.skipTest("reference corpus not present")
        tech = rules_for_layout(CORPUS / "Inverter.MSK")
        layout = load_msk(CORPUS / "Inverter.MSK")
        deck = export_spice(layout, tech)
        self.assertIn(".MODEL N1 NMOS LEVEL=3", deck)
        self.assertIn(".MODEL P4 PMOS LEVEL=3", deck)
        self.assertIn(".TRAN", deck)
        self.assertIn(".END", deck)
        data = cross_validate_ngspice(layout, tech, max_steps=600)
        if not data.get("available"):
            self.skipTest("ngspice not installed")
        self.assertTrue(data["ok"])
        nets = data["nets"]
        # DC operating point agrees exactly.
        self.assertLess(nets["nA"]["dc_abs_error_v"], 1e-3)
        # Input waveform tracks closely.
        self.assertGreater(nets["A"]["correlation"], 0.999)
        # Output logic transition matches for most of the run (edge timing differs
        # slightly because ours includes a lumped 20 fF node capacitance).
        self.assertGreater(nets["nA"]["logic_match"], 0.8)

    def test_parasitics(self):
        if not (CORPUS / "Inverter.MSK").is_file():
            self.skipTest("reference corpus not present")
        tech = rules_for_layout(CORPUS / "Inverter.MSK")
        layout = load_msk(CORPUS / "Inverter.MSK")
        data = estimate_parasitics(layout, tech)
        self.assertIn("ME", data)
        self.assertGreater(data["ME"]["squares_resistance_ohm"], 0.0)
        self.assertGreater(data["ME"]["cap_f"], 0.0)


if __name__ == "__main__":
    unittest.main()
