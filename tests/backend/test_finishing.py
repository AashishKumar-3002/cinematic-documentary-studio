"""Real offline media/clock tests; the worker fixture is not a neural model."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from pydantic import ValidationError
from studio_backend.finishing import catalog, director, media, timeline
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

    def test_similar_palette_cut_and_no_cross_window(self):
        # Two static shots with identical colour histograms, different geometry.
        # The old high scene-score threshold misses this mild hard edit.
        source=self.root/"similar.mp4"
        media.ff("-f","lavfi","-i","color=c=0x34445a:s=160x96:r=24:d=1,drawbox=x=0:y=0:w=80:h=96:color=0x55657b:t=fill",
                 "-f","lavfi","-i","color=c=0x34445a:s=160x96:r=24:d=1,drawbox=x=80:y=0:w=80:h=96:color=0x55657b:t=fill",
                 "-filter_complex","[0:v][1:v]concat=n=2:v=1:a=0[v]","-map","[v]",
                 "-c:v","libx264","-threads","1",source)
        meta=media.info(source)
        old=media.run("ffmpeg","-hide_banner","-i",source,"-vf","scale=160:90,select='gt(scene,0.32)',showinfo","-an","-f","null","-")
        self.assertNotIn(b"pts_time:1",old.stderr)
        evidence={}
        self.assertEqual(media.cuts(source,meta,self.options(),evidence=evidence),[24])
        self.assertIn(24,evidence["rgb_abrupt"])
        opt=self.options(fps=48,interpolator=strict("optical-flow"))
        report=director.finish(source,self.root/"similar-finished",opt)
        self.assertNotEqual(report["status"],"failed",report)
        self.assertEqual(report["cut_held_frames"],1)
        self.assertEqual(report["picture_timeline"]["cuts"],[48])
        self.assertEqual(report["scope"]["cut_policy"],media.CUT_POLICY)
        legacy=dict(report,scope={k:v for k,v in report["scope"].items() if k!="cut_policy"})
        with self.assertRaisesRegex(ValueError,"current cut policy"):
            director.qualify(legacy,opt)
        images=media.extract(self.root/"similar-finished/master.mp4",report["result"],46,49,self.root/"similar-frames")
        same=media.matched(media.read(images[0]),media.read(images[1]),(160,96))[0]["drift"]
        changed=media.matched(media.read(images[1]),media.read(images[2]),(160,96))[0]["drift"]
        self.assertLess(same,2.)
        self.assertGreater(changed,20.)
        # A hash-bound exported timeline is used even with detection disabled.
        timeline.write(source,timeline.record(48,24,[24],catalog.digest(source)))
        planned,*_=director.plan(source,self.options(detect_cuts=False))
        self.assertEqual(planned["cut_evidence"]["known"],[24])
        self.assertEqual(planned["cuts"],[24])
        s=Studio(self.root/"sidecar-state")
        s.create(CreateProject(project="sidecar",title="Export import"))
        take=s.import_asset("sidecar","source",source)
        self.assertEqual(take["recipe"]["receipt"]["picture_timeline"]["cuts"],[24])
        timeline.write(source,timeline.record(48,24,[24],"0"*64))
        with self.assertRaisesRegex(ValueError,"does not match"):
            s.import_asset("sidecar","source",source)
        with self.assertRaisesRegex(ValueError,"does not match"):
            director.plan(source,self.options(detect_cuts=False))

    def test_nested_episode_cuts_skip_dissolve_and_trim(self):
        rows=[dict(start=0,end=20,frames=26,trim_in=2,dissolve=0,shot_cuts=[1,8,24]),
              dict(start=20,end=42,frames=26,trim_in=2,dissolve=4,shot_cuts=[3,8,25]),
              dict(start=42,end=64,frames=22,trim_in=0,dissolve=0,shot_cuts=[11])]
        self.assertEqual(timeline.rows_cuts(rows,64),[6,26,42,53])

    def test_managed_compose_mix_finish_preserves_exact_timeline(self):
        s=Studio(self.root/"timeline-state")
        s.create(CreateProject(project="timeline",title="Timeline handoff"))
        take=s.import_asset("timeline","source",self.source)
        sound=self.root/"track.wav"
        media.ff("-f","lavfi","-i","sine=frequency=300:sample_rate=48000:duration=1",sound)
        track=s.import_asset("timeline","track",sound)
        def execute(op):
            job=s.enqueue("timeline",op)
            done=s.work_once()
            self.assertEqual(done["state"],"succeeded",s.job_log("timeline",job["id"]))
            return s.store.take("timeline",done["result"]["take"])
        # Intentionally cut between identical trims: no visual detector can infer this edit.
        edit=execute(Render(capability="video.compose",slot="edit",trims=[[0,12],[0,12]],
                            inputs=[InputRef(take=take["id"]),InputRef(take=take["id"])]))
        receipt=edit["recipe"]["receipt"]
        self.assertEqual(receipt["picture_timeline"]["cuts"],[12])
        mixed=execute(Render(capability="video.sound",slot="mix",inputs=[InputRef(take=edit["id"]),InputRef(take=track["id"])]))
        self.assertEqual(mixed["recipe"]["receipt"]["picture_timeline"]["cuts"],[12])
        self.assertEqual(mixed["recipe"]["receipt"]["picture_timeline"]["sha256"],mixed["blob"])
        result=execute(Render(capability="video.finish",slot="master",
                              finishing=self.options(fps=48,detect_cuts=False,interpolator=strict("optical-flow")),
                              inputs=[InputRef(take=mixed["id"])]))
        report=result["recipe"]["receipt"]
        self.assertEqual(report["cut_evidence"]["known"],[12])
        self.assertEqual(report["cut_held_frames"],1)
        self.assertEqual(report["picture_timeline"]["cuts"],[24])
        self.assertEqual(report["picture_timeline"]["sha256"],result["blob"])
        self.assertEqual(report["audio_mode"],"packet-copy")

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
