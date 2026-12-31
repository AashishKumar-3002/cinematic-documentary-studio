import unittest
from tools.character_motion import solve
from tools.director import read
from tools.motion_cli import DEMO


class ActingTests(unittest.TestCase):
    def render(self, **actor):
        return [
            f["actors"]["A"]
            for f in solve({"actors": {"A": dict(origin=[120, 436], **actor)}}, {"A": {}}, 97)
        ]

    def test_both_stances(self):
        frames = self.render(motion="run", cycles=2)
        for i in (0, 48):
            for side, start in (("near", i), ("far", i + 24)):
                foot = [f["joints"][side + "Foot"] for f in frames[start : start + 24]]
                self.assertTrue(all(x == foot[0] for x in foot))

    def test_duet(self):
        frames = solve(read(DEMO / "duet.json"), read(DEMO / "cast.json"), 144)
        for f in frames:
            for p in f["actors"].values():
                self.assertGreater(p["eyes"][0], 0)

    def test_blend(self):
        frames = self.render(blends=[[0, 96, "clap", "stretch"]])
        x = [f["joints"]["hand"][0] for f in frames]
        self.assertAlmostEqual(x[48], (x[0] + x[-1]) / 2)

    def test_face(self):
        f = self.render(lid=[[0, 0]], curl=[[0, 0.7]], curve=[[0, 2]])[0]
        self.assertEqual((f["blink"], f["curl"], f["curve"]), (0, 0.7, 2))

    def test_reject_bad_tracks(self):
        for a in [
            dict(lookAt="B"),
            dict(cycles=0),
            dict(lid=[[0, 2]]),
            dict(blends=[[0, 10, "think", "jump"]]),
        ]:
            with self.assertRaises(ValueError):
                self.render(**a)
