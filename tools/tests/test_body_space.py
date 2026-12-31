import unittest
from types import SimpleNamespace
from tools import body_space


def pose(frame, reach):
    points = {7:(.1,0,.7), 8:(-.1,0,.7), 11:(.2,0,.5), 12:(-.2,0,.5),
              13:(.47,0,.5), 14:(-.47,0,.5), 15:(.58,-reach,.36), 16:(-.7,0,.4),
              19:(.65,-reach,.36), 20:(-.8,0,.4), 23:(.12,0,0), 24:(-.12,0,0),
              25:(.12,-.04,-.42), 26:(-.12,0,-.42), 27:(.12,0,-.84), 28:(-.12,0,-.84),
              31:(.12,-.18,-.88), 32:(-.12,-.18,-.88)}
    return [frame, *(v for i in body_space.LANDMARKS for v in points[i])]


class Retarget(unittest.TestCase):
    def test_depth_changes_without_screen_motion(self):
        rows = body_space.directions([pose(0,0), pose(8,.27)],9,24)
        self.assertEqual(len(rows[-1]),18)
        self.assertAlmostEqual(rows[0]["forearm.L"][1], 0)
        self.assertLess(rows[-1]["forearm.L"][1], -.75)
        self.assertEqual(rows[0]["foot.R"], rows[-1]["foot.R"])

    def test_degenerate_and_partial_rejected(self):
        for keys in ([[0]+[0]*54], [pose(0,.2)]):
            with self.assertRaises(ValueError):
                body_space.directions(keys, 1 if len(set(keys[0]))==1 else 2, 24)

    def test_axes_and_visibility(self):
        pts = [SimpleNamespace(x=1,y=2,z=3,visibility=.9) for _ in range(33)]
        result = SimpleNamespace(pose_world_landmarks=[pts],pose_landmarks=[pts])
        self.assertEqual(body_space.capture(result,0)[:3], [1,3,-2])
        pts[25].visibility=.1
        with self.assertRaisesRegex(ValueError, "occluded"):
            body_space.capture(result,1)
