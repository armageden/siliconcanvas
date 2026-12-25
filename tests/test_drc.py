import unittest

from siliconcanvas.drc import check_drc
from siliconcanvas.model import Layout, Rect
from siliconcanvas.rules import default_rules_path, load_rul
from siliconcanvas.verilog import compile_boolean


class DrcTests(unittest.TestCase):
    def setUp(self):
        self.tech = load_rul(default_rules_path())

    def test_compiled_inverter_is_clean(self):
        layout = compile_boolean("out=/in", self.tech)
        self.assertEqual(check_drc(layout, self.tech), [])

    def test_width_and_spacing(self):
        layout = Layout(
            rects=[
                Rect(0, 0, 1, 10, "ME"),
                Rect(3, 0, 10, 10, "ME"),
            ]
        )
        rules = {v.rule for v in check_drc(layout, self.tech)}
        self.assertIn("r501", rules)
        self.assertIn("r502", rules)

    def test_contact_enclosure(self):
        layout = Layout(
            rects=[
                Rect(0, 0, 2, 2, "CO"),
                Rect(2, 0, 3, 3, "ME"),
                Rect(2, 2, 3, 3, "DN"),
            ]
        )
        rules = {v.rule for v in check_drc(layout, self.tech)}
        self.assertIn("r403", rules)

    def test_nwell_enclosure(self):
        layout = Layout(
            rects=[
                Rect(0, 0, 20, 20, "NW"),
                Rect(16, 16, 8, 8, "DP"),
            ]
        )
        rules = {v.rule for v in check_drc(layout, self.tech)}
        self.assertIn("r203", rules)

    def test_via_enclosure(self):
        layout = Layout(
            rects=[
                Rect(0, 0, 20, 20, "ME"),
                Rect(0, 0, 20, 20, "M2"),
                Rect(18, 18, 3, 3, "VI"),
            ]
        )
        rules = {v.rule for v in check_drc(layout, self.tech)}
        self.assertIn("r604", rules)


class ExpandedDrcTests(unittest.TestCase):
    def setUp(self):
        self.tech = load_rul(default_rules_path())

    def test_r205_diffusion_types(self):
        from siliconcanvas.model import Layout, Rect

        layout = Layout(
            rects=[
                Rect(0, 0, 10, 10, "DN"),
                Rect(13, 0, 10, 10, "DP"),
            ]
        )
        rules = {v.rule for v in check_drc(layout, self.tech)}
        self.assertIn("r205", rules)

    def test_r305_poly_to_diffusion(self):
        from siliconcanvas.model import Layout, Rect
        from siliconcanvas.rules import parse_rul

        tech = parse_rul(self.tech.raw_text.replace("r305 = 1", "r305 = 2"))
        # Poly 2 lambda from unrelated diffusion; r305 is 2 in this technology.
        layout = Layout(
            rects=[
                Rect(0, 0, 2, 10, "PO"),
                Rect(3, 0, 10, 10, "DN"),
            ]
        )
        rules = {v.rule for v in check_drc(layout, tech)}
        self.assertIn("r305", rules)

    def test_r406_contact_to_gate(self):
        from siliconcanvas.model import Layout, Rect

        layout = Layout(
            rects=[
                Rect(0, 0, 2, 10, "PO"),
                Rect(0, 0, 10, 10, "DN"),
                Rect(3, 3, 2, 2, "CO"),
                Rect(1, 1, 6, 6, "ME"),
                Rect(1, 1, 10, 10, "ME"),
            ]
        )
        rules = {v.rule for v in check_drc(layout, self.tech)}
        self.assertIn("r406", rules)

    def test_r307_extra_gate_poly(self):
        from siliconcanvas.model import Layout, Rect

        layout = Layout(
            rects=[
                Rect(0, 0, 20, 10, "DN"),
                # poly crossing diffusion but only extending 1 lambda past the edge
                Rect(5, 0, 2, 11, "PO"),
            ]
        )
        rules = {v.rule for v in check_drc(layout, self.tech)}
        self.assertIn("r307", rules)

    def test_width_dependent_metal_spacing(self):
        from siliconcanvas.model import Layout, Rect

        # Two wide Metal 1 shapes (width 12): spacing 5 is below 6 for widths >= 10
        layout = Layout(
            rects=[
                Rect(0, 0, 12, 12, "ME"),
                Rect(17, 0, 12, 12, "ME"),
            ]
        )
        vs = [v for v in check_drc(layout, self.tech) if v.rule == "r502"]
        self.assertTrue(vs)
        self.assertAlmostEqual(vs[0].required, 6.0)
        # Two narrow shapes (width 3) only need 4
        narrow = Layout(
            rects=[
                Rect(0, 0, 3, 20, "ME"),
                Rect(8, 0, 3, 20, "ME"),
            ]
        )
        self.assertEqual([v for v in check_drc(narrow, self.tech) if v.rule == "r502"], [])

    def test_pad_rules(self):
        from siliconcanvas.model import Layout, Rect

        layout = Layout(
            rects=[
                Rect(0, 0, 800, 800, "PA"),
                Rect(10, 10, 10, 10, "ME"),
            ]
        )
        rules = {v.rule for v in check_drc(layout, self.tech)}
        self.assertIn("rp04", rules)

    def test_compiled_gates_still_clean(self):
        from siliconcanvas.verilog import compile_boolean, compile_verilog, parse_verilog

        for form in ("out=/in", "y=/(a.b)", "y=/(a+b)", "y=a.b", "y=a+b"):
            self.assertEqual(check_drc(compile_boolean(form, self.tech), self.tech), [], form)
        for n, text in {
            "nand3": "module m(a,b,c,y); input a,b,c; output y; nand n1(y,a,b,c); endmodule",
            "nor3": "module m(a,b,c,y); input a,b,c; output y; nor n1(y,a,b,c); endmodule",
            "nand4": "module m(a,b,c,d,y); input a,b,c,d; output y; nand n1(y,a,b,c,d); endmodule",
            "dreg": "module m(d,r,h,q,nq); input d,r,h; output q,nq; dreg r1(d,r,h,q,nq); endmodule",
            "nmos": "module m(d,s,g); input d,s,g; nmos n1(d,s,g); endmodule",
            "pmos": "module m(d,s,g); input d,s,g; pmos p1(d,s,g); endmodule",
        }.items():
            mod, errs = parse_verilog(text)
            self.assertEqual(errs, [], n)
            self.assertEqual(check_drc(compile_verilog(mod, self.tech), self.tech), [], n)


if __name__ == "__main__":
    unittest.main()
