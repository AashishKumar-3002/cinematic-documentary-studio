import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import subprocess

import numpy as np
from PIL import Image, ImageFilter

from tools.subject_sharpness import inspect
from tools.studio_runtime import find_tool
from studio_backend.adapters import operations


class SubjectSharpnessTests(unittest.TestCase):
    def make_clip(self, folder, soft=False, moving=True):
        rng = np.random.default_rng(42)
        background = rng.integers(35, 220, (240, 416), dtype=np.uint8)
        texture = rng.integers(15, 242, (120, 120), dtype=np.uint8)
        if soft:
            texture = np.asarray(Image.fromarray(texture).filter(ImageFilter.GaussianBlur(2.0)))
        # Textured moving object crosses a fixed, detailed background. Synthetic
        # fixtures test the metric, not the quality of a generated scene.
        raw = folder / "frames.gray"
        with raw.open("wb") as handle:
            for i in range(18):
                frame = background.copy()
                x = 24 + (i*12 if moving else 0)
                frame[48:168, x:x+120] = texture
                handle.write(frame.tobytes())
        clip = folder / "clip.mp4"
        subprocess.run([find_tool("ffmpeg"), "-v", "error", "-f", "rawvideo", "-pixel_format", "gray",
                        "-video_size", "416x240", "-framerate", "6", "-i", str(raw),
                        "-c:v", "libx264", "-crf", "10", "-threads", "1", "-pix_fmt", "yuv420p", str(clip)], check=True)
        return clip

    def test_blur_and_static_controls(self):
        for soft, moving, verdict in ((True, True, "possible_moving_region_blur"),
                                      (False, True, "no_persistent_signal"),
                                      (False, False, "inconclusive")):
            with self.subTest(soft=soft, moving=moving), tempfile.TemporaryDirectory() as tmp:
                path = self.make_clip(Path(tmp), soft, moving)
                self.assertEqual(inspect(path)["verdict"], verdict)

    def test_required_blur_blocks_review(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = self.make_clip(folder, soft=True)
            spec = {"prompt": "Moving object", "review": {"motion": "moving", "require_audio": False,
                        "vision": "off", "sharpness": "required"}}
            operations.review(folder, spec, path)
            report = json.loads((folder/"review.json").read_text())
            self.assertEqual(report["status"], "needs_review")
            self.assertEqual(report["events"]["possible_moving_region_blur"]["sample_fps"], 6)
            spec["review"]["sharpness"] = "advisory"
            operations.review(folder, spec, path)
            self.assertEqual(json.loads((folder/"review.json").read_text())["status"], "technical_pass")
            spec["review"]["sharpness"] = "required"
            with patch("tools.subject_sharpness.inspect", side_effect=ValueError("Unavailable")):
                operations.review(folder, spec, path)
            self.assertIn("sharpness_unavailable", json.loads((folder/"review.json").read_text())["events"])
