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
