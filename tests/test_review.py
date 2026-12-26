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


    def test_x_model(self):
        text = "XM1 dr gate src bulk foundry_n w=1"
        parsed = self.read(text, models={"FOUNDRY_N": "NMOS"})
        self.assertEqual(parsed.devices["", "XM1"], ("NMOS", dict(D="dr", G="gate", S="src", B="bulk")))
        with self.assertRaisesRegex(ValueError, "four transistor"):
            self.read("X1 dr gate src foundry_n", models={"foundry_n": "NMOS"})
        with self.assertRaisesRegex(ValueError, "Unknown subcircuit"):
            self.read(text)
        with self.assertRaisesRegex(ValueError, "terminal order"):
            self.read(text, models={"foundry_n": {"kind": "NMOS", "pins": "DGSS"}})

    def test_profile_order(self):
        from netlens.model import project
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            for file in ("layers.json", "connectivity.json"):
                (base / file).symlink_to(ROOT / "profiles/template" / file)
            (base / "spice_models.json").write_text('{"pf": {"kind":"PMOS", "pins":"SGDB"}}')
            (base / "x.sp").write_text("X1 s g d b pf")
            manifest = base / "project.json"
            manifest.write_text(json.dumps(dict(name="test", technology=".", top="test", layout="x.gds",
                                                circuit=dict(format="spice", path="x.sp"))))
            self.assertEqual(project(manifest).circuit.devices["", "X1"][1]["D"], "d")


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

    def test_label_clues(self):
        texts = self.top.shapes(self.layout.find_layer(3, 4))
        texts.clear()
        texts.insert(self.db.Text("out", 4825, 3175))
        route = self.extract()["OUT"]
        self.assertEqual(route.status, "unmapped")
        self.assertIn("case: out", route.hints[0])
        self.project.layers["M2_TEXT"] = [33, 4]
        self.assertIn("Absent label layers", self.extract()["OUT"].hints[0])

    def test_child_clue(self):
        wrapper = self.layout.create_cell("WRAP")
        wrapper.insert(self.db.CellInstArray(self.top.cell_index(), self.db.Trans()))
        self.project.config["top"] = "WRAP"
        route = self.extract()["OUT"]
        self.assertIn("child INV", route.hints[0])
        self.assertEqual(route.status, "unmapped")

    def test_anchor_errors(self):
        for patch, msg in [({"net": "OUTT"}, "unknown net OUTT"), ({"layer": "M9"}, "unknown layer M9"),
                           ({"xy_um": [1]}, "finite numbers")]:
            self.project.config["anchors"] = [dict({"net": "OUT", "layer": "M2", "xy_um": [0, 0]}, **patch)]
            with self.subTest(msg=msg), self.assertRaisesRegex(ValueError, msg):
                self.extract()

    def test_project_errors(self):
        from netlens.model import project
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "project.json"
            cfg = json.loads((INV / "project.json").read_text())
            path.write_text(json.dumps(dict(cfg, routing_veiw=True)))
            with self.assertRaisesRegex(ValueError, "Did you mean routing_view"):
                project(path)
            del cfg["technology"]
            path.write_text(json.dumps(cfg))
            with self.assertRaisesRegex(ValueError, "project.json: missing technology"):
                project(path)


class InstallerReview(unittest.TestCase):
    def test_missing_tool(self):
        import subprocess
        script = (ROOT / "tools/rocky-local").read_text()
        start = script.index("required=(")
        end = script.index("mkdir -p", start)
        with TemporaryDirectory() as tmp:
            for missing in ("rpm2archive", "sha256sum", "tar", "curl"):
                with self.subTest(tool=missing):
                    env = {"PATH": tmp}
                    for tool in ("rpm2archive", "sha256sum", "tar", "curl"):
                        path = Path(tmp) / tool
                        path.unlink(missing_ok=True)
                        if tool != missing:
                            path.symlink_to("/bin/true")
                    result = subprocess.run(["/bin/bash", "-ec", script[start:end]], env=env,
                                            text=True, capture_output=True)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("Missing required tool: " + missing, result.stderr)
                    if missing == "curl":
                        subprocess.run(["/bin/bash", "-ec", script[start:end]], check=True,
                                       env=dict(env, NETLENS_RPMS=tmp))
