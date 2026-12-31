"""Exercise director projects without renderers, credentials or active studio projects."""
import argparse
import csv
import io
from pathlib import Path
import shutil
import tempfile
import unittest

from tools import local_cut, director, production_engine as engine, studio_hub as hub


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
        with self.assertRaisesRegex(ValueError, "delivery"):
            engine.record_gate(self.root, "test", "final-cut", "submit", "v1", [cut.name], "")
        self.plan["shots"][0]["sound"] = "Updated rain"
        engine.save_manifest(self.folder / "production.json", self.plan)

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

    def setup_local(self):
        self.create()
        self.approve()
        self.plan["delivery"] = {"size": [90, 160], "audio": "silent", "proof": "H02"}
        for shot in self.plan["shots"]:
            shot["take"] = {"route": "still", "need": "hold", "src": "a.png"}
        self.plan["shots"][1]["take"] = {"route": "frames", "need": "motion",
                                         "frames": ["a.png", "b.png"] * 18}

    def export(self):
        engine.save_manifest(self.folder / "production.json", self.plan)
        director.shots(self.root, "test", True)

    def produce(self, *args):
        return local_cut.execute(self.root, "test", *args)

    def test_incompatible_route_and_invalid_source(self):
        self.setup_local()
        self.plan["shots"][0]["take"]["need"] = "performance"
        self.export()
        with self.assertRaisesRegex(ValueError, "cannot deliver"):
            self.produce("plan")
        self.plan["shots"][0]["take"].update(need="hold", src="../outside.png")
        self.export()
        with self.assertRaisesRegex(ValueError, "relative project"):
            self.produce("plan")

    def media(self):
        if not local_cut.capabilities()["routes"]["layers"]["available"]:
            self.skipTest("Needs FFmpeg, FFprobe and Pillow")
        from PIL import Image
        for name, color in (("a", "red"), ("b", "blue"), ("part", "white")):
            Image.new("RGB", (24, 24) if name == "part" else (90, 160), color).save(self.folder / (name + ".png"))

    def test_local_cut(self):
        self.setup_local()
        self.media()
        self.plan["spec"]["fps"] = "24000/1001"
        self.export()
        with self.assertRaisesRegex(ValueError, "Render H02"):
            self.produce("render", "H01")
        result = self.produce("render", "H02")
        self.assertTrue((self.folder / result["cue_strip"]).is_file())
        with self.assertRaisesRegex(ValueError, "Review H02"):
            self.produce("render", "H01")
        self.produce("review", "H02", "Color changes on cue.")
        self.assertEqual(self.produce("batch")["reused"], 1)
        self.assertEqual(self.produce("batch")["reused"], 3)
        for key in ("H01", "H03"):
            self.produce("review", key, "Intentional red hold.")
        self.produce("assemble")
        engine.record_gate(self.root, "test", "final-cut", "submit", "v1", [local_cut.MASTER], "")
        from tools.dashboard import project_cuts
        cuts = project_cuts(self.root, self.folder, director.read(self.folder / "project.json"))
        self.assertEqual(len(cuts), 4)
        self.assertEqual(next(iter(cuts.values())).name, "master.mp4")

        def state():
            return hub.status(self.root, "test")["editorial_gates"]["final-cut"]["state"]
        self.assertEqual(state(), "awaiting-signoff")
        (self.folder / "a.png").write_bytes(b"replaced")
        self.assertEqual(state(), "stale")
        with self.assertRaisesRegex(ValueError, "Stale take"):
            self.produce("assemble")

    def test_layer_clip_audio_and_freeze(self):
        import wave
        self.setup_local()
        self.media()
        with wave.open(str(self.folder / "mix.wav"), "wb") as mix:
            mix.setparams((1, 2, 48000, 0, "NONE", "NONE"))
            mix.writeframes(bytes(48000 * 2 * 8))
        self.plan["delivery"]["audio"] = "mix.wav"
        self.plan["shots"][1]["take"] = {"route": "layers", "need": "performance", "layers": [
            {"src": "a.png", "keys": [[0, 45, 80, 0]]},
            {"src": "part.png", "keys": [[0, 15, 80, 0], [35, 75, 80, 90]]}]}
        self.plan["shots"][0]["take"] = {"route": "clip", "need": "motion", "src": "source.mp4"}
        self.export()
        path = self.produce("render", "H02")["file"]
        self.produce("review", "H02", "Part crosses center.")
        local_cut.run("ffmpeg", "-stream_loop", "1", "-i", self.folder / path,
                      "-c", "copy", self.folder / "source.mp4")
        for key in ("H01", "H03"):
            self.produce("render", key)
            self.produce("review", key, "Timing checked.")
        self.produce("assemble")
        (self.folder / local_cut.MASTER).write_bytes(b"wrong cut")
        with self.assertRaisesRegex(ValueError, "Conform changed"):
            engine.record_gate(self.root, "test", "final-cut", "submit", "v1", [local_cut.MASTER], "")
        self.plan["shots"][1]["take"]["layers"][1]["keys"].pop()
        self.export()
        with self.assertRaisesRegex(ValueError, "No visible change"):
            self.produce("render", "H02")

    def auto_plan(self, candidates):
        self.setup_local()
        self.media()
        self.plan["shots"][1]["take"] = {"route": "auto", "need": "motion", "candidates": candidates}
        self.export()

    @staticmethod
    def exposures(first="a", second="b"):
        return {"route": "frames", "frames": [first+".png", second+".png"] * 18}

    def test_unavailable_bloodshot_and_failed_render(self):
        from unittest.mock import patch
        with patch.dict("os.environ", {"STUDIO_BLOODSHOT_BINARY": "",
                                       "STUDIO_BLOODSHOT_ROOT": str(self.root / "not-installed")}):
            self.auto_plan([{"route": "bloodshot", "film": "needle", "src": "needle.blood"},
                            self.exposures("a", "a"), self.exposures()])
            result = self.produce("render", "H02")
            attempts = result["routing"]["attempts"]
            self.assertIn("STUDIO_BLOODSHOT_BINARY", attempts[0]["reason"])
            self.assertIn("No visible change", attempts[1]["reason"])
            self.assertEqual(attempts[-1]["checks"]["changed_pairs"], 35)
            self.produce("review", "H02", "Alternating exposures visible.")
            self.produce("batch")
            self.assertTrue((self.folder / "build/local/attempts-1.json").exists())

    def test_benchmark_cache_and_preference(self):
        self.auto_plan([self.exposures(), self.exposures("b", "a")])
        result = self.produce("benchmark", "H02")
        self.assertEqual(len(result["attempts"]), 2)
        self.assertFalse((self.folder / local_cut.files(1)[0]).exists())
        stats = next((self.folder / "build/local").glob("bench-*.json"))
        entries = director.read(stats)
        entries["0"]["seconds"], entries["1"]["seconds"] = 20, 1
        engine.save_manifest(stats, entries)
        output = self.produce("render", "H02")
        self.assertEqual(output["routing"]["attempts"][0]["index"], 1)
        self.produce("review", "H02", "Blue first.")
        self.produce("benchmark", "H02")
        self.produce("batch")

    def test_no_downgrade_and_resource_floor(self):
        self.auto_plan([{"route": "still", "src": "a.png"}])
        with self.assertRaisesRegex(ValueError, "cannot deliver motion"):
            self.produce("plan")
        self.plan["shots"][1]["take"]["candidates"] = [dict(self.exposures(), min_vram_mb=10**9)]
        self.export()
        with self.assertRaisesRegex(ValueError, "vram"):
            self.produce("render", "H02")

    def test_local_vision_is_advisory(self):
        from unittest.mock import patch
        import json
        self.auto_plan([self.exposures(), self.exposures("b", "a")])
        with patch.dict("os.environ", {"STUDIO_VISION_MODEL": "fixture", "STUDIO_VISION_RETRY": "1"}), \
                patch("tools.shot_review.http.client.HTTPConnection") as client:
            response = client.return_value.getresponse.return_value
            response.status = 200
            response.read.side_effect = [json.dumps({"response": json.dumps(
                dict(verdict=v, evidence="test frames"))}) for v in ("revise", "pass", "uncertain")]
            out = self.produce("render", "H02")
            self.assertEqual(out["routing"]["attempts"][-1]["index"], 1)
            self.assertEqual(self.produce("assess", "H02")["verdict"], "uncertain")
            self.assertEqual(client.call_args.args, ("127.0.0.1", 11434))
            with self.assertRaisesRegex(ValueError, "Unresolved model assessment"):
                self.produce("batch")

    def test_puppet_review_stales_when_cast_changes(self):
        self.setup_local()
        self.media()
        self.plan["delivery"]["size"] = [360,640]
        self.plan["shots"][1]["take"] = {"route":"puppet","need":"performance",
                                         "src":"walk.json","cast":"cast.json"}
        engine.save_manifest(self.folder/"walk.json",{"actors":{"A":{"origin":[420,436],"motion":"walk"}}})
        engine.save_manifest(self.folder/"cast.json",{"A":{"shell":"#ff8060"}})
        self.export()
        self.produce("render","H02")
        self.produce("review","H02","Walk cycle inspected.")
        engine.save_manifest(self.folder/"cast.json",{"A":{"shell":"#00ff00"}})
        with self.assertRaisesRegex(ValueError,"Stale take"):
            self.produce("batch")
