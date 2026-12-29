"""Control selection, retry, replay and offline media regressions."""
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
