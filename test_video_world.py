import shutil
import unittest
from unittest.mock import Mock

from test_reference_video import Files, movie, picture
from tools import video_assembly, video_batch as batch, video_reference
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


class Footage(Files):
    def setUp(self):
        super().setUp()
        self.plan = self.root/"plan.json"
        self.out = self.root/"takes"
        self.red = movie(self.root/"red.mp4", [picture(10+i) for i in range(9)])
        self.blue = movie(self.root/"blue.mp4", [picture(10+i, "cyan") for i in range(9)])
        self.world = cast()
        self.world["entities"]["lin"]["features"].pop("face")
        self.world["entities"]["pier"]["features"] = dict(wall=dict(box=[.6,.1,.9,.8]))
        self.shots = [dict(id="a", prompt="Watch", clip="red.mp4"),
                      dict(id="b", prompt="Wait", clip="blue.mp4")]
        self.renderer = Mock()
        self.renderer.pin.return_value = dict(size=[160,96], model="fixture", sha256="test", bits=4)

    def execute(self, status, **kwargs):
        batch.write(self.plan, dict(version=1, defaults=dict(frames=9), world=self.world, shots=self.shots))
        self.assertEqual(batch.run(self.plan, self.out, self.renderer, self.root, **kwargs), status)
        return batch.read(self.out/"sequence.json")

    def test_independent_drift_and_episode_memory(self):
        report = self.execute(2)
        self.assertNotIn("world_file", report)
        self.assertEqual(report["shots"]["b"]["attempts"][0]["events"], ["world_drift:lin--coat"])
        with self.assertRaises(ValueError):
            video_assembly.inputs(self.out)
        self.world["shots"] = dict(b=dict(changes=dict(lin=dict(outfit="cyan"))))
        report = self.execute(0)
        self.assertEqual(report["shots"]["a"]["status"], "reused")
        self.assertEqual(report["shots"]["b"]["world"]["pier--wall"]["anchor"], "a")
        self.assertIsNone(report["shots"]["b"]["world"]["lin--coat"]["anchor"])
        self.world = batch.read(self.out/report["world_file"])
        self.assertEqual(len(self.world["memory"]), 3)
        self.shots = [dict(id="episode", clip="red.mp4", prompt="Watch")]
        self.out = self.root/"next"
        self.assertEqual(self.execute(2)["shots"]["episode"]["status"], "rejected")
        self.renderer.draw.assert_not_called()

    def test_rejected_first_take_cannot_seed_another(self):
        movie(self.root/"still.mp4", [picture()]*9)
        self.shots[0]["clip"] = "still.mp4"
        self.shots.append(dict(id="cut", prompt="Clock", clip="red.mp4"))
        self.world["shots"] = dict(cut=dict(present=["clock"]))
        rows = self.execute(2)["shots"]
        self.assertEqual(rows["b"]["missing_features"]["lin--coat"], "a")
        self.assertEqual(rows["cut"]["status"], "accepted")

    def test_retry_only_failed_shot_then_reuse(self):
        self.shots[1] = dict(id="b", image=self.image.name, prompt="Return")
        bad = movie(self.root/"bad.mp4", [picture(10+i, "red" if i<2 else "tomato") for i in range(9)])
        self.world["entities"]["lin"]["features"]["coat"]["max_error"] = 12
        media = iter([bad, self.red])

        def draw(folder, *args, **kwargs):
            folder.mkdir(parents=True)
            return shutil.copyfile(next(media), folder/"generated.mp4")

        self.renderer.draw.side_effect = draw
        rows = self.execute(0, max_renders=2)["shots"]
        self.assertIn("world_drift:lin--coat", rows["b"]["attempts"][0]["events"])
        self.assertIn("world", rows["b"]["attempts"][1]["strategy"]["corrections"])
        self.assertEqual(self.execute(0)["shots"]["b"]["status"], "reused")
        self.assertEqual(self.renderer.draw.call_count, 2)

    def test_cut_uses_approved_frame_without_trimming(self):
        self.world["shots"] = dict(c=dict(match_from="a"), b=dict(present=["clock"]))
        self.shots.append(dict(id="c", prompt="Back"))
        take = movie(self.root/"return.mp4", [picture(18+i) for i in range(9)])

        def draw(folder, role, prompt, **kwargs):
            self.assertEqual(video_reference.still(kwargs["reference"]).tobytes(),
                             video_reference.frame(self.red, 8/24).tobytes())
            folder.mkdir(parents=True)
            return shutil.copyfile(take, folder/"generated.mp4")

        self.renderer.draw.side_effect = draw
        report = self.execute(0)
        self.assertEqual(report["shots"]["c"]["match_from"], "a")
        self.assertEqual(video_assembly.inputs(self.out)[-1]["end"], 27)


class Registration(unittest.TestCase):
    def test_small_shift_and_colour_change(self):
        import numpy as np
        ref = np.zeros((8,8,3), dtype=np.float32)
        ref[:,2:5] = 160
        moved = np.roll(ref, 1, axis=1)
        self.assertEqual(world.compare(moved, ref)[0], 0)
        self.assertGreater(world.compare(moved + 60, ref)[0], 32)
        self.assertGreater(world.compare(ref.transpose(1,0,2), ref)[0], 32)

    def test_reposition_and_hide(self):
        spec = cast()
        spec["shots"] = dict(b=dict(boxes=dict(lin=dict(face=None, coat=[.3,.2,.6,.9]))))
        rows, _ = world.resolve(spec, ["a","b"])
        self.assertNotIn("lin--face", rows["b"]["tracks"])
        self.assertEqual(rows["b"]["tracks"]["lin--coat"]["box"], [.3,.2,.6,.9])
        self.assertEqual(rows["a"]["tracks"]["lin--coat"]["key"], rows["b"]["tracks"]["lin--coat"]["key"])


class Direct(Files):
    def test_portable_plan_and_storyboard(self):
        from tools import story_direct
        spec = cast()
        spec["entities"]["pier"]["description"] = "<script>Sea</script>"
        spec["shots"] = {"shot-002":dict(match_from="shot-001", changes=dict(lin=dict(mood="happy")))}
        path = self.root/"cast.json"
        batch.write(path, spec)
        out = self.root/"story"
        args = story_direct.arguments(["--prompt","Lin listens. She points.", "--world",str(path),
                                       "--out",str(out),"--transition","cuts"])
        _,board,plan = story_direct.prepare(args)
        self.assertNotIn("keyframe",plan["shots"][1])
        path.unlink()
        shots = batch.parse(out/"plan.json", self.root)
        self.assertIn("mood happy", shots["shot-002"].direction["prompt"])
        self.assertIn("mood calm", shots["shot-001"].source["keyframe"])
        self.assertEqual(shots["shot-002"].source["match_from"],"shot-001")
        html = (out/"storyboard.html").read_text()
        self.assertIn("&lt;script&gt;",html)
        self.assertIn("Match shot-001",html)
        self.assertNotIn("<script>",html)

    def test_bad_world_before_render(self):
        from tools import story_direct
        path = self.root/"cast.json"
        batch.write(path, dict(cast(), shots={"shot-999":{}}))
        out = self.root/"bad"
        args = story_direct.arguments(["--prompt","A robot.", "--world",str(path),"--out",str(out)])
        with self.assertRaises(ValueError):
            story_direct.prepare(args)
        self.assertFalse(out.exists())
