import unittest
from tools import cine_direction, story_plan


class Photography(unittest.TestCase):
    def test_annotate_without_changing_script_or_continuation_lens(self):
        board = story_plan.compile_story("Low-angle 40 mm close-up of a watch. Then its hands move.")
        before = story_plan.sequence(board)
        cine_direction.direct(board)
        a,b = board["shots"]
        self.assertEqual(a["optics"],b["optics"])
        self.assertEqual(a["optics"]["angle"],"low angle")
        self.assertNotIn("equivalent", before["shots"][0]["prompt"])
        self.assertIn("40 mm equivalent", story_plan.sequence(board)["shots"][1]["prompt"])

    def test_perspective_and_orbit(self):
        from tools.cine_camera import path, project
        for t in (0,.3,.8,1):
            x,y,z,_ = path("orbit",t,5)
            self.assertAlmostEqual(x*x+(5-z)**2,25)
            a,b = project([[0,0,5],[0,0,9]],(x,y,z),(0,0,5),40,(640,360))
            self.assertAlmostEqual(a[0],320)
            self.assertLess(a[2],b[2])

    def test_lighting_continuity(self):
        b = story_plan.compile_story("A bridge at night. Then she runs. At noon she returns.")
        cine_direction.direct(b)
        self.assertEqual([s["light"] for s in b["shots"]],["night","night","day"])
