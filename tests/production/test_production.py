from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from tools import hybrid, local_cut, production, production_cadence as cadence
from tools import production_motion as motion, production_sound as sound
from tools import video_batch, video_continuity, video_strategy, video_sequence


class Production(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_budget(self):
        pin = dict(size=[512,320],system=dict(device="mps",memory_gib=16),backend="mlx-native")
        live = dict(required_mib=7168,budget_mib=11400,cuda_free_mib=7600)
        self.assertEqual(production.native_size(pin,49,live),[640,384])
        self.assertEqual(production.native_size(pin,89,live),pin["size"])
        self.assertEqual(production.native_size(pin,49,dict(live,budget_mib=8000)),[512,320])
        pin.update(backend="ltx",size=[320,192])
        pin["system"].update(device="cuda",vram_mib=4096)
        self.assertEqual(production.native_size(pin,49,live),[320,192])
        pin["system"]["vram_mib"]=8192
        self.assertEqual(production.native_size(pin,49,live),[512,320])
        self.assertEqual(production.geometry([320,512])[0],(1080,1920))

    def test_recovery_does_not_probe(self):
        path = self.root/"pin.json"
        pin = dict(size=[512,320],system=dict(device="mps",memory_gib=16),
                   backend="mlx-native",model="test",sha256="sha")
        video_batch.write(path,pin)
        with patch("tools.ltx_pin.resolve"), patch("tools.ltx_pin.pin_path",return_value=path):
            for review in (False,True):
                ready = SimpleNamespace(ROOT=self.root)
                if not review:
                    ready.execution_probe = lambda *a: dict(required_mib=7168,budget_mib=11500)
                    ready.require_ready = lambda row: None
                renderer = video_sequence.Renderer(ready,self.root,4,0,review_only=review)
                renderer.production_frames = 49
                self.assertEqual(renderer.pin("image-to-video")["size"],[640,384])
                self.assertEqual(video_batch.read(path),pin)

    def test_walk_plate(self):
        image = self.root/"ref.png"
        Image.new("RGB",(512,320),"navy").save(image)
        out = self.root/"test"
        argv = ["--studio","anime","--image",str(image),"--frames","49","--quality","production",
                "--file","generation/examples/rain-walker.txt","--out",str(out),"--audio","auto",
                "--walk-box","1=.1,.02,.5,.95","--plan-only"]
        self.assertEqual(hybrid.main(argv),0)
        self.assertFalse((out/"audio").exists())
        report = video_batch.read(out/"hybrid.json")
        self.assertEqual([e["at"] for e in report["planned_tracks"] if "at" in e],[12,36])
        shot = video_batch.read(out/"plan.json")["shots"][0]
        beat = video_batch.read(out/"storyboard.json")["shots"][0]
        args = SimpleNamespace(walk_bounds={beat["id"]:[.1,.02,.5,.95]},guide_strength=.35)
        motion.guide(out,shot,beat,{},args)
        self.assertTrue(shot["track_walk"])
        self.assertLess(shot["guidance"]["strength"],.35)
        local_cut.verify(out/shot["guidance"]["video"],24,49,moving=True)
        self.assertEqual(video_strategy.corrections(["tracking_static"]),["tracking"])

    def test_world_and_sound(self):
        out = self.root/"out"
        source = self.root/"world.json"
        world = dict(version=1, entities={"roof":dict(kind="location",description="Slate roof")},
                     shots={"shot-001":dict(present=["roof"])})
        video_batch.write(source,world)
        status = hybrid.main(["--prompt","Rain falls on the roof.","--quality","production",
                              "--world",str(source),"--out",str(out),"--plan-only"])
        self.assertEqual(status,0)
        self.assertEqual(video_batch.read(out/"plan.json")["world"],world)
        self.assertEqual(video_batch.read(out/"auto-audio.json")["tracks"][0]["effect"],"rain")

    def test_auto_steps(self):
        from contextlib import nullcontext
        from tools import story_direct
        movie = self.root/"walk.mp4"
        local_cut.run("ffmpeg","-nostdin","-f","lavfi","-i","testsrc2=s=160x96:r=24",
                      "-frames:v","49",movie)
        for hits, expected, method in [([0,33],[0,33],"heel_estimate"),([9],[12,36],"planned")]:
            args = story_direct.arguments(["--file","generation/examples/rain-walker.txt",
                      "--clip",f"1={movie}","--quality","production","--pose-model",str(movie),
                      "--out",str(self.root/method)],hybrid=True)
            production.configure(args)
            root,board,plan = story_direct.prepare(args)
            args.vision = None
            evidence = dict(untracked=0,contacts=hits)
            with patch("tools.pose_capture.detector",return_value=nullcontext(object())), \
                 patch.object(motion,"landmarks",return_value=None), \
                 patch.object(motion,"contact_check",return_value=evidence):
                self.assertEqual(story_direct.render(args,root,board,plan),0)
            result = video_batch.read(root/"audio"/"contacts.json")["shot-001"]
            self.assertEqual(result,dict(method=method,frames=expected))
            local_cut.verify(root/"edit"/"master.mp4",24,49,sound=True)

    def test_pose(self):
        still = [[(.1,.8)]*33 for _ in range(10)]
        drift = [[(.1+i*.04,.8)]*33 for i in range(10)]
        self.assertEqual(motion.contact_check(still,[0]*10)["status"],"tracked")
        self.assertEqual(motion.contact_check(drift,[0]*10)["status"],"possible_slide")
        self.assertEqual(motion.contact_check(drift,[.04]*10)["status"],"tracked")
        self.assertEqual(motion.contact_check([None]*10,[0]*10)["status"],"unverified")

    def test_cadence(self):
        for interval in (2,3):
            self.assertEqual(cadence.pattern(([5]+[.4]*(interval-1))*9)["period"],interval)
        self.assertIsNone(cadence.pattern([0]*39))
        self.assertIsNone(cadence.pattern([3,4,5]*10))
        self.assertIsNone(cadence.pattern([60]+[5,0,0]*8))

    def test_cadence_repair(self):
        movie = self.root/"test.mp4"
        local_cut.run("ffmpeg","-nostdin","-f","lavfi","-i","testsrc2=s=160x96:r=8",
                      "-vf","fps=24","-frames:v","48",movie)
        info = dict(size=[160,96],shots=[dict(start=0,end=24,id="a"),dict(start=24,end=48,id="b")])
        self.assertFalse(cadence.repair(movie,info,self.root,{},"preserve"))
        result = cadence.repair(movie,info,self.root,{},"auto")
        self.assertEqual(set(result),{1,2})
        for path,offset in result.values():
            local_cut.verify(path,24,24-offset)

    def test_quiet_and_missing(self):
        movie = self.root/"test.mp4"
        local_cut.run("ffmpeg","-nostdin","-f","lavfi","-i","anullsrc=r=48000:cl=stereo",
                      "-t","1",movie)
        rows = [dict(id="a",start=0,end=24)]
        events = {}
        sound.review(movie,rows,True,events,{})
        self.assertIn("quiet_audio_a", events)
        sound.review(movie,rows,None,events,{})
        self.assertIn("missing_audio", events)

    def test_master(self):
        movie = self.root/"test.mp4"
        local_cut.run("ffmpeg","-nostdin","-f","lavfi","-i","testsrc2=s=160x96:r=24",
                      "-frames:v","17",movie)
        out = self.root/"output"
        result = hybrid.main(["--prompt","The harbour in the rain.","--clip",f"1={movie}",
                              "--out",str(out),"--quality","production","--upscaler","lanczos",
                              "--vision","off","--faces","off"])
        # Synthetic test patterns contain no face; face review has dedicated tests.
        self.assertEqual(result,0)
        report = video_batch.read(out/"hybrid.json")
        self.assertEqual(report["source_size"],[160,96])
        self.assertEqual(report["output_size"],[1920,1080])
        self.assertGreater(report["sound"]["after"]["rms_dbfs"],-38)
        self.assertLess(report["sound"]["after"]["peak_dbfs"],0)
        self.assertEqual(report["sound"]["after"]["samples_per_channel"],34000)
        local_cut.verify(out/"finish/master.mp4",24,17,sound=True)

    def test_tracking_check(self):
        movie = self.root/"walk.mp4"
        local_cut.run("ffmpeg","-nostdin","-f","lavfi","-i",
                      "testsrc2=s=160x96:r=24,drawbox=x=0:y=0:w=40:h=ih:color=black:t=fill",
                      "-frames:v","25",movie)
        with patch.object(motion,"ground",return_value=0):
            result = video_continuity.examine(movie,direction=dict(camera="track",track_walk=True))
        self.assertIn("tracking_static",result["events"])
