import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from netlens.adapters.spice import load

ROOT = Path(__file__).resolve().parents[1]
INV = ROOT / "examples/inverter"


class SpiceReview(unittest.TestCase):
    def read(self, text, **kw):
        with TemporaryDirectory() as tmp:
            src = Path(tmp) / "case.sp"
            src.write_text(text)
            return load(src, **kw)

    def test_case_flat(self):
        circuit = self.read(".subckt INV IN OUT VDD 0\nMP out in vdd vdd PMOS\n"
                            "MN OUT IN 0 0 NMOS\n.ends\n", top="inv")
        self.assertEqual(circuit.nets, {"IN", "OUT", "VDD", "0"})
        with self.assertRaisesRegex(ValueError, "Duplicate port"):
            self.read(".subckt invalid A a\n.ends")

    def test_case_hierarchy(self):
        circuit = self.read(".subckt buf A Y\nR1 a Mid 1k\nR2 mid y 1k\n.ends\n"
                            "X1 IN out buf\nX2 OUT Final buf")
        self.assertEqual(circuit.nets, {"IN", "out", "Final", "X1/Mid", "X2/Mid"})
        self.assertEqual(circuit.devices["X2", "R1"][1]["+"], "out")

    def test_title(self):
        text = "Common source amplifier stage\nM1 out in 0 0 NMOS"
        with self.assertRaisesRegex(ValueError, "first_line_title"):
            self.read(text)
        self.assertEqual(self.read(text, first_line_title=True).nets, {"in", "out", "0"})
        self.assertEqual(self.read("C1 a b 2p").nets, {"a", "b"})

    def test_parameters(self):
        for header in ("w=1 l=2", "PARAMS: w=1", "w = 1"):
            with self.subTest(header=header):
                text = f".subckt inv in out {header}\nR1 in out 1k\n.ends\nX1 A B inv w = 3"
                self.assertEqual(self.read(text, top="inv").ports, {"in", "out"})
                self.assertEqual(self.read(text).nets, {"A", "B"})


class DiagnosticReview(unittest.TestCase):
    def setUp(self):
        import klayout.db as db
        from netlens.model import project
        self.db = db
        self.project = project(INV / "project.json")
        self.layout = db.Layout(True)
        self.layout.read(str(self.project.layout))
        self.top = self.layout.top_cell()
        self.metal = self.layout.find_layer(3, 0)

    def extract(self):
        from netlens.extraction import extract
        return extract(self.db, self.layout, self.project)

    def test_conflict_geometry(self):
        from netlens.extraction import at_point
        self.top.shapes(self.metal).insert(self.db.Box(1250, 2675, 4800, 2900))
        routes = self.extract()
        point = self.db.DPoint(3, 2.8)
        self.assertFalse(at_point(routes, point, self.metal))
        self.assertEqual(at_point(routes, point, self.metal, diagnostics=True), ["IN", "OUT"])

    def test_disconnected_geometry(self):
        self.top.shapes(self.metal).insert(self.db.Box(7000, 0, 8000, 1000))
        self.top.shapes(self.layout.find_layer(3, 4)).insert(self.db.Text("OUT", 7500, 500))
        route = self.extract()["OUT"]
        self.assertEqual(len(route.diagnostic_shapes), 6)
        self.assertFalse(route.shapes)
