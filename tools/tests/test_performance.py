import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from tools import character_motion as motion, performance as perf, pose_capture, local_cut


class PerformanceTests(unittest.TestCase):
    def test_gestures_both_directions(self):
        for name in perf.GESTURES:
            for face in (-1, 1):
                actor = dict(origin=[480, 436], face=face, gestures=[[0, 24, name]])
                frames = motion.solve({"actors": {"A": actor}}, {"A": {}}, 25)
                wrists = [f["actors"]["A"]["joints"]["hand"] for f in frames]
                self.assertEqual(wrists[0], wrists[-1])
                self.assertNotEqual(wrists[0], wrists[12])

    def test_hold_after_final_key(self):
        for t in (5, 20):
            self.assertEqual(motion.sample([[0, 1], [5, 2]], t), [2])

    def test_bad_schedule(self):
        for entries in ([[0, 4, "think"], [4, 7, "duck"]], [[0, 10, "think"]], [[0, 2, "typo"]]):
            with self.assertRaises(ValueError):
                perf.timeline({"gestures": entries}, 10)

    def test_expression_blends_from_neutral(self):
        frames = perf.timeline({"expressions": [[2, "happy"]]}, 6)
        self.assertEqual(frames[1]["expression"], perf.FACES["neutral"])
        self.assertEqual(frames[5]["expression"], perf.FACES["happy"])
        self.assertLess(frames[3]["expression"][2], 5)

    def test_speech_intervals(self):
        cue = dict(start=0.125, end=0.375, value="D")
        self.assertEqual(perf.visemes({"mouthCues": [cue]}, 4, 4), list("DXXX"))
        with self.assertRaises(ValueError):
            perf.visemes({"mouthCues": [cue, cue]}, 4, 4)

    def test_speech_is_render_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name, obj in (
                ("scene", {"actors": {"A": {"origin": [480, 436]}}}),
                ("cast", {"A": {}}),
                ("speech", {"mouthCues": [dict(start=0, end=0.5, value="D")]}),
            ):
                (folder / name).write_text(json.dumps(obj))
            take = dict(src="scene", cast="cast", speech={"A": "speech"}, route="puppet")
            self.assertIn("speech", local_cut.sources({"take": take, "id": "test"}))
            frames, _ = motion.load_take(folder, take, 24, 24)
            self.assertEqual([f["actors"]["A"]["viseme"] for f in frames], list("D" * 12 + "X" * 12))

    def test_pose_retarget(self):
        points = [[0, 0] for _ in range(33)]
        points[11] = points[12] = [0, -85]
        points[15] = [300, -85]
        points[27] = [0, 300]
        fitted = pose_capture.fit(points, [0, 0], 1)
        actor = {k: [[0, *v]] for k, v in fitted.items()}
        actor["origin"] = [480, 436]
        f = motion.solve({"actors": {"A": actor}}, {"A": {}}, 2)[0]
        self.assertEqual(f["actors"]["A"]["joints"]["hand"], [642, 241])

    @unittest.skipUnless(
        importlib.util.find_spec("numpy") and importlib.util.find_spec("PIL"), "optional cutout libraries"
    )
    def test_transparent_split(self):
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            im = Image.new("RGBA", (200, 200))
            pen = ImageDraw.Draw(im)
            for box in [(80, 0, 120, 110), (0, 44, 199, 56), (80, 110, 94, 199), (106, 110, 120, 199)]:
                pen.rectangle(box, fill="red")
            im.save(folder / "test.png")
            pose_capture.split(folder / "test.png", None, folder, "A")
            parts = json.loads((folder / "skins.json").read_text())["A"]
            self.assertEqual(len(parts), 8)
            for path in parts.values():
                with Image.open(folder / path) as tile:
                    self.assertTrue(tile.getbbox())
