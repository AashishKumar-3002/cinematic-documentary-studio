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

    def test_intentional_reach_and_return(self):
        import numpy as np
        from unittest.mock import Mock
        path = [[0,0,0], [8,.125,0], [16,0,0]]
        policy = dict(regions={"wrist": {"box": [0,0,.2,.2]}, "shoulder": {"box": [.5,0,.7,.2]}},
                      pose=[dict(part="wrist", anchor="shoulder", limit=.02, path=path)])
        with self.assertRaises(ValueError):
            video_checks.validate(policy, 19)
        rgb = np.zeros((54,96,3))
        for stuck in (True, False):
            flag = Mock()
            tracks = video_checks.Tracks(video_checks.validate(policy,17), rgb, flag)
            for i in range(17):
                pos = [0,1,2,4,6,8,10,11,12][min(i,16-i)]
                tracks.update(rgb, i, lambda p,f,x,y,r: (0, x if x>=48 or stuck else pos, y))
            row = tracks.pose["wrist:shoulder"]
            if stuck:
                flag.assert_any_call("pose_path:wrist:shoulder", 8)
                self.assertEqual(row["path_peak_frame"], 8)
            else:
                flag.assert_not_called()
                self.assertLess(row["max_path_error"], .01)
                self.assertEqual(row["max_change"], .125)

    def test_invalid_pair(self):
        with self.assertRaises(ValueError):
            video_checks.validate(dict(pose=[dict(part="hand", anchor="torso", limit=.1)]))


class Semantics(Files):
    def test_required_and_advisory(self):
        from unittest.mock import patch
        from tools import video_semantics
        video = movie(self.root/"moving.mp4", [picture(10+i) for i in range(9)])
        with patch("tools.shot_review.review_samples") as reviewer:
            for mode, verdict, passed in (("advisory","revise",True), ("required","uncertain",False),
                                          ("required","revise",False), ("required","pass",True)):
                reviewer.return_value = dict(verdict=verdict, evidence="test",
                    defects=[dict(frame=4)] if verdict=="revise" else [])
                report = dict(frames=9, events={}, passed=True)
                video_semantics.evaluate(video, "keep both hands still", report,
                                         dict(mode=mode, models=["fixture"]))
                self.assertEqual(report["passed"], passed)
                models, prompt, images, indices = reviewer.call_args.args
                self.assertIn("keep both hands still", prompt)
                self.assertEqual(indices, [0,2,4,6,8])
                self.assertEqual(len(images), len(indices))
                self.assertTrue(all(image.startswith("/9j/") for image in images))

    def test_no_local_model(self):
        from unittest.mock import patch
        from tools import video_semantics
        with patch("tools.shot_review.automatic_models", return_value=[]):
            with self.assertRaisesRegex(ValueError, "unavailable"):
                video_semantics.resolve("required")
            result = {}
            video_semantics.evaluate(None, "test", result, video_semantics.resolve("advisory"))
            self.assertEqual(result["vision"]["verdict"], "unavailable")


class CoupledPose(unittest.TestCase):
    def events(self, values, active=True, fps=24):
        import numpy as np
        policy = video_checks.validate(dict(
            regions={"wrist": {"box": [0,0,.2,.2]}, "shoulder": {"box": [.4,0,.6,.2]}},
            pose=[dict(part="wrist", anchor="shoulder", limit=.05, coupled=active)]))
        flagged = []
        rgb = np.zeros((54,96,3), dtype=np.float32)
        tracker = video_checks.Tracks(policy, rgb + 6, lambda e,i: flagged.append((e,i)), fps)
        for i, (hand, arm) in enumerate([(0,0), *values]):
            rgb[:, :25] = hand
            rgb[:, 30:] = arm
            tracker.update(rgb, i, lambda p,f,x,y,r: (0,x,y))
        return flagged

    def test_composite_and_hold_duration(self):
        self.assertEqual(self.events([(0,12)]*8), [("stuck_region:wrist:shoulder", 8)])
        self.assertEqual(self.events([(0,12)]*8, fps=48), [])
        self.assertEqual(self.events([(0,12)]*7 + [(3,12)] + [(0,12)]*7), [])
        with self.assertRaisesRegex(ValueError, "boolean"):
            self.events([], active="false")

    def test_planted_hand_shared_motion_and_still_pose(self):
        self.assertEqual(self.events([(0,12)]*20, active=False), [])
        self.assertEqual(self.events([(0,0)]*20), [])
        self.assertEqual(self.events([(10,12)]*20), [])
