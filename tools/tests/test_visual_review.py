import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from tools import local_cut, motion_cli, visual_review
import argparse


class Geometry(unittest.TestCase):
    def test_normalized_bones_and_missing_landmarks(self):
        p = {11: (0, 0), 12: (30, 0), 23: (0, 50), 24: (30, 50), 13: (0, 25)}
        self.assertEqual(visual_review.bones(p), {"11-13": 0.5})
        del p[11]
        self.assertEqual(visual_review.bones(p), {})


@unittest.skipUnless(
    shutil.which("ffmpeg") and shutil.which("ffprobe") and importlib.util.find_spec("cv2"),
    "Needs FFmpeg and OpenCV",
)
class Review(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.clip = self.root / "clip.mp4"
        self.ref = self.root / "ref.mp4"
        self.out = self.root / "result"
        self.render(self.clip, "drawbox=x=0:y=0:w=80:h=80:color=red:t=fill:enable='gte(n,3)'")
        self.render(self.ref, "null")

    def render(self, path, filter_graph):
        local_cut.run(
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=gray:s=160x80:r=6:d=1",
            "-vf",
            filter_graph,
            "-c:v",
            "mpeg4",
            path,
        )

    def review(self, *options):
        parser = argparse.ArgumentParser()
        motion_cli.register(parser.add_subparsers())
        args = parser.parse_args(
            ["motion", "review", str(self.clip), "--output", str(self.out), *map(str, options)]
        )
        motion_cli.execute(self.root, args)
        return json.loads((self.out / "report.json").read_text())

    def test_regions_and_aligned_difference(self):
        report = self.review(
            "--face", 0, 0, 0.5, 1, "--background", 0.6, 0, 0.4, 1, "--reference", self.ref, "--aligned"
        )
        shot = report["shots"][0]
        flags = shot["warnings"]
        self.assertIn("face appearance drift", flags)
        self.assertNotIn("background region changed", flags)
        self.assertEqual(flags["localized reference difference"]["count"], 3)
        self.assertIn(2, shot["evidence"])
        self.assertIsNone(shot["vision"])
        self.assertEqual(len(report["source"]["sha256"]), 64)

    def test_cut_resets_history(self):
        report = self.review("--cut", 3, "--face", 0, 0, 0.5, 1)
        self.assertEqual([s["start"] for s in report["shots"]], [0, 3])
        for shot in report["shots"]:
            self.assertNotIn("face appearance drift", shot["warnings"])
            self.assertNotIn("lighting jump", shot["warnings"])

    def test_exposure_and_unaligned_style(self):
        self.render(self.clip, "negate=enable='eq(n,3)',drawbox=color=white:t=fill:enable='eq(n,3)'")
        shot = self.review("--reference", self.ref)["shots"][0]
        self.assertIn("luma", shot["style_delta"])
        self.assertEqual(shot["warnings"]["lighting jump"]["frame"], 3)
        self.assertNotIn("aligned_mae", shot["median"])

    def test_reject_invalid_and_partial_output(self):
        for options in [("--cut", 0), ("--cut", 6), ("--face", 0, 0, 2, 1), ("--aligned",)]:
            with self.assertRaises(ValueError):
                self.review(*options)
            self.assertFalse(self.out.exists())

    @patch.dict("os.environ", STUDIO_VISION_MODEL="test-local")
    @patch(
        "tools.shot_review.request",
        return_value={"verdict": "uncertain", "evidence": "<script>alert(1)</script>"},
    )
    def test_local_vision_pairs_and_escaping(self, request):
        self.review("--vision", "--aligned", "--reference", self.ref)
        _, prompt, images, frames = request.call_args.args
        self.assertEqual(len(images), 2 * len(frames))
        self.assertIn(3, frames)
        self.assertNotIn("<script>", (self.out / "index.html").read_text())
        with self.assertRaises(ValueError):
            self.review()

    def test_reference_mismatch(self):
        local_cut.run("ffmpeg", "-y", "-f", "lavfi", "-i", "color=gray:s=160x80:r=12:d=1", self.ref)
        with self.assertRaisesRegex(ValueError, "equal"):
            self.review("--reference", self.ref, "--aligned")

    @patch("tools.visual_review.pose_reader")
    def test_pose_dropout_resets_history(self, reader):
        reader.return_value.side_effect = [{"a": 1}, {}, {"a": 2}, {"a": 1}, {}, {}]
        shot = self.review("--pose-model", "mock.task")["shots"][0]
        self.assertEqual(shot["pose_frames"], 3)
        self.assertEqual(shot["warnings"]["projected limb change a"]["count"], 1)

    def test_anime_tolerates_smaller_lighting_changes(self):
        shot = self.review("--style", "anime")["shots"][0]
        self.assertNotIn("lighting jump", shot["warnings"])
