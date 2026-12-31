"""Offline scene tests use real decoded clips and replace model inference only."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import Mock

from tests.fixtures.media import Files, movie, picture
from tools import video_batch as batch, video_reference


class Scene(Files):
    def setUp(self):
        super().setUp()
        self.plan, self.out = self.root/"plan.json", self.root/"scene"
        self.a = movie(self.root/"a.mp4", [picture(10+i*2) for i in range(9)])
        self.b = movie(self.root/"b.mp4", [picture(26+i*2) for i in range(9)])
        self.shots = [dict(id="one", image=self.image.name, prompt="approach"),
                      dict(id="two", continue_from="one", prompt="continue")]
        self.engine = Mock()
        self.engine.pin.return_value = dict(size=[160,96], model="fixture", sha256="test", bits=4)

    def execute(self, *clips, **options):
        sources = iter(clips)
        def draw(folder, *args, **kwargs):
            folder.mkdir(parents=True)
            return shutil.copyfile(next(sources), folder/"generated.mp4")
        self.engine.draw.side_effect = draw
        self.plan.write_text(json.dumps(dict(version=1, defaults=dict(frames=9,retries=0),shots=self.shots)))
        return batch.run(self.plan, self.out, self.engine, self.root, **options)

    def report(self):
        return batch.read(self.out/"sequence.json")

    def test_final_frame_and_invalidation(self):
        self.assertEqual(self.execute(self.a,self.b),0)
        first = self.report()["shots"]["two"]
        ref = self.engine.draw.call_args.kwargs["reference"]
        self.assertEqual(video_reference.still(ref).tobytes(), video_reference.frame(self.a, 8/24).tobytes())
        self.assertEqual(self.execute(),0)
        self.assertEqual(self.engine.draw.call_count,2)
        other = movie(self.root/"alt.mp4", [picture(10+2*i+(i%2)) for i in range(9)])
        self.assertEqual(self.execute(other,self.b,redo=["one"]),0)
        self.assertNotEqual(first["video"], self.report()["shots"]["two"]["video"])
        ref = self.engine.draw.call_args.kwargs["reference"]
        ref.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "handoff changed"):
            self.execute()

    def test_rejection_blocks_descendants_only(self):
        self.shots.append(dict(id="cut", image=self.image.name, prompt="new angle"))
        still = movie(self.root/"still.mp4",[picture()]*9)
        self.assertEqual(self.execute(still,self.a),2)
        report = self.report()["shots"]
        self.assertEqual(report["two"]["missing_predecessor"],"one")
        self.assertEqual(report["cut"]["status"],"accepted")
        self.assertEqual(self.engine.draw.call_count,2)

    def test_invalid_chain_fails_before_inference(self):
        for bad in (dict(continue_from="two"),dict(continue_from="later"),dict(image=self.image.name)):
            self.shots[1].update(bad)
            with self.assertRaises(ValueError):
                self.execute()
        self.engine.pin.assert_not_called()

    def footage(self):
        del self.shots[0]["image"]
        self.shots[0]["clip"] = self.a.name
        self.shots[1]["clip"] = self.b.name
        self.assertEqual(self.execute(),0)
        self.engine.pin.assert_not_called()

    def test_local_review_and_resume(self):
        self.footage()
        self.assertEqual(self.execute(review_only=True),0)
        self.engine.draw.assert_not_called()
        row = self.report()["shots"]["two"]
        self.assertEqual((self.out/row["video"]).read_bytes(),self.b.read_bytes())
        (self.out/row["video"]).write_bytes(b"oops")
        with self.assertRaisesRegex(ValueError,"footage copy"):
            self.execute(review_only=True)

    def test_clip_to_generated(self):
        self.shots[0] = dict(id="one",clip=self.a.name,prompt="start")
        self.assertEqual(self.execute(self.b),0)
        self.engine.draw.assert_called_once()
        self.shots[1].update(clip=self.b.name,frames=12)
        with self.assertRaisesRegex(ValueError,"12 frames"):
            self.execute()
        self.engine.draw.assert_called_once()

    def test_master_overlap_cut_and_immutable_destination(self):
        from tools.video_assembly import assemble
        from tools.local_cut import verify
        self.shots.append(dict(id="cut",clip=self.a.name,prompt="angle"))
        self.footage()
        dest = self.root/"edit"
        self.assertEqual(assemble(self.out,dest),0)
        verify(dest/"master.mp4",24,26)
        timeline = batch.read(dest/"timeline.json")
        self.assertEqual([r["start"] for r in timeline["shots"]],[0,9,17])
        self.assertEqual(len(timeline["joins"]),1)
        with self.assertRaisesRegex(ValueError,"new folder"):
            assemble(self.out,dest)

    def test_no_publication_on_change(self):
        from tools.video_assembly import assemble
        self.footage()
        report = self.report()
        dest = self.root/"failed"
        report["status"] = "needs_review"
        batch.write(self.out/"sequence.json",report)
        with self.assertRaisesRegex(ValueError,"passing"):
            assemble(self.out,dest)
        report["status"] = "passed"
        batch.write(self.out/"sequence.json",report)
        (self.out/report["shots"]["two"]["video"]).write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError,"selection"):
            assemble(self.out,dest)
        self.assertFalse(dest.exists())

    def test_audio_alignment_after_silent_shot(self):
        from tools.local_cut import run, verify
        sound = self.root/"sound.mp4"
        run("ffmpeg","-i",self.b,"-f","lavfi","-i","anoisesrc=d=0.375:r=48000:a=0.1",
            "-c:v","copy","-c:a","aac",sound)
        self.b = sound
        self.footage()
        dest = self.root/"mix"
        subprocess.run([sys.executable,"video.py","assemble",self.out,"--out",dest],check=True)
        verify(dest/"master.mp4",24,17,sound=True)
        pcm = run("ffmpeg","-i",dest/"master.mp4","-map","0:a","-ac","1","-f","s16le","-")
        self.assertFalse(any(pcm[:32000]))
        self.assertTrue(any(pcm[38000:60000]))

    def test_mixed_dimensions_on_cut(self):
        from tools.video_assembly import assemble
        from tools.local_cut import run
        alternate = self.root/"square.mp4"
        run("ffmpeg","-i",self.b,"-vf","scale=128:128,setsar=1",alternate)
        self.b = alternate
        self.footage()
        with self.assertRaisesRegex(ValueError,"Aspect ratio"):
            assemble(self.out,self.root/"wrong")
        del self.shots[1]["continue_from"]
        self.assertEqual(self.execute(),0)
        dest = self.root/"padded"
        assemble(self.out,dest)
        timeline = batch.read(dest/"timeline.json")
        self.assertEqual(timeline["size"],[160,96])
        self.assertEqual(timeline["frames"],18)
        self.assertLess(max(video_reference.frame(dest/"master.mp4",.5).getpixel((4,40))),10)

    def test_sequence_export_option_and_dry_run(self):
        from tools import video_sequence
        from types import SimpleNamespace
        from unittest.mock import patch
        import os
        self.footage()
        dest = self.root/"sequence edit"
        cmd = ["sequence",str(self.plan),"--out",str(self.out),"--assemble",str(dest)]
        ready = SimpleNamespace(ROOT=self.root)
        with patch.dict(os.environ):
            self.assertEqual(video_sequence.main(ready,cmd+["--dry-run"]),0)
            self.assertFalse(dest.exists())
            self.assertEqual(video_sequence.main(ready,cmd),0)
            self.assertTrue((dest/"master.mp4").exists())
            self.assertEqual(video_sequence.main(ready,cmd),1)
