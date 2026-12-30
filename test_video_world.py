import unittest

from tools import video_world as world

BOX = [.08, .2, .31, .75]


def cast():
    return dict(version=1, entities={
        "lin": dict(kind="character", description="Short hair and round glasses",
                    state=dict(outfit="red", mood="calm", hand="empty"),
                    features=dict(coat=dict(box=BOX, variant_by="outfit"),
                                  face=dict(box=[.15,.15,.3,.3]))),
        "clock": dict(kind="prop", description="Copper watch", state=dict(owner="lin")),
        "pier": dict(kind="location", description="Stone quay at dusk")})


class State(unittest.TestCase):
    def test_return_and_costume_variants(self):
        data = cast()
        data["shots"] = dict(b=dict(present=["pier"], changes=dict(lin=dict(mood="afraid"))),
                             c=dict(changes=dict(lin=dict(outfit="green", hand="holding watch"))),
                             d=dict(changes=dict(lin=dict(outfit="red")), match_from="a"))
        rows, end = world.resolve(data, list("abcd"))
        self.assertNotIn("lin", rows["b"]["visible"])
        self.assertEqual(rows["c"]["visible"]["lin"]["mood"], "afraid")
        self.assertEqual(rows["a"]["visible"]["lin"]["mood"], "calm")
        self.assertEqual(rows["a"]["tracks"], rows["d"]["tracks"])
        self.assertEqual(rows["c"]["tracks"]["lin--face"], rows["a"]["tracks"]["lin--face"])
        self.assertNotEqual(rows["c"]["tracks"]["lin--coat"], rows["a"]["tracks"]["lin--coat"])
        self.assertEqual(end["entities"]["lin"]["state"]["hand"], "holding watch")
        self.assertNotIn("shots", end)
        self.assertEqual(data["entities"]["lin"]["state"]["hand"], "empty")
        item = world.apply(dict(prompt="Walk", keyframe="Stand"), rows["c"])
        for key in ("prompt", "keyframe"):
            self.assertIn("outfit green", item[key])
            self.assertIn("Copper watch", item[key])

    def test_unknowns_are_not_silently_dropped(self):
        for cue in (dict(changes=dict(lin=dict(typo="cold"))), dict(present=["missing"]),
                    dict(match_from="a"), dict(boxes=dict(lin=dict(nose=BOX))),
                    dict(boxes=dict(lin=dict(face=[0,0,2,2])))):
            with self.subTest(cue=cue), self.assertRaises(ValueError):
                world.resolve(dict(cast(), shots={"a":cue}), ["a"])
        with self.assertRaises(ValueError):
            world.resolve(dict(cast(), memory={"bad":{}}), ["a"])
