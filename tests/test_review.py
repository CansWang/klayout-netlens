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
