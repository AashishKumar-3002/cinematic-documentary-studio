import argparse
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from studio_backend import benchmark
from studio_backend.adapters import registry
from studio_backend.contracts import Render, GenerationOptions
from studio_backend.service import ROOT
from tests.quality.test_subject_sharpness import SubjectSharpnessTests as Fixture


class ProductionBenchmarkTests(unittest.TestCase):
    def test_generation_contract_and_graph(self):
        args = argparse.Namespace(shot=["A moving tram","A station platform"], prompt="", role="cinematic",
            frames=49, bits=None, timeout=900, memory_wait=0, quality="production", negative_prompt="blur",
            steps=40, vision="required")
        steps = benchmark.neural_steps(args, [], "b"*64)
        self.assertEqual([s.id for s in steps], ["shot-01","qa-01","shot-02","qa-02","compose","mix"])
        self.assertEqual(steps[0].operation.generation.quality, "production")
        self.assertEqual(steps[1].operation.review.sharpness, "required")
        self.assertEqual([s.step for s in steps[4].sources], ["shot-01","shot-02"])
        with tempfile.TemporaryDirectory() as tmp, patch.object(registry,"video_python",return_value=Path(sys.executable)):
            cmd, _, _ = registry.video_build(ROOT,Path(tmp),steps[0].operation.model_dump(),[])
            self.assertEqual(cmd[cmd.index("--quality")+1],"production")
            self.assertIn("--negative-prompt=blur",cmd)
            self.assertEqual(cmd[cmd.index("--steps")+1],"40")
        with self.assertRaises(ValueError):
            registry.validate(Render(capability="video.compose",slot="edit",generation=GenerationOptions()),["video"])

    def test_external_footage_to_master(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            a=folder/"a"; a.mkdir()
            b=folder/"b"; b.mkdir()
            clip1=Fixture().make_clip(a)
            clip2=Fixture().make_clip(b)
            sound=folder/"sound.wav"
            benchmark.ff("-f","lavfi","-i","sine=frequency=440:sample_rate=48000","-t",6,sound)
            out=folder/"out"
            # A human-review-only candidate MUST NOT be reported as a production pass.
            code=benchmark.main(["--quality","production","--vision","off","--shot","Moving textured square",
                "--footage",str(clip1),"--shot","Moving textured square from another camera",
                "--footage",str(clip2),"--audio-file",str(sound),"--out",str(out)])
            report=json.loads((out/"benchmark.json").read_text())
            self.assertEqual(code,2,report)
            self.assertEqual(report["status"],"needs_review")
            self.assertEqual(report["state"],"completed_draft",report)
            self.assertTrue((out/"master.mp4").is_file())
            self.assertTrue((out/"qa-01.json").is_file())
            self.assertTrue(report["review"]["audio"])
            self.assertTrue(all(r["state"]=="accepted" for r in report["steps"]))

    def test_external_defect_retains_report_and_stops_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            a=folder/"a"; a.mkdir()
            b=folder/"b"; b.mkdir()
            clip1=Fixture().make_clip(a,soft=True)
            clip2=Fixture().make_clip(b)
            out=folder/"out"
            code=benchmark.main(["--quality","production","--vision","off","--shot","Moving object",
                "--footage",str(clip1),"--shot","Another object","--footage",str(clip2),"--out",str(out)])
            report=json.loads((out/"benchmark.json").read_text())
            self.assertEqual(code,2)
            self.assertEqual(report["state"],"waiting_review")
            self.assertTrue((out/"qa-01.json").is_file())
            self.assertFalse((out/"master.mp4").exists())

    def test_subtle_brightness_drift_is_not_evidence_of_action(self):
        from studio_backend.adapters.operations import review
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            video = folder / "drift.mp4"
            benchmark.ff("-f", "lavfi", "-i", "nullsrc=s=192x108:r=4,geq=lum=100+N:cb=128:cr=128",
                         "-frames:v", 8, "-c:v", "libx264", video)
            for intent in ("moving", "hold"):
                review(folder, dict(review=dict(motion=intent, require_audio=False, vision="off")), video)
                report = json.loads((folder / "review.json").read_text())
                self.assertEqual("limited_motion" in report["events"], intent == "moving")
