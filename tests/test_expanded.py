import unittest
from pathlib import Path

from siliconcanvas.cross_section import cross_section, layer_legend
from siliconcanvas.drc import check_drc
from siliconcanvas.extract import extract_netlist
from siliconcanvas.gdsii import export_gds, gds_layer_numbers, read_gds_layers
from siliconcanvas.model import Layout, Rect, Stimulus
from siliconcanvas.msk import load_msk
from siliconcanvas.rules import default_rules_path, load_rul, rules_for_layout
from siliconcanvas.simulate import _mos_current, simulate
from siliconcanvas.verilog import compile_boolean, compile_verilog, parse_verilog

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "mw2"


class MosModelTests(unittest.TestCase):
    def test_numeric_derivatives_match_analytic(self):
        for kind, vto, kp in (("nmos", 0.4, 350e-6), ("pmos", -0.4, 150e-6)):
            for vh, vl, vg, vb in ((1.0, 0.0, 1.0, -0.5), (1.0, 0.4, 0.5, 1.0), (0.76, 0.0, 0.0, 1.0)):
                current, dIh, dIl, dIg, dIb = _mos_current(kind, vh, vl, vg, vb, 13.0, vto, kp, 0.4, 0.2)
                eps = 1e-7

                def f(h, lo, g, b, kind=kind, vto=vto, kp=kp):
                    return _mos_current(kind, h, lo, g, b, 13.0, vto, kp, 0.4, 0.2)[0]

                nums = (
                    (f(vh + eps, vl, vg, vb) - f(vh - eps, vl, vg, vb)) / (2 * eps),
                    (f(vh, vl + eps, vg, vb) - f(vh, vl - eps, vg, vb)) / (2 * eps),
                    (f(vh, vl, vg + eps, vb) - f(vh, vl, vg - eps, vb)) / (2 * eps),
                    (f(vh, vl, vg, vb + eps) - f(vh, vl, vg, vb - eps)) / (2 * eps),
                )
                for analytic, numeric in zip((dIh, dIl, dIg, dIb), nums, strict=True):
                    self.assertAlmostEqual(
                        analytic, numeric, delta=1e-6 * max(1.0, abs(numeric)), msg=(kind, vh, vl, vg, vb)
                    )

    def test_pmos_body_effect_matches_ngspice(self):
        # ngspice: PMOS LEVEL=1 VTO=-0.4 KP=150e-6 GAMMA=0.4 PHI=0.2,
        # W=26u L=2u, Vs=0 Vd=0.76 V Vg=0 Vb=1 V -> Id = 7.517981e-05 A.
        current, *_ = _mos_current("pmos", 0.76, 0.0, 0.0, 1.0, 13.0, -0.4, 150e-6, 0.4, 0.2)
        self.assertAlmostEqual(current, 7.517981e-05, delta=1e-9)

    def test_nmos_body_effect_matches_ngspice(self):
        # ngspice: NMOS LEVEL=1 VTO=0.4 KP=350e-6 GAMMA=0.4 PHI=0.2,
        # W=26u L=2u, Vd=1 Vg=1 Vs=0 Vb=-0.5 V -> Id = 4.668891e-04 A.
        current, *_ = _mos_current("nmos", 1.0, 0.0, 1.0, -0.5, 13.0, 0.4, 350e-6, 0.4, 0.2)
        self.assertAlmostEqual(current, 4.668891e-04, delta=1e-9)

    def test_theta_reduces_current(self):
        I0, *_ = _mos_current("nmos", 1.0, 0.0, 1.0, 0.0, 13.0, 0.4, 350e-6, 0.4, 0.2, theta=0.0)
        I1, *_ = _mos_current("nmos", 1.0, 0.0, 1.0, 0.0, 13.0, 0.4, 350e-6, 0.4, 0.2, theta=0.3)
        self.assertLess(I1, I0)
        self.assertAlmostEqual(I1, I0 / (1.0 + 0.3 * (1.0 - 0.4)), delta=1e-9)

    def test_dollar2_supply(self):
        from siliconcanvas.simulate import Source

        src = Source("2", "vddh", (2750.0, 0.0))
        self.assertAlmostEqual(src.value(0.0), 2.75)


