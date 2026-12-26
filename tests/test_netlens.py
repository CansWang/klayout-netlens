import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

import klayout.db as db

from netlens.adapters.spice import load
from netlens.extraction import extract, at_point
from netlens.model import project
from netlens.schematic.drawing import make_drawing

ROOT = Path(__file__).resolve().parents[1]
INV = ROOT / "examples/inverter/project.json"
OTA = ROOT / "examples/telescopic_ota/project.json"


class Readers(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)

    def test_hierarchy(self):
        path = self.base / "demo.sp"
        path.write_text(""".subckt pair D G S
M1 D G shared S nfet
+ w=1u
R1 shared S 10k
C1 shared 0 1p
.ends pair
X1 OUT A 0 pair
X2 OUT B 0 pair
.end
""")
        circuit = load(path, models={"nfet": "NMOS"})
        self.assertEqual(len(circuit.devices), 6)
        self.assertEqual(circuit.devices["X1", "M1"][0], "NMOS")
        self.assertEqual(circuit.nets, {"OUT", "A", "B", "0", "X1/shared", "X2/shared"})

    def test_invalid_spice(self):
        path = self.base / "bad.sp"
        for case, text in {"unsupported": ".control", "recursive": ".subckt x a\nX1 a x\n.ends\nX2 i x",
                           "pin_count": ".subckt x a b\n.ends\nX2 i x"}.items():
            with self.subTest(case=case), self.assertRaises(ValueError):
                path.write_text(text)
                load(path)

    def test_generic_and_profile(self):
        cfg = {"technology": ".", "layout": "design.gds", "top": "A",
               "circuit": {"format": "json", "path": "data.json"}}
        path = self.base / "project.json"
        path.write_text(json.dumps(cfg))
        (self.base / "data.json").write_text(json.dumps(
            {"devices": [{"kind": "block", "name": "A&B", "pins": {"P": "A<0>", "N": "0"}}]}))
        (self.base / "layers.json").write_text('{"layers":{"WIRE":[40,3]}}')
        rules = self.base / "connectivity.json"
        rules.write_text('{"conductors":["WIRE"],"labels":{},"vias":[]}')
        design = project(path)
        drawing = make_drawing(design)
        self.assertEqual(design.layout, self.base / "design.gds")
        self.assertEqual({n for n, *_ in drawing.labels}, {"A<0>", "0"})
        ElementTree.fromstring(drawing.svg_content({}, None))
        rules.write_text('{"conductors":["WIRE"],"labels":{},"vias":[["WIRE","bad","M2"]]}')
        with self.assertRaisesRegex(ValueError, "Invalid via"):
            project(path)


class Routing(unittest.TestCase):
    def setUp(self):
        self.design = project(INV)
        self.layout = db.Layout(True)
        self.layout.read(str(self.design.layout))
        self.top = self.layout.top_cell()
        self.m2 = self.top.shapes(self.layout.find_layer(3, 0))

    def routes(self):
        return extract(db, self.layout, self.design)

    def test_inverter(self):
        routes = self.routes()
        self.assertEqual({n: len(r.shapes) for n, r in routes.items()},
                         {"IN": 5, "OUT": 5, "0": 1, "VDD": 1})
        self.assertEqual(at_point(routes, db.DPoint(4.825, 2)), ["OUT"])
        drawing = make_drawing(self.design)
        self.assertEqual(drawing.hit(246, 180), "OUT")
        self.assertEqual(drawing.hit(160, 270), "IN")

    def test_unmapped_anchor(self):
        self.top.shapes(self.layout.find_layer(3, 4)).clear()
        self.assertEqual(self.routes()["OUT"].status, "unmapped")
        self.design.config["anchors"] = [{"net": "OUT", "layer": "M2", "xy_um": [4.8, 2]}]
        self.assertEqual(self.routes()["OUT"].status, "matched")

    def test_short(self):
        self.m2.insert(db.Box(1250, 2675, 4800, 2900))
        routes = self.routes()
        for name in ("IN", "OUT"):
            self.assertEqual(routes[name].status, "conflict")
            self.assertFalse(routes[name].shapes)
        self.assertEqual(routes["VDD"].status, "matched")

    def test_open(self):
        self.m2.insert(db.Box(7000, 0, 8000, 1000))
        self.top.shapes(self.layout.find_layer(3, 4)).insert(db.Text("OUT", 7500, 500))
        route = self.routes()["OUT"]
        self.assertEqual(route.status, "conflict")
        self.assertIn("Disconnected conductors", route.errors)
        self.assertFalse(route.shapes)

    def test_crossing(self):
        self.top.shapes(self.layout.find_layer(1, 0)).insert(db.Box(400, 100, 550, 1850))
        self.top.shapes(self.layout.find_layer(1, 0)).insert(db.Box(400, 1750, 1800, 1900))
        routes = self.routes()
        point = db.DPoint(1.3, 1.8)
        self.assertEqual(at_point(routes, point), ["0", "IN"])
        self.assertEqual(at_point(routes, point, self.layout.find_layer(3, 0)), ["IN"])


@unittest.skipUnless(os.environ.get("NETLENS_OTA"), "External ALIGN example not requested")
class Align(unittest.TestCase):
    def test_ota(self):
        design = project(OTA)
        layout = db.Layout()
        layout.read(str(design.layout))
        routes = extract(db, layout, design)
        self.assertEqual(len(design.circuit.devices), 10)
        self.assertEqual(sum(len([p for p in r.evidence if p.startswith("X_")])
                             for r in routes.values()), 25)
        self.assertEqual({name: len(r.shapes) for name, r in routes.items()}, {
            "VDD": 145, "0": 178, "VBIASP2": 13, "VBIASP1": 7, "VBIASN": 7,
            "VINP": 10, "VINN": 10, "VOUTP": 23, "VOUTN": 20, "ID": 27,
            "NET06": 36, "NET012": 35, "NET014": 42, "NET8": 42, "NET10": 99})
        for point, net, crossed in [(db.DPoint(.4, 4.452), "NET06", "VOUTN"),
                                     (db.DPoint(1.04, 4.368), "NET012", "VOUTP")]:
            self.assertEqual(at_point(routes, point), sorted([net, crossed]))
            self.assertEqual(at_point(routes, point, layout.find_layer(15, 0)), [net])
            self.assertEqual(at_point(routes, point, layout.find_layer(13, 0)), [crossed])
        self.assertEqual({n for n, *_ in make_drawing(design).labels}, set(routes))
