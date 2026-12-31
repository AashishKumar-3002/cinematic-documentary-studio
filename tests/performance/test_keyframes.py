import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from tools import keyframes


class KeyTests(unittest.TestCase):
    def test_plan(self):
        hw = {"gpu": [{"unified_memory": True}]}
        self.assertEqual(keyframes.plan(hw, "auto", "rife"), "cpu")
        self.assertEqual(keyframes.plan(hw, "auto", None), "flow")
        self.assertEqual(keyframes.plan({"gpu": [{"free_mb": 4096}]}, "auto", "rife"), "gpu")
        with self.assertRaises(ValueError):
            keyframes.plan(hw, "cpu", None)

    @unittest.skipUnless(__import__("importlib.util").util.find_spec("cv2"), "optional flow library")
    def test_fallback_and_cache(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            keys = [root / "a.png", root / "b.png"]
            for p, c in zip(keys, ["white", "black"]):
                Image.new("RGB", (64, 64), c).save(p)
            args = SimpleNamespace(
                keys=keys, fps="24", factor=2, engine="auto", weights="missing", fresh=False
            )

            def render(i):
                d = root / str(i)
                d.mkdir()
                return keyframes.generate(root, args, d, d / "result.mp4")

            with (
                patch.object(keyframes.shutil, "which", return_value=str(root / "missing")),
                patch.object(keyframes.shot_engines, "hardware", return_value={"gpu": []}),
                patch.object(
                    keyframes,
                    "flow",
                    side_effect=lambda a, b, out: Image.new("RGB", (64, 64), "grey").save(out),
                ),
                patch.object(keyframes.local_cut, "run"),
                patch.object(keyframes.local_cut, "verify", return_value={}),
            ):
                result = render(1)
                self.assertTrue(result["fallbacks"])
                self.assertEqual(result["generated"], {"flow": 1})
                self.assertEqual(render(2)["hits"], 1)
                keys.reverse()
                self.assertEqual(render(3)["hits"], 0)

    def test_order_affects_key(self):
        with tempfile.TemporaryDirectory() as folder:
            files = [Path(folder) / str(n) for n in range(2)]
            for file in files:
                file.write_text(file.name)
            self.assertNotEqual(keyframes.fingerprint(files), keyframes.fingerprint(files[::-1]))
