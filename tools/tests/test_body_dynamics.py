import math
import unittest

from tools.character_motion import solve


def perform(**tracks):
    return solve({"actors":{"a":dict(origin=[440,436],**tracks)}},{"a":{}},25)


class Dynamics(unittest.TestCase):
    def test_independent_curl_and_no_chain_stretch(self):
        frames = perform(fingers={"hand":[[0,1,0,1,1,1],[24,0,0,0,0,0]]},
                         wind=[[0,0],[8,2],[24,0]])
        poses = [f["actors"]["a"] for f in frames]
        self.assertEqual(poses[12]["fingers"]["hand"], [.5,0,.5,.5,.5])
        for key, length in (("hair",9),("scarf",14)):
            self.assertNotEqual(poses[0][key][-1],poses[12][key][-1])
            for p in poses:
                for a,b in zip(p[key],p[key][1:]):
                    self.assertAlmostEqual(math.dist(a,b),length)

    def test_plant_recomputes_knee(self):
        frames = perform(nearFoot=[[0,20,0],[24,42,0]],plants=[{"foot":"near","to":17,"blend":0}])
        for frame in frames[:18]:
            j = frame["actors"]["a"]["joints"]
            self.assertEqual(j["nearFoot"],[460,436])
            self.assertAlmostEqual(math.dist(j["nearKnee"],j["nearFoot"]),65)

    def test_contact_and_clearance(self):
        scene = {"actors":{"a":{"origin":[0,0]}, "b":{"origin":[100,0]}},
                 "contacts":[{"a":["a","head"],"b":["b","head"],"min":99,"max":101}]}
        solve(scene,{"a":{},"b":{}},24)
        scene["contacts"][0].update(min=101)
        with self.assertRaisesRegex(ValueError,"frame 0"):
            solve(scene,{"a":{},"b":{}},24)
        with self.assertRaises(ValueError):
            perform(fingers={"hand":[[0,0,0,0,0,2]]})
