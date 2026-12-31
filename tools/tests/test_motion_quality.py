from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import importlib.util
import tempfile
import unittest
import shutil
from tools import keyframes, local_cut, motion_quality as q


class Timing(unittest.TestCase):
    def test_rates(self):
        self.assertEqual(q.cadence(12, "auto"), (24, 2))
        self.assertEqual(q.cadence(16, "auto"), (32, 2))
        self.assertEqual(q.cadence(30, "auto"), (30, 1))
        self.assertEqual(q.cadence("12000/1001", "auto"), (Fraction(24000, 1001), 2))
        with self.assertRaises(ValueError):
            q.cadence(24, 16)


@unittest.skipUnless(
    importlib.util.find_spec("numpy") and importlib.util.find_spec("PIL"), "review dependencies"
)
class Quality(unittest.TestCase):
    def setUp(self):
        from PIL import Image

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d = Path(temp.name)
        self.images = []
        for n, color in enumerate(("black", "white", "gray")):
            p = self.d / f"{n}.png"
            Image.new("RGB", (64, 64), color).save(p)
            self.images.append(p)
        self.a, self.b, self.mid = map(q.thumbnail, self.images)

    def test_flash_freeze(self):
        a, b, _ = self.images
        out = q.audit([a] * 8 + [b, a], "natural", 12)
        self.assertEqual(out["cuts"], [8, 9])
        self.assertEqual(out["freezes"], [0])
        self.assertEqual(out["flicker"], [8])

    def test_risks(self):
        self.assertEqual(q.artifacts(self.a, self.mid, self.b), "double_exposure")
        self.assertEqual(q.artifacts(self.a, self.a, self.b), "stuck")
        self.assertEqual(q.artifacts(self.a, self.b, self.mid), "flash")

    def test_local_switch(self):
        from PIL import Image, ImageDraw

        a, b, m = self.images
        pic = Image.new("RGB", (64, 64))
        ImageDraw.Draw(pic).rectangle((9, 10, 24, 26), fill="white")
        pic.save(b)
        self.assertGreater(q.protect_switch([a, a, b, b], 1, [m]), 0)
        with Image.open(m) as frame:
            self.assertEqual(frame.getpixel((15, 15)), (0, 0, 0))
            self.assertEqual(frame.getpixel((50, 50)), (128, 128, 128))

    def test_reject_interval(self):
        from PIL import Image

        a, b, m = self.images
        Image.new("RGB", (64, 64), (22, 22, 22)).save(b)
        args = SimpleNamespace(
            keys=[a, b],
            source_fps=6,
            fps=24,
            factor=4,
            style="natural",
            engine="auto",
            weights="rife",
            fresh=False,
        )
        with (
            patch.object(keyframes, "plan", return_value="flow"),
            patch.object(keyframes.shot_engines, "hardware", return_value={}),
            patch.dict("sys.modules", cv2=SimpleNamespace(__version__="test")),
            patch.object(keyframes, "flow", side_effect=lambda left, right, out: shutil.copyfile(left, out)),
            patch.object(local_cut, "run"),
            patch.object(local_cut, "verify", return_value={}),
        ):
            report = keyframes.generate(self.d, args, self.d, self.d / "result.mp4")
        self.assertEqual(report["rejected"], {"0": "stuck"})
        self.assertEqual(len(list((self.d / "sequence").glob("*.png"))), 8)

    @unittest.skipUnless(shutil.which("ffprobe") and shutil.which("ffmpeg"), "FFmpeg unavailable")
    def test_duet_timing_regression(self):
        a, b, _ = self.images
        args = SimpleNamespace(
            keys=[a, b] * 12,
            source_fps=4,
            fps=32,
            factor=8,
            style="anime",
            engine="auto",
            weights="rife",
            fresh=False,
        )
        out = self.d / "timed.mp4"
        result = keyframes.generate(self.d, args, self.d, out)
        self.assertEqual(result["generated"], {})
        self.assertEqual(q.probe(out), (32, 192, False))
        self.assertEqual(len(result["before"]["cuts"]), 23)

    @unittest.skipUnless(shutil.which("ffprobe") and shutil.which("ffmpeg"), "FFmpeg unavailable")
    def test_audio_and_fractional_rate(self):
        source = self.d / "input.mp4"
        local_cut.run(
            "ffmpeg",
            "-f",
            "lavfi",
            "-i",
            "color=red:s=64x64:r=12000/1001:d=1",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=d=1",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            source,
        )
        args = SimpleNamespace(source=source, engine="auto", style="natural", fps="24000/1001")
        out = self.d / "smooth.mp4"
        q.smooth(self.d, args, self.d, out)
        self.assertEqual(q.probe(out), (Fraction(24000, 1001), 24, True))