class CompilerExpansionTests(unittest.TestCase):
    def setUp(self):
        self.tech = load_rul(default_rules_path())

    def test_three_and_four_input_gates(self):
        cases = {
            3: ("nand", 6),
            4: ("nand", 8),
        }
        for n, (_, _) in cases.items():
            pins = ",".join(f"i{k}" for k in range(n))
            inputs = ",".join(f"i{k}" for k in range(n))
            text = f"module m({inputs},y); input {inputs}; output y; {cases[n][0]} g(y,{pins}); endmodule"
            mod, errs = parse_verilog(text)
            self.assertEqual(errs, [])
            layout = compile_verilog(mod, self.tech)
            self.assertEqual(check_drc(layout, self.tech), [])
            nl = extract_netlist(layout, 0.06)
            self.assertEqual(len(nl.transistors), cases[n][1])
        text = "module m(a,b,c,y); input a,b,c; output y; nor g(y,a,b,c); endmodule"
        mod, errs = parse_verilog(text)
        self.assertEqual(errs, [])
        layout = compile_verilog(mod, self.tech)
        self.assertEqual(check_drc(layout, self.tech), [])
        self.assertEqual(len(extract_netlist(layout, 0.06).transistors), 6)

    def test_not1_alias_and_cell_type_token(self):
        text = "module F(Clk,nA); input Clk; output nA; not not1 not11(nA,Clk); endmodule"
        mod, errs = parse_verilog(text)
        self.assertEqual(errs, [])
        self.assertEqual(len(mod.instances), 1)
        self.assertEqual(mod.instances[0].gate, "not")
        self.assertEqual(mod.instances[0].pins, ["nA", "Clk"])

    def test_expression_nested(self):
        for form in ("cgate=a.(b+c)", "cout=(a.b)+(cin.(a+b))", "y=(a+b)'", "y=/a.b"):
            layout = compile_boolean(form, self.tech)
            self.assertEqual(check_drc(layout, self.tech), [], form)
            self.assertGreater(len(extract_netlist(layout, 0.06).transistors), 0, form)

    def test_corpus_netlists_compile(self):
        if not (CORPUS / "fadd.txt").is_file():
            self.skipTest("reference corpus not present")
        good = 0
        for path in sorted(CORPUS.glob("*.txt")):
            mod, errs = parse_verilog(path.read_text(encoding="latin-1"))
            if errs or not mod.instances:
                continue
            layout = compile_verilog(mod, self.tech)
            self.assertEqual(check_drc(layout, self.tech), [], path.name)
            good += 1
        # 18 of the 22 corpus .txt files are valid flat Verilog netlists.
        self.assertGreaterEqual(good, 18)

    def test_compiled_dff_latches(self):
        text = "module mydreg(rst,d,h,q,nq); input d,rst,h; output q,nq; dreg reg1(d,rst,h,q,nq); endmodule"
        mod, errs = parse_verilog(text)
        self.assertEqual(errs, [])
        layout = compile_verilog(mod, self.tech)
        for lab in layout.labels:
            if lab.text == "d":
                lab.stimulus = Stimulus("w", ("1000", "0", "4", "0.0", "1", "4.0", "0", "9.0", "1", "12.0", "0"))
            elif lab.text == "rst":
                lab.stimulus = Stimulus("w", ("1000", "0", "2", "0.0", "0", "14.0", "1"))
            elif lab.text == "h":
                lab.stimulus = Stimulus(
                    "w",
                    ("1000", "0", "12", *[str(v) for i in range(12) for v in (i + 1.0, 0.0 if i % 2 == 0 else 1.0)]),
                )
            elif lab.text == "vdd":
                lab.stimulus = Stimulus("1", ("1000", "0"))
            elif lab.text == "vss":
                lab.stimulus = Stimulus("0", ("1000", "0"))
        layout.simu_ns = 13.0
        result = simulate(layout, self.tech, max_steps=1500)
        self.assertTrue(result.converged)
        import numpy as np

        def at(t, net):
            k = int(np.argmin(abs(result.time_ns - t)))
            return float(result.voltages[net][k])

        # q captured d=1 at the rising edge near 2 ns and held it while d fell
        self.assertGreater(at(3.5, "q"), 0.8)
        self.assertLess(at(3.5, "nq"), 0.2)
        # rising edge near 6 ns with d=0 clears q
        self.assertLess(at(7.5, "q"), 0.2)
        self.assertGreater(at(7.5, "nq"), 0.8)


