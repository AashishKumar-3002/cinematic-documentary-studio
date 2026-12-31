"""Offline audio, performance and master export tests. No model or network required."""
import wave
from unittest.mock import patch

import numpy as np

from tests.fixtures.media import Files, movie, picture
from tools import story_animatic, story_direct, video_assembly, video_batch as batch
from tools import video_mix, video_speech as speech


class Audio(Files):
    def setUp(self):
        super().setUp()
        self.spec = self.root/"radio scene.json"
        self.out = self.root/"my edit"
        self.burst = np.random.default_rng(7).integers(-14000,14000,size=2000*6,dtype="<i2")
        speech.write_wav(self.root/"take one.wav", self.burst.tobytes())
        self.line = dict(shot="shot-002", speaker="scout", at=2,
                         recording="take one.wav", text="It's <here>!", emotion="worried")
        self.audio = dict(version=1, sync="estimated", voices={"scout":{}, "radio":{}},
                          lead="scout", lines=[self.line])

    def plan(self, *more):
        batch.write(self.spec,self.audio)
        args = story_direct.arguments(["--prompt","Scout listens. Then it points.",
            "--audio",str(self.spec),"--out",str(self.out), "--transition","follow",*more])
        return story_direct.prepare(args)

    def test_sync_follows_retained_frames(self):
        _, board, plan = self.plan("--frames","9")
        score = batch.read(self.out/"audio/score.json")
        self.assertEqual(board["frames"],17)
        self.assertEqual(score["lines"][0]["start"],11)
        self.assertIn("worried",plan["shots"][1]["motion"])
        self.assertIn("&lt;here&gt;",(self.out/"storyboard.html").read_text())
        self.assertIn("00:00:00,458 --> 00:00:00,708",(self.out/"audio/captions.srt").read_text())
        poses = [frame["actors"]["lead"] for frame in story_animatic.actor(board)]
        self.assertNotIn("viseme",poses[10])
        self.assertEqual([p["viseme"] for p in poses[11:]],score["lines"][0]["shapes"])
        self.assertEqual(poses[-1]["brow"],7)

    def test_offscreen_line_does_not_animate_lead(self):
        self.line["speaker"] = "radio"
        _,board,plan = self.plan()
        self.assertNotIn("here",plan["shots"][1]["motion"])
        self.assertFalse(any("viseme" in f["actors"]["lead"] for f in story_animatic.actor(board)))

    def test_auto_grow_and_retime_following_cut(self):
        self.line.update(shot="shot-001",at=48)
        self.audio["lines"].append(dict(self.line,shot="shot-002",at=0))
        _,board,plan = self.plan()
        first = plan["shots"][0]["frames"]
        self.assertEqual(first,57)
        self.assertEqual(board["shots"][1]["dialogue"][0]["start"],first)

    def test_overflow_overlap_and_bad_asset_stop_planning(self):
        for invalid in (dict(at=3),dict(recording="../other.wav"),dict(emotion="missing"),
                        dict(speaker="missing"),dict(at=-1)):
            self.audio["lines"] = [dict(self.line,**invalid)]
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.plan("--frames","9")
            self.assertFalse(self.out.exists())
        self.audio["lines"] = [self.line,self.line]
        with self.assertRaisesRegex(ValueError,"Overlapping"):
            self.plan()

    def test_provided_mouth_cues(self):
        self.line.update(cues="mouth.json")
        batch.write(self.root/"mouth.json",dict(mouthCues=[
            dict(start=0,end=.125,value="A"),dict(start=.125,end=.25,value="F")]))
        _,board,_ = self.plan()
        self.assertEqual(board["shots"][1]["dialogue"][0]["shapes"],list("AAAFFF"))

    def test_modified_audio_or_timing_cannot_be_reused(self):
        _,board,_ = self.plan()
        rows = board["shots"]
        with self.assertRaisesRegex(ValueError,"different shot"):
            video_mix.inspect(self.out/"audio",rows[::-1])
        (self.out/"audio/line-001.wav").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"Changed audio"):
            video_mix.inspect(self.out/"audio",rows)

    def test_duck_and_loop_on_both_channels(self):
        # Channel-independent test noise stands in for a supplied music bed.
        speech.write_wav(self.root/"bed.wav",self.burst[:310].tobytes())
        self.audio["tracks"] = [dict(bus="music",file="bed.wav",loop=True,db=0)]
        self.line.update(shot="shot-001",at=7)
        _, board, _ = self.plan()
        stages = []
        for duck in (-20,0):
            config = batch.read(self.out/"audio/score.json")
            config["duck_db"] = duck
            batch.write(self.out/"audio/score.json",config)
            stage = self.root/f"mix{duck}"
            stage.mkdir()
            path = video_mix.mix(self.out/"audio",board["shots"],stage,stage)
            pcm = np.fromfile(path,dtype="<i2").reshape(-1,2000,2)
            self.assertEqual(len(pcm),board["frames"])
            self.assertLessEqual(np.abs(pcm.astype(float)).max(),.881*32768)
            stages.append(pcm)
        np.testing.assert_array_equal(stages[0][:6],stages[1][:6])
        self.assertLess(stages[0][10].std(),stages[1][10].std())
        self.assertGreater(stages[0][-4].std(),0)

    def test_footage_remix_without_regeneration(self):
        a = movie(self.root/"a.mp4",[picture(10+2*i) for i in range(9)])
        b = movie(self.root/"b.mp4",[picture(26+2*i) for i in range(9)])
        batch.write(self.spec,self.audio)
        args = ["--prompt","One. Two.","--transition","follow","--clip","1="+str(a),
                "--clip","2="+str(b),"--render","--audio",str(self.spec),"--out",str(self.out)]
        self.assertEqual(story_direct.main(args),0)
        meta = batch.read(self.out/"edit/timeline.json")
        self.assertEqual(meta["audio"],"directed")
        self.assertEqual(meta["frames"],17)
        self.assertEqual(batch.read(self.out/"edit/mix.json")["samples"],34000)
        self.assertTrue((self.out/"edit/captions.srt").is_file())
        with patch("tools.video_speech.prepare",side_effect=AssertionError("resynthesized")):
            video_assembly.assemble(self.out/"takes",self.root/"reuse",audio=self.out/"audio")
        self.assertEqual(video_assembly.assemble(self.out/"takes",self.root/"remix",audio=self.spec),0)

    def test_flite_speech_as_data(self):
        if not speech.flite_available():
            self.skipTest("FFmpeg lacks Flite")
        del self.line["recording"]
        self.audio["voices"]["scout"].update(engine="flite", name="slt")
        self.line["text"] = "Here, now: it's safe."
        _,board,_ = self.plan()
        cue = board["shots"][1]["dialogue"][0]
        self.assertEqual(cue["engine"],"flite")
        self.assertGreater(len(set(cue["shapes"])),2)

    def test_mac_and_windows_select_local_engines(self):
        with patch("tools.video_speech.shutil.which",return_value="available"):
            with patch("tools.video_speech.sys.platform","darwin"):
                self.assertEqual(speech.backend({}),"say")
            with patch("tools.video_speech.sys.platform","win32"), patch("tools.video_speech.os.name","nt"):
                self.assertEqual(speech.backend({}),"sapi")

    def test_foley_and_local_only_inputs(self):
        for kind in ("rain","train","click"):
            target = self.root/(kind+".wav")
            video_mix.effect(kind,4,target,3)
            with wave.open(str(target)) as wav:
                self.assertEqual(wav.getnframes(),8000)
                self.assertTrue(any(wav.readframes(8000)))
        self.audio["tracks"] = [dict(bus="music",file="https://example.invalid/file.mp3")]
        with self.assertRaises(ValueError):
            self.plan()

    def test_sequence_resume_preflight(self):
        from tools import video_sequence
        from types import SimpleNamespace
        import os
        self.plan()
        args = ["sequence", str(self.out/"plan.json"),"--audio",str(self.out/"audio"),"--assemble",
                str(self.out/"edit"),"--out",str(self.out/"takes")]
        ready = SimpleNamespace(ROOT=self.root)
        with patch.dict(os.environ), patch("tools.video_batch.run", return_value=75) as render:
            self.assertEqual(video_sequence.main(ready,args),75)
            (self.out/"audio/line-001.wav").write_bytes(b"changed")
            self.assertEqual(video_sequence.main(ready,args),1)
            render.assert_called_once()

    def test_generated_dispatch_and_resume_options(self):
        self.line.update(shot="shot-001",at=1)
        batch.write(self.spec,self.audio)
        with patch("tools.story_direct.subprocess.call",return_value=75) as command:
            result = story_direct.main(["--prompt","Scout salutes.","--audio",str(self.spec),
                                        "--out",str(self.out),"--render","--bits","4"])
        self.assertEqual(result,75)
        args = command.call_args.args[0]
        self.assertEqual(args[args.index("--audio")+1],str(self.out/"audio"))
        self.assertEqual(args[args.index("--assemble")+1],str(self.out/"edit"))
        self.assertFalse((self.out/"edit").exists())

    def test_background_source_opt_in_and_silent_voice(self):
        self.audio["source_db"] = -12
        _,board,_ = self.plan()
        source = self.root/"source.pcm"
        source.write_bytes(self.burst.tobytes()*board["frames"])
        pcm = video_mix.mix(self.out/"audio",board["shots"],self.root,self.root,source)
        self.assertGreater(np.fromfile(pcm,dtype="<i2",count=2000).std(),0)
        self.assertTrue(batch.read(self.root/"mix.json")["source_included"])
        speech.write_wav(self.root/"take one.wav",bytes(len(self.burst)*2))
        with self.assertRaisesRegex(ValueError,"silent"):
            speech.prepare(self.root,{},self.line,self.root/"silent.wav","estimated")
