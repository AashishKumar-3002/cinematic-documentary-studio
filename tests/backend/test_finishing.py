"""Real offline media/clock tests; the worker fixture is not a neural model."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from pydantic import ValidationError
from studio_backend.finishing import catalog, director, media
from studio_backend.finishing.options import FinishingOptions
from studio_backend.resources import ExecutionPolicy
from studio_backend.service import Studio
from studio_backend.contracts import CreateProject, Render, InputRef


def strict(name):
    return ExecutionPolicy(mode="strict",provider=name)


class FinishingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.root=Path(cls.tmp.name)
        cls.source=cls.root/"source.mp4"
        media.ff("-f","lavfi","-i","testsrc2=s=160x96:r=24:d=1",
                 "-f","lavfi","-i","color=blue:s=160x96:r=24:d=1",
                 "-f","lavfi","-i","sine=frequency=440:sample_rate=48000:duration=2",
                 "-filter_complex","[0:v][1:v]concat=n=2:v=1:a=0[v]",
                 "-map","[v]","-map","2:a","-c:v","libx264","-threads","1","-c:a","aac",cls.source)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def options(self,**kwargs):
        return FinishingOptions(**(dict(resolution="source",window_frames=8,overlap=2,faces="off",
                upscaler=strict("lanczos"),interpolator=strict("preserve"))|kwargs))

    def test_scene_clock_audio_and_comparison(self):
        source_hash=catalog.digest(self.source)
        report=director.finish(self.source,self.root/"flow",self.options(fps=48,interpolator=strict("optical-flow"),compare=True))
        self.assertEqual(report["status"],"needs_review",report)
        self.assertIn(24,report["cuts"])
        self.assertEqual(report["result"]["frames"],96)
        self.assertEqual(report["result"]["fps"],"48")
        self.assertEqual(report["generated_frames"],46)
        self.assertEqual(report["held_frames"],2)
        self.assertEqual(report["audio_mode"],"packet-copy")
        self.assertEqual(media.audio_hash(self.source),media.audio_hash(self.root/"flow/master.mp4"))
        self.assertEqual(catalog.digest(self.source),source_hash)
        self.assertTrue((self.root/"flow/compare.mp4").is_file())
        self.assertEqual(report["max_window_frames"],12)
        # The frame immediately before a hard cut must still be from the old shot.
        extracted=media.extract(self.root/"flow/master.mp4",report["result"],47,49,self.root/"cut-frames")
        self.assertGreater(media.matched(media.read(extracted[0]),media.read(extracted[1]),(160,96))[0]["drift"],20)

    def test_cadence_and_rational_clock(self):
        report=director.finish(self.source,self.root/"anime",self.options(fps=48,style="anime"))
        self.assertEqual(report["status"],"technical_pass",report)
        self.assertEqual(report["generated_frames"],0)
        self.assertEqual(report["held_frames"],48)
        desc,*_=director.plan(self.source,self.options(fps=30,interpolator=strict("optical-flow")))
        self.assertTrue(desc["exact_subframes"])
        self.assertEqual(desc["frames"],60)
        self.assertEqual(desc["interpolation_grid"],5)

    def test_strict_failure_and_agent_boundary(self):
        report=director.finish(self.source,self.root/"bad",self.options(upscaler=strict("not-installed")))
        self.assertEqual(report["status"],"failed")
        self.assertFalse((self.root/"bad/master.mp4").exists())
        self.assertIn("not-installed",report["reason"])
        with self.assertRaises(ValidationError):
            self.options(model_path="/tmp/not-allowed")
        with self.assertRaises(ValidationError):
            self.options(overlap=4)

    def test_generic_worker_registration_pin_and_fallback(self):
        # Exercise the exact worker protocol, using an identity FFmpeg fixture.
        config=self.root/"workflows"
        config.mkdir()
        script=self.root/"worker.py"
        script.write_text('import sys,json,subprocess\nfrom pathlib import Path\n'
            'd=json.loads(Path(sys.argv[1]).read_text())\n'
            'subprocess.run(["ffmpeg","-v","error","-i",d["input"],"-vf",'
            'f"scale={d[\'width\']}:{d[\'height\']}","-an","-c:v","libx264","-crf","12",d["output"]],check=True)\n')
        weights=self.root/"fixture.weights"
        weights.write_bytes(b"test artifact, not a neural checkpoint")
        spec=dict(task="restore",runtime="worker",model="identity-fixture",revision="v1",
                  weights=[str(weights)],python=sys.executable,script=str(script),device="cpu",min_ram_mib=1024)
        (config/"fixture.json").write_text(json.dumps(spec))
        with patch.dict(os.environ,{"RUSHES_FINISH_WORKFLOWS":str(config),"RUSHES_FINISH_CACHE":str(self.root/"pins")}):
            opt=self.options(upscaler=strict("fixture"))
            report=director.finish(self.source,self.root/"fixture",opt)
            self.assertEqual(report["status"],"needs_review",report)
            self.assertEqual(report["upscaler"]["id"],"fixture")
            self.assertEqual(len(director.qualify(report,opt)),1)
            rows=catalog.discover(hashes=True)
            self.assertTrue(catalog.qualified(rows["fixture"],opt.style,report["scope"]))
            weights.write_bytes(b"changed")
            self.assertFalse(catalog.qualified(catalog.discover(hashes=True)["fixture"],opt.style,report["scope"]))
            # Unqualified explicit provider may fail; prefer mode retries a complete candidate.
            script.write_text("raise RuntimeError('fixture failed')")
            options=self.options(upscaler=ExecutionPolicy(mode="prefer",provider="fixture"))
            with patch.object(catalog,"torch_python",return_value=None):
                report=director.finish(self.source,self.root/"fallback",options)
            self.assertEqual(report["status"],"needs_review",report)
            self.assertEqual(report["upscaler"]["id"],"lanczos")
            self.assertEqual(report["attempts"][0]["stage"],"restore")
            self.assertIn("preferred_provider_unavailable",report["events"])

    def test_managed_job(self):
        s=Studio(self.root/"state")
        s.create(CreateProject(project="finish",title="Test finishing"))
        take=s.import_asset("finish","source",self.source)
        job=s.enqueue("finish",Render(capability="video.finish",slot="master",
            finishing=self.options(),inputs=[InputRef(take=take["id"])]))
        result=s.work_once()
        self.assertEqual(result["state"],"succeeded",s.job_log("finish",job["id"]))
        row=s.store.take("finish",result["result"]["take"])
        self.assertEqual(row["recipe"]["receipt"]["audio_mode"],"packet-copy")
        self.assertEqual(row["recipe"]["receipt"]["quality"],"technical_pass")


if __name__=="__main__":
    unittest.main()
