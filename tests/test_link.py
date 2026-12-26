import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from netlens.link import link_layout, main
from netlens.model import project


ROOT = Path(__file__).resolve().parents[1]
INV = ROOT / "examples/inverter"
OTA = ROOT / "examples/telescopic_ota"


class Workspace(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name) / "private workspace"
        self.source = Path(tmp.name) / "source run" / "live layout.gds"
        self.source.parent.mkdir()
        self.source.symlink_to(INV / "routing.gds")

    def test_live_link(self):
        linked = link_layout(self.source, self.work)
        self.assertTrue(linked.is_symlink())
        self.assertEqual(linked.readlink(), self.source)
        self.assertEqual(link_layout(self.source, self.work), linked)
        self.source.unlink()
        self.source.symlink_to(OTA / "TELESCOPIC_OTA_0.gds")
        self.assertEqual(linked.resolve(), OTA / "TELESCOPIC_OTA_0.gds")

    def test_adjacent(self):
        target = link_layout(OTA / "TELESCOPIC_OTA_0.gds", self.work)
        design = project(target)
        self.assertEqual(len(design.circuit.nets), 15)
        self.assertTrue((target.parent / design.config["layout"]).is_symlink())
        self.assertEqual(design.source, OTA / "align")

    def test_template(self):
        options = dict(name="design", template=INV / "project.json",
                       circuit=INV / "inverter.sp", profile=ROOT / "profiles/template", top="INV")
        target = link_layout(self.source, self.work, **options)
        self.assertEqual(project(target).layout, INV / "routing.gds")
        self.assertEqual(target, link_layout(self.source, self.work, **options))
        data = json.loads(target.read_text())
        data["name"] = "my changes"
        target.write_text(json.dumps(data))
        with self.assertRaises(FileExistsError):
            link_layout(self.source, self.work, **options)
        self.assertEqual(json.loads(target.read_text()), data)

    def test_no_clobber(self):
        with self.assertRaises(ValueError):
            link_layout(self.source, self.work, name="../unsafe")
        with self.assertRaises(ValueError):
            link_layout(self.work / "missing.gds", self.work)
        link_layout(self.source, self.work, name="existing")
        with self.assertRaises(FileExistsError):
            link_layout(INV / "routing.gds", self.work, name="existing")
        (self.work / "redirect").symlink_to(self.source.parent)
        with self.assertRaises(FileExistsError):
            link_layout(self.source, self.work, name="redirect")
        with self.assertRaises(FileNotFoundError):
            link_layout(self.source, self.work, name="invalid",
                        template=INV / "project.json", circuit=self.work / "missing.sp")
        self.assertFalse((self.work / "invalid").exists())

    def test_launch(self):
        with patch.dict(os.environ, XDG_DATA_HOME=str(self.work), NETLENS_KLAYOUT="my-klayout"):
            with patch("sys.argv", ["netlens-link", str(self.source), "--open"]), patch("os.execvp") as run:
                main()
                run.assert_called_once_with("my-klayout", [
                    "my-klayout", "-ne", "-t", str(self.work / "netlens/live layout/live layout.gds")])
            with patch("sys.argv", ["netlens-link", str(INV / "routing.gds"), "--open"]), patch("os.execv") as run:
                main()
                self.assertEqual(run.call_args.args[1][1:], [
                    "-m", "netlens.cli", str(self.work / "netlens/routing/project.json")])

    def test_legacy_upgrade(self):
        link_layout(self.source, self.work)
        cfg = INV / "project.json"
        manifest = link_layout(self.source, self.work, template=cfg)
        self.assertEqual(link_layout(self.source, self.work), manifest)
        old = manifest.read_bytes()
        link_layout(self.source, self.work, template=cfg, top="NEW", update=True)
        self.assertEqual(manifest.with_suffix(".json.bak").read_bytes(), old)
        self.assertEqual(project(manifest).config["top"], "NEW")

    def test_same_stem(self):
        other = self.source.parent.parent / self.source.name
        other.symlink_to(self.source)
        self.assertNotEqual(link_layout(other, self.work), link_layout(self.source, self.work))
