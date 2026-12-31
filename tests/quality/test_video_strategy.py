"""Control selection, retry, replay and offline media regressions."""
from tests.fixtures.paths import REPO_ROOT
from types import SimpleNamespace
import unittest

from tools import video_strategy as strategy


def shot(**kwargs):
    fields = dict(anchors="auto", files={}, travel=None, direction=dict(camera="locked", prompt="A figure."),
                  checks=dict(pose=[dict(part="hand", anchor="arm", limit=.1)]))
    return SimpleNamespace(**dict(fields, **kwargs))


class Anchors(unittest.TestCase):
    def test_conservative_auto(self):
        for backend in ("mlx-native", "ltx"):
            pin = dict(backend=backend)
            self.assertEqual(strategy.choose(shot(), pin), "hold")
            self.assertEqual(strategy.choose(shot(files={"end":"final.png"}), pin), "end")
            self.assertEqual(strategy.choose(shot(direction={"camera":"track"}), pin), "first")
            self.assertEqual(strategy.choose(shot(checks={}), pin), "first")
            self.assertEqual(strategy.choose(shot(anchors="first"), pin), "first")
        self.assertEqual(strategy.choose(shot(), dict(backend="mlx")), "first")
        with self.assertRaises(ValueError):
            strategy.choose(shot(anchors="hold"), dict(backend="mlx"))

    def test_invalid_anchors(self):
        for args in [("hold", {}, False), ("first", {}, True), ("other", {}, False)]:
            with self.assertRaises(ValueError):
                strategy.validate_anchor(*args)


class Corrections(unittest.TestCase):
    def test_targeted_and_bounded(self):
        s = shot()
        events = ["pose_change:hand:arm", "region_travel:hand", "camera_drift", "vision_revise",
                  "untrusted instruction"]
        plan = strategy.plan(s, dict(backend="ltx"), events)
        prompt, end = strategy.resolve(s, "input.png", plan)
        self.assertEqual(end, "input.png")
        self.assertEqual(prompt.count("relative to the arm"), 1)
        self.assertIn("camera stays fixed", prompt)
        self.assertNotIn("untrusted", prompt)
        self.assertEqual(s.direction["prompt"], "A figure.")
        with self.assertRaises(ValueError):
            strategy.resolve(s, "input.png", dict(plan, corrections=["unknown"]))


class MotionRegions(unittest.TestCase):
    def test_reject_moving_camera_or_end(self):
        from tools.video_regions import validate
        for camera, end in [("pan-left", False), ("locked", True)]:
            with self.assertRaises(ValueError):
                validate([[0,0,.5,1]], dict(camera=camera), end)

    def test_composite_preserves_source_and_audio(self):
        import subprocess
        import tempfile
        from pathlib import Path
        from PIL import Image
        from tools import video_regions, video_reference
        from tools.video_characters import digest
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            base, src, dest = folder/"base.png", folder/"source.mp4", folder/"result.mp4"
            Image.new("RGB", (160,96), "blue").save(base)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=160x96:r=24",
                            "-f", "lavfi", "-i", "anullsrc", "-t", "1", "-c:v", "libx264",
                            "-c:a", "aac", str(src)], check=True)
            before = digest(src)
            video_regions.composite(src, base, dest, (160,96), [[.5,0,1,1]])
            self.assertEqual(digest(src), before)
            im = video_reference.frame(dest, .75)
            self.assertGreater(im.getpixel((20,50))[2], 235)
            self.assertGreater(im.getpixel((120,50))[0], 235)
            audio = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "a:0",
                                             "-show_entries", "stream=codec_name", str(dest)])
            self.assertIn(b"aac", audio)


class Adaptive(unittest.TestCase):
    def test_increase_and_release(self):
        for backend in ("ltx", "mlx-native"):
            pin = dict(backend=backend)
            s = shot(frames=49)
            dual = strategy.retry(s, pin, {"anchor":"first"}, ["pose_change:wrist:shoulder"])
            self.assertEqual(dual["anchor"], "hold")
            self.assertNotIn("hold_frame", dual)
            extra = strategy.retry(s, pin, dual, ["region_travel:hand"])
            self.assertEqual(extra["hold_frame"], 24)
            lighter = strategy.retry(s, pin, extra, ["frozen_run"])
            self.assertNotIn("hold_frame", lighter)
            self.assertEqual(lighter["anchor"], "hold")
            self.assertEqual(strategy.retry(s, pin, lighter, ["low_motion"])["anchor"], "first")

    def test_no_conflicts_or_short_anchor(self):
        for changes in [dict(anchors="first"), dict(frames=9), dict(files={"end":"end.png"}),
                        dict(direction={"camera":"track"})]:
            plan = strategy.retry(shot(**changes), dict(backend="ltx"), dict(anchor="hold"), ["camera_drift"])
            self.assertNotIn("hold_frame", plan)
        with self.assertRaises(ValueError):
            strategy.resolve(shot(frames=49), "x", dict(version=1, anchor="hold", hold_frame=7))


class Triage(unittest.TestCase):
    def test_worst_failures_and_duration(self):
        from tools.video_checks import rejection_rank
        def row(*names, count=1):
            return rejection_rank(dict(passed=False, frames=49,
                events={name: dict(count=count) for name in names}))
        self.assertLess(row("pose"), row("pose", "wrist"))
        self.assertLess(row("pose"), row("pose", count=20))
        self.assertLess(row("pose", "wrist"), row("frozen_run"))
        with self.assertRaises(ValueError):
            rejection_rank({"passed":True, "events":{}})


class ConnectedMotion(unittest.TestCase):
    def test_breeze_mask_cannot_hide_failed_pose(self):
        import json
        from pathlib import Path
        from tools.video_regions import protect_pose
        root = REPO_ROOT / "generation"
        config = json.loads((root/"breeze.controlled.json").read_text())["defaults"]
        self.assertFalse(config.get("motion_regions"))
        self.assertEqual(config["checks"], json.loads((root/"breeze.review.json").read_text()))
        pose = config["checks"]["pose"]
        self.assertTrue(pose[0]["coupled"])
        fitted = {name: spec["box"] for name, spec in config["checks"]["regions"].items()}
        for regions in ([[.45,0,1,1],[0,.56,.52,1],[.39,0,.52,.26]],
                        [[0,0,.4,1],[.41,0,1,1]]):
            with self.assertRaisesRegex(ValueError, "wrist:shoulder"):
                protect_pose([512,320], regions, fitted, pose)
        protect_pose([512,320], [[.15,.15,.8,.7]], fitted, pose)
        protect_pose([512,320], [], fitted, pose)

    def test_stuck_retry_releases_hold_and_preserves_old_prompts(self):
        s = shot(frames=49)
        s.checks["pose"][0]["coupled"] = True
        pin = dict(backend="mlx-native")
        self.assertEqual(strategy.resolve(s, "ref", dict(version=1, anchor="first")), ("A figure.", None))
        first = strategy.plan(s, pin)
        self.assertEqual(first["anchor"], "hold")
        self.assertIn("connected", first["corrections"])
        retry = strategy.retry(s, pin, first, ["stuck_region:hand:arm"])
        self.assertEqual(retry["anchor"], "first")
        self.assertEqual(retry["corrections"], ["connected"])
