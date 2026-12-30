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

    def test_perspective_and_orbit(self):
        from tools.cine_camera import path, project
        for t in (0,.3,.8,1):
            x,y,z,_ = path("orbit",t,5)
            self.assertAlmostEqual(x*x+(5-z)**2,25)
            a,b = project([[0,0,5],[0,0,9]],(x,y,z),(0,0,5),40,(640,360))
            self.assertAlmostEqual(a[0],320)
            self.assertLess(a[2],b[2])

    def test_lighting_continuity(self):
        b = story_plan.compile_story("A bridge at night. Then she runs. At noon she returns.")
        cine_direction.direct(b)
        self.assertEqual([s["light"] for s in b["shots"]],["night","night","day"])

    def test_effects_are_seekable_and_debris_settles(self):
        from tools.cine_effects import apply,bounce,KINDS
        from PIL import Image
        def frame(t):
            return apply(Image.new("RGB",(320,180)),t,[dict(kind=k,wind=32) for k in KINDS],23)
        self.assertEqual(frame(.4).tobytes(),frame(.4).tobytes())
        self.assertNotEqual(frame(.4).tobytes(),frame(.6).tobytes())
        self.assertEqual(bounce(7,0,390),0)
        self.assertGreater(bounce(.2,0,390),0)

    def test_timed_alpha_and_media_bounds(self):
        from tools.cine_composite import composite,source
        from PIL import Image
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            Image.new("RGBA",(8,8),(255,0,0,128)).save(root/"a.png")
            layer = dict(src="a.png",start=1,opacity=.5)
            a,b = composite(root,dict(frames=2,layers=[layer]))
            self.assertEqual(a.getpixel((640,360)),(0,0,0))
            self.assertEqual(b.getpixel((640,360)),(64,0,0))
            with self.assertRaises(ValueError):
                source(root,"../a.png")

    def test_grade(self):
        from tools.cine_grade import grade,curve,LOOKS
        from PIL import Image
        ramp = Image.linear_gradient("L").convert("RGB")
        self.assertEqual(grade(ramp,{}).tobytes(),ramp.tobytes())
        for look in LOOKS:
            for i in range(3):
                c = curve(look)[256*i:256*(i+1)]
                self.assertEqual(c,sorted(c))

    def test_pace_dissolve_and_bounds(self):
        from tools.cine_edit import compile_edit
        from pathlib import Path
        spec = dict(version=1,shots=[dict(set="watch",beat="detail"),dict(set="watch",beat="reflect")])
        a,b = compile_edit(spec,Path.cwd())
        self.assertEqual((a["end"],b["start"],b["end"]),(48,36,132))
        spec["shots"][0]["bloom"] = float("nan")
        with self.assertRaises(ValueError):
            compile_edit(spec,Path.cwd())

    def test_restoration_is_explicit(self):
        from tools.cine_edit import polish
        self.assertEqual(polish((512,320),1,False),((512,320),[]))
        size,filters = polish((512,320),2,True)
        self.assertEqual(size,(1024,640))
        self.assertEqual([f.split("=")[0] for f in filters],["hqdn3d","scale","unsharp"])


class Finish(unittest.TestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from tools.studio_runtime import find_tool
        from tools.cine_edit import main
        if not all(find_tool(tool,False) for tool in ("ffmpeg","ffprobe")):
            self.skipTest("FFmpeg tools unavailable")
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run_cli = main

    def test_rejected_output_and_protected_destinations(self):
        import json
        from PIL import Image
        Image.new("RGB",(1280,720)).save(self.root/"a.png")
        path = self.root/"spec.json"
        shot = dict(frames=6,moving=True,layers=[dict(src="a.png")])
        path.write_text(json.dumps(dict(version=1,shots=[shot])))
        out = self.root/"finished"
        args = [str(path),"--out",str(out)]
        self.assertEqual(self.run_cli(args),2)
        data = json.loads((out/"cinema.json").read_text())
        self.assertEqual(set(data["events"]),{"black","possible_freeze"})
        self.assertTrue((out/"master.mp4").is_file())
        self.assertTrue((out/"review.html").is_file())
        with self.assertRaises(SystemExit):
            self.run_cli(args)

    def test_finish_with_sound_captions_and_integrity(self):
        from tools import local_cut
        from tools.video_characters import digest
        import json
        src = self.root/"master.mp4"
        local_cut.run("ffmpeg","-f","lavfi","-i","testsrc2=s=160x90:r=24:d=1",
                      "-f","lavfi","-i","anullsrc=r=48000:cl=stereo:d=1","-c:v","libx264","-c:a","aac",src)
        info = dict(format="studio-master-v1",size=[160,90],frames=24,fps=24,sha256=digest(src),
                    audio="directed",shots=[dict(start=0,end=24)])
        path = self.root/"timeline.json"
        path.write_text(json.dumps(info))
        (self.root/"captions.srt").write_bytes(b"caption")
        out = self.root/"graded"
        args = ["--edit",str(self.root),"--scale","2","--restore","--out",str(out)]
        self.assertEqual(self.run_cli(args),0)
        self.assertEqual(json.loads((out/"cinema.json").read_text())["size"],[320,180])
        self.assertEqual((out/"captions.srt").read_bytes(),b"caption")
        def audio(movie):
            return local_cut.run("ffmpeg","-i",movie,"-map","0:a:0","-c","copy","-f","hash","-")
        self.assertEqual(audio(src),audio(out/"master.mp4"))
        path.write_text(json.dumps(dict(info,sha256="changed")))
        args[-1] = str(self.root/"bad")
        with self.assertRaises(SystemExit):
            self.run_cli(args)
        self.assertFalse((self.root/"bad").exists())

    def test_dissolve_duration_and_short_plate(self):
        import json
        from tools import local_cut
        from PIL import Image
        spec = self.root/"r.json"
        for name in ("red","blue"):
            Image.new("RGB",(1280,720),name).save(self.root/(name+".png"))
        def shot(name):
            return dict(frames=6,beat="reflect",layers=[dict(src=name)])
        spec.write_text(json.dumps(dict(version=1,shots=[shot("red.png"),shot("blue.png")])))
        out = self.root/"mix"
        self.assertEqual(self.run_cli([str(spec),"--out",str(out)]),0)
        local_cut.verify(out/"master.mp4",24,10)
        spec.write_text(json.dumps(dict(version=1,shots=[dict(shot("mix/master.mp4"),frames=11)])))
        with self.assertRaises(SystemExit):
            self.run_cli([str(spec),"--out",str(self.root/"too-long")])
        self.assertFalse((self.root/"too-long").exists())
