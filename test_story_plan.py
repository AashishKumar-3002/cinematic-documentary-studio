import json
from unittest.mock import patch
import unittest

from tools import story_plan as plan, story_model


class Planning(unittest.TestCase):
    def test_exact_text_and_beat_order(self):
        self.assertEqual(plan.split_story('Dr. Lin says “Stop. Wait.” Then she leaves.'),
                         ['Dr. Lin says “Stop. Wait.”','Then she leaves.'])
        self.assertEqual(plan.split_story("एक। दो।"),["एक।","दो।"])
        self.assertEqual(plan.split_story("A. B.\n\nC."),["A. B.","C."])
        self.assertEqual(plan.split_story("At 1.5 metres, then stop."),["At 1.5 metres,","then stop."])

    def test_sequence_timing(self):
        b = plan.compile_story("A robot listens. Then it salutes. A wide shot of the city.",
                               studio="anime", frames=25, seed=99, context="Red scarf.")
        one, two, three = plan.sequence(b)["shots"]
        self.assertEqual(b["frames"],74)
        self.assertEqual(b["shots"][1]["end"],49)
        self.assertEqual(two["continue_from"],one["id"])
        self.assertNotIn("keyframe",two)
        self.assertIn("salute",two["motion"])
        self.assertIn("Red scarf",three["keyframe"])
        self.assertEqual(three["seed"],101)
        self.assertEqual(one["style"],"anime")

    def test_subject_context_survives_cuts(self):
        text = "A courier in a red coat listens. She flinches. She turns. Elsewhere a train arrives."
        board = plan.compile_story(text)
        shots = plan.sequence(board)["shots"]
        self.assertEqual(board["shots"][1]["action"],"She flinches.")
        self.assertIn("red coat",shots[2]["keyframe"])
        self.assertNotIn("red coat",shots[3]["keyframe"])
        self.assertNotIn("red coat",plan.sequence(plan.compile_story(text,context="Blue coat"))["shots"][1]["prompt"])
        self.assertNotEqual(plan.suggest("An empty train track.",0,1,"cinema")["camera"],"track")

    def test_product_and_documentary(self):
        b = plan.compile_story("A watch rotates. The dial catches the light.",style="commercial")
        self.assertEqual(b["studio"],"ad")
        self.assertEqual(b["shots"][1]["size"],"insert")
        b = plan.compile_story("A bird crosses the valley.",studio="documentary")
        self.assertEqual(b["style"],"documentary")
        self.assertEqual(b["shots"][0]["camera"],"track")
        self.assertEqual(plan.suggest("She does not salute.",0,1,"anime")["gesture"],"idle")

    def test_bad_inputs(self):
        for kwargs in (dict(frames=24),dict(studio="invalid"),dict(seed=-1)):
            with self.assertRaises(ValueError):
                plan.compile_story("Look.",**kwargs)
        with self.assertRaises(ValueError):
            plan.compile_story("   ")

    @patch("tools.story_model.shot_engines.hardware",return_value={"available_mb":4000})
    @patch("tools.story_model.shot_review._metadata")
    def test_reject_remote_and_oversize(self, metadata, hw):
        metadata.side_effect=[dict(models=[dict(name="large",size=6000<<20),dict(name="remote",size=10)]),
                              dict(capabilities=["completion"],remote_host="external")]
        with self.assertRaisesRegex(ValueError,"No matching"):
            story_model.select("auto")
        self.assertEqual(metadata.call_count,2)

    @patch("tools.story_model.select",return_value="fixture")
    @patch("http.client.HTTPConnection")
    def test_model_may_only_choose_known_directions(self, connection, select):
        reply = connection.return_value.getresponse.return_value
        reply.status = 200
        row = dict(number=1,size="close",gesture="think",expression="focused",camera="locked",follow=False)
        for invalid in (False,True):
            if invalid:
                row["clip"] = "arbitrary.mp4"
            reply.read.return_value = json.dumps({"response":json.dumps({"shots":[row]})})
            if invalid:
                with self.assertRaises(ValueError):
                    plan.compile_story("A robot listens.",model="auto")
            else:
                b = plan.compile_story("A robot listens.",model="auto")
                self.assertEqual(b["shots"][0]["action"],"A robot listens.")
                self.assertEqual(b["shots"][0]["gesture"],"think")


class Rehearsal(unittest.TestCase):
    def test_vocabulary_is_solvable(self):
        from tools import story_animatic
        for verb in plan.GESTURES:
            board = plan.compile_story(verb,frames=25)
            self.assertEqual(board["shots"][0]["gesture"],verb)
            self.assertEqual(len(story_animatic.actor(board)),25)

    def test_shared_camera_and_continuous_clock(self):
        from tools import story_animatic
        b = plan.compile_story("The robot listens. Then it points.",frames=25)
        first, second = b["shots"]
        view = story_animatic.viewport(first,1,None)
        self.assertEqual(view,story_animatic.viewport(second,0,view))
        poses = story_animatic.actor(b)
        self.assertEqual(len(poses),49)
        self.assertEqual(poses[36]["actors"]["lead"]["fingers"]["hand"][1],0)
