import unittest
from pathlib import Path

from siliconcanvas.cif import export_cif, import_cif
from siliconcanvas.drc import check_drc
from siliconcanvas.msk import load_msk
from siliconcanvas.rules import default_rules_path, load_rul
from siliconcanvas.verilog import compile_boolean, compile_verilog, parse_verilog

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "mw2"


class CifVerilogTests(unittest.TestCase):
    def setUp(self):
        self.tech = load_rul(default_rules_path())

    def test_cif_round_trip(self):
        layout = compile_boolean("out=/in", self.tech)
        text = export_cif(layout, self.tech)
        again = import_cif(text, self.tech)
        a = sorted((r.x, r.y, r.w, r.h, r.layer) for r in layout.rects)
        b = sorted((r.x, r.y, r.w, r.h, r.layer) for r in again.rects)
        self.assertEqual(a, b)
        self.assertEqual([label.text for label in layout.labels], [label.text for label in again.labels])

    def test_cif_reference_sample(self):
        if not (CORPUS / "SimpleMos.MSK").is_file():
            self.skipTest("reference corpus not present")
        tech = load_rul(CORPUS / "default.rul")
        layout = load_msk(CORPUS / "SimpleMos.MSK")
        again = import_cif(export_cif(layout, tech), tech)
        self.assertEqual(len(again.rects), len(layout.rects))
        a = sorted((r.x, r.y, r.w, r.h, r.layer) for r in layout.rects)
        b = sorted((r.x, r.y, r.w, r.h, r.layer) for r in again.rects)
        self.assertEqual(a, b)

    def test_verilog_parse_and_compile(self):
        text = "module Inverter( A,nA);\n input A;\n output nA;\n  not inv1(nA,A);\nendmodule\n"
        module, errors = parse_verilog(text)
        self.assertEqual(errors, [])
        self.assertEqual(module.name, "Inverter")
        self.assertEqual([(g.gate, g.name, g.pins) for g in module.instances], [("not", "inv1", ["nA", "A"])])
        layout = compile_verilog(module, self.tech)
        self.assertEqual(len(layout.rects), 20)
        self.assertEqual(check_drc(layout, self.tech), [])
        labels = {label.text for label in layout.labels}
        self.assertTrue({"A", "nA", "vdd", "vss"} <= labels)

    def test_verilog_errors(self):
        module, errors = parse_verilog("module x(a); input a; foo u1(a); endmodule")
        self.assertTrue(any("unknown primitive" in e for e in errors))

    def test_buffer_and_inverter_one_line(self):
        self.assertEqual(check_drc(compile_boolean("y=/a", self.tech), self.tech), [])
        buf = compile_boolean("y=a", self.tech)
        self.assertEqual(check_drc(buf, self.tech), [])
        self.assertTrue(any(label.text.startswith("__") and label.text.endswith("_n") for label in buf.labels))
        for form in ("y=/(a.b)", "y=/(a+b)", "y=a.b", "y=a+b"):
            self.assertEqual(check_drc(compile_boolean(form, self.tech), self.tech), [], form)

    def test_gate_library(self):
        from siliconcanvas.extract import extract_netlist

        cases = {
            "nand": ("module m(a,b,y); input a,b; output y; nand n1(y,a,b); endmodule", 4),
            "nor": ("module m(a,b,y); input a,b; output y; nor n1(y,a,b); endmodule", 4),
            "and": ("module m(a,b,y); input a,b; output y; and n1(y,a,b); endmodule", 6),
            "or": ("module m(a,b,y); input a,b; output y; or n1(y,a,b); endmodule", 6),
            "xor": ("module m(a,b,y); input a,b; output y; xor n1(y,a,b); endmodule", 16),
            "xnor": ("module m(a,b,y); input a,b; output y; xnor n1(y,a,b); endmodule", 18),
            "buf": ("module m(a,y); input a; output y; buf b1(y,a); endmodule", 4),
        }
        for name, (text, count) in cases.items():
            module, errors = parse_verilog(text)
            self.assertEqual(errors, [], name)
            layout = compile_verilog(module, self.tech)
            self.assertEqual(check_drc(layout, self.tech), [], name)
            nl = extract_netlist(layout, self.tech.lambda_um)
            self.assertEqual(len(nl.transistors), count, name)
            self.assertEqual(nl.floating_nwells, [], name)


if __name__ == "__main__":
    unittest.main()