class GdsiiTests(unittest.TestCase):
    def setUp(self):
        self.tech = load_rul(default_rules_path())

    def test_gds_export_roundtrip(self):
        layout = compile_boolean("out=/in", self.tech)
        data = export_gds(layout, self.tech, name="inv")
        self.assertTrue(data.startswith(b"\x00\x06\x00\x02"))
        items = read_gds_layers(data)
        self.assertEqual(sum(1 for i in items if i["type"] == "boundary"), len(layout.rects))
        texts = [i["text"] for i in items if i["type"] == "text"]
        self.assertIn("in", texts)
        self.assertIn("out", texts)
        # Boundary coordinates are scaled by lambda -> dbu.
        self.assertEqual(gds_layer_numbers(self.tech)["ME"], 23)

    def test_gds_layer_mapping(self):
        if not (CORPUS / "default.rul").is_file():
            self.skipTest("reference corpus not present")
        tech = load_rul(CORPUS / "default.rul")
        mapping = gds_layer_numbers(tech)
        self.assertEqual(mapping["DN"], 16)
        self.assertEqual(mapping["DP"], 17)
        self.assertEqual(mapping["PO"], 13)
        self.assertEqual(mapping["ME"], 23)


class CrossSectionTests(unittest.TestCase):
    def test_cross_section_segments(self):
        tech = load_rul(default_rules_path())
        layout = Layout(
            rects=[
                Rect(0, 0, 20, 20, "NW"),
                Rect(4, 4, 8, 8, "DP"),
                Rect(6, 0, 2, 16, "PO"),
                Rect(0, 8, 20, 4, "ME"),
            ]
        )
        section = cross_section(layout, tech, axis="y", position=8)
        layers = {s.layer for s in section.segments}
        self.assertEqual(layers, {"NW", "DP", "PO", "ME"})
        me = next(s for s in section.segments if s.layer == "ME")
        self.assertGreater(me.elevation, 0.0)
        self.assertGreater(me.thickness, 0.0)
        # Vertical cut at x=7 crosses the poly gate
        section_x = cross_section(layout, tech, axis="x", position=7)
        self.assertIn("PO", {s.layer for s in section_x.segments})
        legend = layer_legend(tech)
        self.assertTrue(any(e["layer"] == "ME" for e in legend))


class SimulatorRobustnessTests(unittest.TestCase):
    def test_previously_failing_layouts_converge(self):
        if not (CORPUS / "Trigger.MSK").is_file():
            self.skipTest("reference corpus not present")
        tech = rules_for_layout(None, CORPUS / "default.rul")
        for name in ("Trigger.MSK", "RSNor.MSK", "DLatchLevel.MSK", "dreg.MSK", "fadd.MSK", "pMos.MSK"):
            layout = load_msk(CORPUS / name)
            result = simulate(layout, tech, max_steps=200)
            self.assertTrue(result.converged, name)

    def test_no_nan(self):
        if not (CORPUS / "fadd.MSK").is_file():
            self.skipTest("reference corpus not present")
        import numpy as np

        tech = rules_for_layout(None, CORPUS / "default.rul")
        result = simulate(load_msk(CORPUS / "fadd.MSK"), tech, max_steps=200)
        for name, arr in result.voltages.items():
            self.assertTrue(np.all(np.isfinite(arr)), name)


class ExtractionLiTests(unittest.TestCase):
    def test_li_local_interconnect(self):
        if not (CORPUS / "LilExplain.MSK").is_file():
            self.skipTest("reference corpus not present")
        layout = load_msk(CORPUS / "LilExplain.MSK")
        nl = extract_netlist(layout, 0.06)
        self.assertEqual(len(nl.transistors), 8)
        # LI joins M4's drain and M8's drain into one net.
        m4 = next(t for t in nl.transistors if t.name == "M4")
        m8 = next(t for t in nl.transistors if t.name == "M8")
        self.assertEqual(m4.drain, m8.drain)


if __name__ == "__main__":
    unittest.main()
