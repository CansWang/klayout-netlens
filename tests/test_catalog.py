import contextlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from netlens import catalog, cli

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/inverter/routing.gds"


class Catalog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = self.base / "checkout"
        self.repo.mkdir()
        shutil.copy(ROOT / ".gitignore", self.repo)
        (self.repo / "pyproject.toml").touch()
        (self.repo / "profiles").symlink_to(ROOT / "profiles")
        self.run = self.base / "other run"
        self.run.mkdir()
        self.gds = self.run / "sample.gds"
        shutil.copy(EXAMPLE, self.gds)
        self.original = self.gds.read_bytes()
        checkout = patch.object(catalog, "CHECKOUT", self.repo)
        checkout.start()
        self.addCleanup(checkout.stop)

    def invoke(self, *args, error=False):
        output = io.StringIO()
        with patch("sys.argv", ["netlens", *map(str, args)]), contextlib.redirect_stdout(output), \
                contextlib.redirect_stderr(output):
            if error:
                with self.assertRaises(SystemExit) as exc:
                    cli.main()
                self.assertEqual(exc.exception.code, 2)
            else:
                self.assertIn(cli.main(), (0, None))
        return output.getvalue()

    def test_pdk_required(self):
        self.assertIn("--pdk", self.invoke("add", self.gds, error=True))
        self.invoke("add", self.gds, "--pdk", "invalid", error=True)
        self.assertIn("align_example", self.invoke("profiles"))
        self.assertFalse(catalog.root().exists())

    def test_layout_only(self):
        self.invoke("add", self.gds, "--pdk", ROOT / "profiles/template")
        layout = catalog.target("sample")
        self.assertEqual(layout.readlink(), self.gds)
        tech = layout.with_name("technology.lyt")
        self.assertIn("1/0,2/0,3/0", [e.text for e in ET.parse(tech).iter("connection")])
        self.assertIn("sample\ttemplate\tlayout\tready", self.invoke("list"))
        self.invoke("open", "sample", "--check", error=True)
        with patch("os.execvpe", return_value=None) as launch:
            self.invoke("open", "sample", "--klayout", "viewer")
            self.assertEqual(launch.call_args.args[1], ["viewer", "-ne", "-t", "-nn", str(tech), str(layout)])

    def test_relative_add_outside_checkout(self):
        old = Path.cwd()
        try:
            os.chdir(self.run)
            self.invoke("add", "sample.gds", "--name", "my inv", "--pdk", "template",
                        "--template", EXAMPLE.with_name("project.json"))
            os.chdir(self.base)
            self.assertIn("OUT matched", self.invoke("open", "my inv", "--check"))
            with patch("os.execvpe", return_value=None) as launch:
                self.invoke("open", "my inv")
                path = launch.call_args.args[2]["NETLENS_PROJECT"]
                self.assertEqual(Path(path), catalog.directory("my inv") / "project.json")
            self.invoke("remove", "my inv")
        finally:
            os.chdir(old)
        self.assertEqual(self.gds.read_bytes(), self.original)
        self.assertTrue((ROOT / "profiles/template/layers.json").exists())

    def test_adjacent_and_conflicts(self):
        self.invoke("add", EXAMPLE, "--pdk", "template")
        self.invoke("add", EXAMPLE, "--pdk", "template")
        self.assertIn("OUT matched", self.invoke("open", "routing", "--check"))
        self.invoke("add", EXAMPLE, "--pdk", "align_example", error=True)
        self.invoke("add", self.gds, "--pdk", "template", "--name", "routing", error=True)
        self.assertEqual((catalog.directory("routing") / "layout.gds").readlink(), EXAMPLE)

    def test_broken_links(self):
        self.invoke("add", self.gds, "--pdk", "template")
        self.gds.rename(self.run / "moved.gds")
        self.assertIn("Missing GDS", self.invoke("list"))
        self.invoke("open", "sample", error=True)
        self.invoke("remove", "sample")
        self.assertFalse(catalog.directory("sample").exists())

    def test_remove_guards(self):
        self.invoke("add", self.gds, "--pdk", "template")
        self.invoke("remove", "../other run", error=True)
        catalog.directory("redirect").symlink_to(self.run)
        self.invoke("remove", "redirect", error=True)
        extra = catalog.directory("sample") / "notes"
        extra.write_text("keep")
        self.invoke("remove", "sample", error=True)
        self.assertEqual(extra.read_text(), "keep")
        self.assertTrue(catalog.target("sample").is_symlink())
        self.assertEqual(self.gds.read_bytes(), self.original)

    def test_git_privacy(self):
        def git(*args):
            return subprocess.check_output(["git", "-C", str(self.repo), *args], text=True)
        git("init", "-q")
        self.invoke("add", EXAMPLE, "--pdk", "template")
        self.invoke("add", self.gds, "--pdk", "template")
        git("add", "-A")
        self.assertIn(".gitignore", git("ls-files"))
        self.assertEqual(git("ls-files", "--", ".netlens"), "")
        self.assertIn(".netlens/", git("status", "--ignored", "--short"))

    def test_upgrade_and_update(self):
        self.invoke("add", self.gds, "--pdk", "template")
        self.invoke("add", self.run / "../other run/sample.gds", "--pdk", "template")
        self.invoke("add", self.gds, "--pdk", "template", "--template", EXAMPLE.with_name("project.json"))
        self.assertIn("OUT matched", self.invoke("open", "sample", "--check"))
        self.invoke("add", self.gds, "--pdk", "template")
        manifest = catalog.target("sample")
        prior = manifest.read_bytes()
        self.invoke("update", "sample", "--circuit", self.run / "missing", error=True)
        self.assertEqual(manifest.read_bytes(), prior)
        self.invoke("update", "sample", "--top", "INV")
        manifest.write_text(manifest.read_text().replace("Inverter", "Custom"))
        self.assertIn("Local edits", self.invoke("update", "sample", error=True))
        self.assertIn("Custom", manifest.read_text())

    def test_run_names(self):
        self.invoke("add", self.gds, "--pdk", "template")
        for parent, expected in (("a/job", "sample-job"), ("b/job", "sample-job-2")):
            other = self.base / parent / self.gds.name
            other.parent.mkdir(parents=True)
            shutil.copy(self.gds, other)
            self.invoke("add", other, "--pdk", "template")
            self.assertEqual(catalog.target(expected).readlink(), other)
        self.invoke("remove", "sample")
        self.assertIn("sample-job-2", self.invoke("add", other, "--pdk", "template"))
        self.assertEqual(catalog.target("sample-job-2").readlink(), other)

    def test_refresh_provenance(self):
        template = self.run / "custom.json"
        template.write_text(EXAMPLE.with_name("project.json").read_text())
        self.invoke("add", self.gds, "--pdk", "template", "--template", template,
                    "--circuit", EXAMPLE.with_name("inverter.sp"))
        self.assertIn(str(template), self.invoke("info", "sample"))
        template.write_text(template.read_text().replace("Inverter", "Revision B"))
        self.invoke("update", "sample")
        self.assertIn("Revision B", catalog.target("sample").read_text())

    def test_adjacent_discovery(self):
        generic = self.run / "project.json"
        for text in ("not json", '{"layout":"sample.gds","tool":"other"}'):
            generic.write_text(text)
            self.invoke("add", self.gds, "--pdk", "template")
            self.assertEqual(catalog.target("sample").name, "layout.gds")
            self.invoke("remove", "sample")
        sidecar = self.run / "sample.gds.netlens.json"
        sidecar.write_text(EXAMPLE.with_name("project.json").read_text().replace("routing.gds","sample.gds"))
        shutil.copy(EXAMPLE.with_name("inverter.sp"), self.run)
        self.invoke("add", self.gds, "--pdk", "template")
        self.assertIn(str(sidecar), self.invoke("info", "sample"))

    def test_formats(self):
        import gzip
        import klayout.db as db
        from netlens.link import link_layout
        layout = db.Layout()
        layout.read(str(self.gds))
        oasis = self.run / "example.oas"
        layout.write(str(oasis))
        for ext in (".GDS2", ".gds.gz", ".oas", ".oasis", ".oas.gz"):
            with self.subTest(ext=ext):
                path = self.run / ("layout" + ext)
                data = oasis.read_bytes() if ext.startswith(".o") else self.original
                path.write_bytes(gzip.compress(data) if ext.endswith(".gz") else data)
                self.invoke("add", path, "--pdk", "template")
                for link in (catalog.target("layout"), link_layout(path, self.base / ext)):
                    readback = db.Layout()
                    readback.read(str(link))
                    self.assertEqual(readback.top_cell().name, "INV")
                self.invoke("remove", "layout")

    def test_deleted_link_message(self):
        from netlens.link import link_layout
        manifest = link_layout(self.gds, self.base / "links", template=EXAMPLE.with_name("project.json"))
        self.gds.unlink()
        message = self.invoke("--check", manifest, error=True)
        self.assertIn("sample.gds", message)
        self.assertNotIn("Traceback", message)
