"""Fast, offline checks for shot review and selection."""
import unittest

from test_reference_video import Files, movie, picture
from tools import video_checks, video_continuity


class Regions(Files):
    def test_independent_travel(self):
        video = movie(self.root/"moving.mp4", [picture(10+3*i) for i in range(12)])
        checks = dict(regions=dict(
            subject=dict(box=[.05, .1, .37, .9], travel=.06),
            background=dict(box=[.8, .3, .95, .7], travel=.01)))
        report = video_continuity.examine(video, reference=self.image, checks=checks)
        self.assertEqual(set(report["events"]), {"region_travel:subject"})
        self.assertGreater(report["regions"]["subject"]["max_travel"], .1)
        self.assertFalse(report["passed"])

    def test_bad_regions(self):
        for spec in (None, {"box": [0,0,0,1]}, {"box": [0,0,1,1], "travel": True},
                     {"box": [0,0,1,1], "typo": 1}):
            with self.assertRaises(ValueError):
                video_checks.validate({"regions": {"face": spec}})


class RelativePose(unittest.TestCase):
    def test_translation_and_independent_motion(self):
        import numpy as np
        from unittest.mock import Mock
        policy = video_checks.validate(dict(
            regions={"wrist": {"box": [0,0,.2,.2]}, "shoulder": {"box": [.4,0,.6,.2]}},
            pose=[dict(part="wrist", anchor="shoulder", limit=.05)]))
        flag = Mock()
        rgb = np.zeros((54,96,3))
        tracker = video_checks.Tracks(policy, rgb, flag)
        for i in range(7):
            tracker.update(rgb, i, lambda p, f, x, y, r: (0, x+2, y))
        flag.assert_not_called()
        for i in range(7, 11):
            tracker.update(rgb, i, lambda p, f, x, y, r: (0, x, y+2 if x < 30 else y))
        flag.assert_called_once_with("pose_change:wrist:shoulder", 10)

    def test_invalid_pair(self):
        with self.assertRaises(ValueError):
            video_checks.validate(dict(pose=[dict(part="hand", anchor="torso", limit=.1)]))
