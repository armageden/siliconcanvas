import tempfile
import unittest
from pathlib import Path

from siliconcanvas.msk import dumps_msk, load_msk, parse_msk, save_msk

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "mw2"

SAMPLE = """VERSION 01/02/03 04:05:06
FIG #C:\\work\\demo.MSK
BB(-2,-3,50,40)
SIMU #5.00
REC(-2,-3,20,20,NW)
REC(4,4,2,2,CO)
HELP demo help
TITLE 1 2  #vdd
$1 1000 0
TITLE 8 9  #clk
$c 1000 0 0.50 0.55 1.05 1.10
RST 7 8 #R(poly)=120
FFIG C:\\work\\demo.MSK
"""


class MskTests(unittest.TestCase):
    def test_parse_sample(self):
        layout = parse_msk(SAMPLE)
        self.assertEqual(len(layout.rects), 2)
        self.assertEqual(layout.rects[0].layer, "NW")
        self.assertEqual(layout.bbox, (-2, -3, 50, 40))
        self.assertEqual(len(layout.labels), 2)
        self.assertEqual(layout.labels[0].stimulus.kind, "1")
        self.assertEqual(layout.labels[1].stimulus.kind, "c")
        self.assertEqual(len(layout.components), 1)
        self.assertEqual(layout.help_lines, ["demo help"])

    def test_round_trip_text(self):
        layout = parse_msk(SAMPLE)
        again = parse_msk(dumps_msk(layout))
        self.assertEqual(layout.rects, again.rects)
        self.assertEqual(layout.labels, again.labels)
        self.assertEqual(layout.components, again.components)
        self.assertEqual(layout.help_lines, again.help_lines)
        self.assertEqual(layout.bbox, again.bbox)

    def test_negative_and_cr_only(self):
        layout = parse_msk("VERSION x\rBB(0,0,1,1)\rREC(-5,-6,10,20,DN)\rFFIG x\r")
        self.assertEqual(layout.rects[0].x, -5)
        self.assertEqual(layout.rects[0].layer, "DN")

    def test_save_load(self):
        layout = parse_msk(SAMPLE)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "demo.MSK"
            save_msk(layout, target)
            loaded = load_msk(target)
            self.assertEqual(loaded.rects, layout.rects)
            self.assertEqual(loaded.name, "demo")

    def test_reference_corpus_round_trip(self):
        if not CORPUS.is_dir():
            self.skipTest("reference corpus not present")
        files = sorted(CORPUS.glob("*.MSK")) + sorted(CORPUS.glob("*.msk"))
        self.assertEqual(len(files), 82)
        total_rects = 0
        for path in files:
            layout = load_msk(path)
            total_rects += len(layout.rects)
            again = parse_msk(dumps_msk(layout), path)
            self.assertEqual(layout.rects, again.rects, path.name)
            self.assertEqual(layout.labels, again.labels, path.name)
            self.assertEqual(layout.components, again.components, path.name)
            self.assertEqual(layout.bbox, again.bbox, path.name)
            self.assertEqual(layout.extras, again.extras, path.name)
        self.assertEqual(total_rects, 26768)


if __name__ == "__main__":
    unittest.main()
