import math
import shutil
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace

from tools import character_motion as motion
from tools import local_cut, motion_cli
from tools.director import read


class CharacterTests(unittest.TestCase):
    def setUp(self):
        self.cast = read(motion_cli.DEMO / "cast.json")
        self.scene = read(motion_cli.DEMO / "pass.json")
        self.cell = self.scene["props"]["cell"]

    def test_handoff_locks_both_hands(self):
        poses = motion.solve(self.scene, self.cast, 144)
        for grip in self.cell["grips"]:
            for t in range(grip["from"], grip["to"] + 1):
                pos = poses[t]
                expected = [a + b for a, b in zip(pos["props"]["cell"], grip["offset"])]
                hand = pos["actors"][grip["actor"]]["joints"]["hand"]
                self.assertLess(math.dist(expected, hand), 0.001)

    def test_unreachable_does_not_stretch(self):
        self.cell["path"][0][1] = 900
        with self.assertRaisesRegex(ValueError, "Unreachable"):
            motion.solve(self.scene, self.cast, 144)

    def test_unheld_and_double_grip_rejected(self):
        self.cell["grips"].append(self.cell["grips"][0])
        with self.assertRaisesRegex(ValueError, "Conflicting grips"):
            motion.solve(self.scene, self.cast, 144)
        self.cell["grips"] = []
        with self.assertRaisesRegex(ValueError, "Unheld movement"):
            motion.solve(self.scene, self.cast, 144)

    def test_motion_retargets_preserving_bones(self):
        for action in ("walk", "wave", "reach", "nod", "idle"):
            actor = {"origin": [200, 430], "motion": action, "face": -1}
            frames = motion.solve({"actors": {"Pip": actor}}, self.cast, 48)
            for frame in frames:
                j = frame["actors"]["Pip"]["joints"]
                self.assertAlmostEqual(math.dist(j["shoulder"], j["elbow"]), 83 * 0.88)
                self.assertAlmostEqual(math.dist(j["elbow"], j["hand"]), 80 * 0.88)
            if action == "walk":
                foot = [f["actors"]["Pip"]["joints"]["nearFoot"] for f in frames[:24]]
                self.assertTrue(all(math.dist(p, foot[0]) < 1e-6 for p in foot))

    def test_voice_aperture(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "voice.wav"
            with wave.open(str(path), "wb") as f:
                f.setparams((1, 2, 24000, 0, "NONE", "NONE"))
                f.writeframes(bytes(2000) + b"\x00\x30" * 1000)
            self.assertEqual(motion.envelope(path, 24, 3), [0, 1, 0])

    def test_character_sources_tracked(self):
        self.assertEqual(
            local_cut.sources(
                {
                    "id": "shot",
                    "take": {
                        "route": "puppet",
                        "src": "a.json",
                        "cast": "c.json",
                        "voices": {"Sol": "sol.wav"},
                    },
                }
            ),
            ["a.json", "c.json", "sol.wav"],
        )

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
    def test_capture_and_lost_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = SimpleNamespace(shoulder=[10, 20], scale=1, face=1, source=root / "in.mp4", fps="24")
            for color in ("lime", "black"):
                with tempfile.TemporaryDirectory(dir=tmp) as frames:
                    local_cut.run(
                        "ffmpeg",
                        "-y",
                        "-f",
                        "lavfi",
                        "-i",
                        f"color=black:s=128x96:r=24,drawbox=x=60:y=40:w=10:h=10:c={color}:t=fill",
                        "-frames:v",
                        "3",
                        "-pix_fmt",
                        "yuv420p",
                        args.source,
                    )
                    if color == "lime":
                        track = motion_cli.capture(args, Path(frames))
                        self.assertLess(math.dist(track["hand"][0], [0, 55, 25]), 2)
                    else:
                        with self.assertRaisesRegex(ValueError, "Marker lost"):
                            motion_cli.capture(args, Path(frames))

    def test_custom_skin_assets_and_background(self):
        from tools import character_draw

        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow unavailable")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            Image.new("RGBA", (14, 20), "red").save(root / "piece.png")
            Image.new("RGB", (320, 180), "white").save(root / "plate.png")
            take = dict(
                route="puppet",
                src="pass.json",
                cast="cast.json",
                background="plate.png",
                skins={
                    "Sol": dict.fromkeys(
                        ("arm", "forearm", "head", "hand", "foot", "torso", "thigh", "shin"), "piece.png"
                    )
                },
            )
            self.assertIn("piece.png", local_cut.sources({"id": "a", "take": take}))
            frame = motion.solve(self.scene, self.cast, 144)[0]
            character_draw.render_sequence([frame], self.cast, root, (320, 180), root, take)
            with Image.open(root / "00000000.png") as im:
                self.assertEqual(im.getpixel((0, 0)), (255, 255, 255))
                self.assertEqual(im.getpixel((98, 56)), (255, 0, 0))
