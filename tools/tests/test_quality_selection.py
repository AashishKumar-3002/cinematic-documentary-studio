import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from tools import director, local_cut as cut, production_engine as engine, quality_selection as quality


def make_plan():
    spec = dict.fromkeys("style genre tempo color aspect fps language angle".split(), "test")
    spec.update(fps="12", aspect="2:1")
    shots = []
    for i in range(2):
        shot = dict.fromkeys(director.FIELDS, "test")
        shot.update(
            id=str(i),
            scene="s",
            camera=dict.fromkeys(director.CAMERA, "test"),
            enter={"prop": "here"},
            exit={"prop": "here"},
            cue=i * 12 + 5,
            out=(i + 1) * 12,
        )
        shot["in"] = i * 12
        shot["take"] = dict(
            route="auto",
            need="motion",
            candidates=[
                dict(route="clip", src="flash.mp4", quality=100),
                dict(route="clip", src="good.mp4", quality=40),
            ],
        )
        shots.append(shot)
    return dict(
        spec=spec,
        canon={"prop": "test"},
        shots=shots,
        frames=24,
        delivery=dict(size=[192, 96], proof="0", audio="silent", visual_review={}),
    )


class Policy(unittest.TestCase):
    def test_policy(self):
        plan = make_plan()
        shot = plan["shots"][0]
        cfg = quality.policy(plan, shot)
        with self.assertRaises(ValueError):
            quality.require({}, cfg)
        plan["delivery"]["visual_review"] = {"max_warnings": True}
        with self.assertRaises(ValueError):
            quality.policy(plan, shot)
        del plan["delivery"]["visual_review"]
        self.assertIsNone(quality.policy(plan, shot))


@unittest.skipUnless(
    shutil.which("ffmpeg") and shutil.which("ffprobe") and importlib.util.find_spec("cv2"),
    "Needs FFmpeg and OpenCV",
)
class Correction(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "projects/demo"
        self.folder.mkdir(parents=True)
        self.plan = make_plan()
        self.export()
        self.movie("good", "null")
        self.movie("flash", "drawbox=color=white:t=fill:enable='eq(n,5)'")

    def movie(self, name, fx):
        cut.run(
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=gray:s=192x96:r=12:d=1",
            "-vf",
            "drawbox=x=10:y=30:w=30:h=30:color=blue:t=fill:enable='lt(n,6)'," + fx,
            "-c:v",
            "mpeg4",
            self.folder / (name + ".mp4"),
        )

    def export(self):
        engine.save_manifest(self.folder / "production.json", self.plan)
        (self.folder / "direction.csv").write_text("fixture")
        snap = engine.fingerprint(self.folder, ["production.json", "direction.csv"])
        manifest = {
            "editorial_gates": {"script": [dict(state="approved", version=1, artifacts={})]},
            "director": dict(
                script_version=1,
                plan_sha256=snap["production.json"],
                direction_sha256=snap["direction.csv"],
            ),
        }
        engine.save_manifest(self.folder / "project.json", manifest)

    def act(self, action, key=None):
        return cut.execute(self.root, "demo", action, key, "watched the cue")

    def test_switch_resume_and_final_gate(self):
        self.assertEqual(self.act("correct")["review_proof"], "0")
        self.act("review", "0")
        proof = engine.fingerprint(self.folder, cut.files(0))
        self.assertEqual(self.act("correct")["replaced"], ["1"])
        self.assertEqual(proof, engine.fingerprint(self.folder, cut.files(0)))
        with self.assertRaisesRegex(ValueError, "Review"):
            self.act("assemble")
        self.act("review", "1")
        data = cut.reviewed(self.folder, self.plan, 1, 1)
        self.assertEqual(data["selected"], 1)
        self.assertIn("lighting jump", data["routing"]["attempts"][0]["reason"])
        self.assertEqual(self.act("correct")["reused"], ["0", "1"])
        self.act("assemble")
        cut.final_artifacts(self.folder, 1, [cut.MASTER])
        with patch.object(cut.shot_review, "assess", return_value=dict(verdict="revise", evidence="wrong")):
            self.act("assess", "1")
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            cut.final_artifacts(self.folder, 1, [cut.MASTER])
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            self.act("correct", "1")

    def test_failed_alternatives_keep_prior(self):
        self.act("correct")
        previous = engine.fingerprint(self.folder, cut.files(0))
        shutil.copyfile(self.folder / "flash.mp4", self.folder / "good.mp4")
        with self.assertRaisesRegex(ValueError, "lighting jump"):
            self.act("correct")
        self.assertEqual(previous, engine.fingerprint(self.folder, cut.files(0)))
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.act("review", "0")

    def test_reference_change_invalidates(self):
        shutil.copyfile(self.folder / "good.mp4", self.folder / "ref.mp4")
        self.plan["delivery"]["visual_review"] = {"aligned": {"0": "ref.mp4"}}
        self.export()
        self.act("correct")
        self.act("review", "0")
        shutil.copyfile(self.folder / "flash.mp4", self.folder / "ref.mp4")
        with self.assertRaisesRegex(ValueError, "Stale"):
            cut.reviewed(self.folder, self.plan, 0, 1)

    def test_quality_opt_out_keeps_legacy_routing(self):
        del self.plan["delivery"]["visual_review"]
        self.export()
        self.act("render", "0")
        self.assertEqual(cut.reviewed(self.folder, self.plan, 0, 1, False)["selected"], 0)

    def test_lower_warning_count_beats_route_preference(self):
        self.plan["delivery"]["visual_review"] = {"max_warnings": 20}
        self.export()
        self.act("correct")
        data = cut.reviewed(self.folder, self.plan, 0, 1, False)
        self.assertEqual(data["selected"], 1)
        self.assertTrue(all(not row["reason"] for row in data["routing"]["attempts"]))
