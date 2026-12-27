"""Exercise director projects without renderers, credentials or active studio projects."""
import argparse
import csv
import io
from pathlib import Path
import shutil
import tempfile
import unittest

from tools import director, production_engine as engine, studio_hub as hub


class DirectorTests(unittest.TestCase):
    def setUp(self):
        base = hub.ROOT / ".cache/tests"
        base.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ("hub/catalog.json", "projects/production-profile.json"):
            (self.root / name).parent.mkdir(exist_ok=True)
            shutil.copyfile(hub.ROOT / name, self.root / name)
        for name in ("hub/director", "templates/content-project"):
            shutil.copytree(hub.ROOT / name, self.root / name)
        parser = argparse.ArgumentParser()
        director.register(parser.add_subparsers(), hub.FORMATS)
        self.parse = parser.parse_args
        self.plan = director.read(self.root / "hub/director/example.json")
        self.folder = self.root / "projects/test"
        self.args = ["direct", "test", "--prompt", "Someone buzzes at midnight."]

    def run_direct(self, *options):
        return director.intake(self.root, self.parse([*self.args, *options]), hub.new_project)

    def create(self):
        self.run_direct("--studio", "anime", "--format", "short-form",
                        "--set", "angle=Stay with Mira", "--create")
        engine.save_manifest(self.folder / "production.json", self.plan)
        (self.folder / "script.md").write_text("Intercom buzzes. Mira answers.")

    def approve(self):
        engine.record_gate(self.root, "test", "script", "submit", "v1", ["script.md"], "")
        engine.record_gate(self.root, "test", "script", "approve", "v1", [], "Fixture decision")

    def test_ask_before_writing_and_studio_coverage(self):
        self.assertEqual(len(self.run_direct()["questions"]), 2)
        with self.assertRaises(ValueError):
            self.run_direct("--studio", "anime", "--format", "short-form", "--create")
        studios, craft = director.library(self.root)
        for key, studio in studios.items():
            result = self.run_direct("--studio", key, "--format", "long-form")
            self.assertEqual(result["workflow"], studio["workflow"])
            self.assertEqual(result["questions"][0]["options"], studio["options"])
        self.assertFalse(self.folder.exists())
        self.assertIn("animation", director.lookup(self.root, "animation", False))
        self.assertIn("dolly-zoom", craft["move"])
        self.assertNotIn("/*DATA*/null", Path(director.lookup(self.root, "", True)).read_text(encoding="utf-8"))

    def test_chapter_and_settings(self):
        path = self.root / "chapter.txt"
        path.write_text("Mira hears a buzz.\n\nThe apartment is empty.", encoding="utf-8")
        self.args = ["direct", "test", "--file", str(path)]
        opts = ["--studio", "drama", "--format", "short-form", "--set", "angle=Visitor",
                "--set", "aspect=16:9", "--set", "language=Hindi", "--create"]
        self.run_direct(*opts)
        self.assertEqual(path.read_text(), (self.folder / "private/source.txt").read_text())
        spec = director.read(self.folder / "production.json")["spec"]
        self.assertEqual((spec["aspect"], spec["language"]), ("16:9", "Hindi"))
        self.assertEqual(hub.status(self.root, "test")["director"]["studio"], "drama")
        with self.assertRaises(ValueError):
            self.run_direct(*opts)

    def test_bad_shots(self):
        for field, value in (("id", "H01"), ("cue", 108), ("in", 71), ("in", 73),
                             ("enter", {}), ("exit", None), ("sound", ""), ("camera", [])):
            shot = self.plan["shots"][1]
            old = shot[field]
            shot[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                director.validate(self.plan)
            shot[field] = old
        shot["enter"]["P1"] = "on floor"
        with self.assertRaisesRegex(ValueError, "continuity jump"):
            director.validate(self.plan)
        shot["bridge"] = "Time cut to the dropped handset."
        director.validate(self.plan)
        del self.plan["canon"]["P1"]
        with self.assertRaisesRegex(ValueError, "unresolved reference"):
            director.validate(self.plan)

    def test_fractional_timeline(self):
        self.plan["spec"]["fps"] = "24000/1001"
        rows, packets = director.compile_plan(self.plan, director.library(self.root)[1])
        parsed = list(csv.DictReader(io.StringIO(rows)))
        self.assertEqual(float(parsed[-1]["end_seconds"]), 8.008)
        self.assertEqual(parsed[0]["end_seconds"], parsed[1]["start_seconds"])
        self.assertIn("local frame 12", packets["packets"][1]["motion"])

    def test_script_gate_and_cut_invalidation(self):
        self.create()
        with self.assertRaisesRegex(ValueError, "sign-off"):
            director.shots(self.root, "test", True)
        self.approve()
        self.assertEqual(director.shots(self.root, "test", True)["shots"], 3)
        self.assertTrue((self.folder / "build/review.html").is_file())
        cut = self.folder / "cut.test"
        cut.write_text("fixture")
        engine.record_gate(self.root, "test", "final-cut", "submit", "v1", [cut.name], "")
        self.plan["shots"][0]["sound"] = "Updated rain"
        engine.save_manifest(self.folder / "production.json", self.plan)
        self.assertEqual(hub.status(self.root, "test")["editorial_gates"]["final-cut"]["state"], "stale")
        with self.assertRaisesRegex(ValueError, "export"):
            engine.record_gate(self.root, "test", "final-cut", "submit", "v2", [cut.name], "")
        director.shots(self.root, "test", True)
        (self.folder / "script.md").write_text("Revised dialogue")
        with self.assertRaisesRegex(ValueError, "sign-off"):
            director.shots(self.root, "test", True)

    def test_keep_hand_edits(self):
        self.create()
        self.approve()
        director.shots(self.root, "test", True)
        path = self.folder / "direction.csv"
        path.write_text("My manual changes")
        with self.assertRaisesRegex(ValueError, "manual edits"):
            director.shots(self.root, "test", True)
        self.assertEqual(path.read_text(), "My manual changes")
