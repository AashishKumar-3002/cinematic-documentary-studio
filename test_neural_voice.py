"""Local Phase 5.1 contracts. Downloading weights is never part of the tests."""
import json
import os
from unittest.mock import patch

import numpy as np
from PIL import Image

from test_reference_video import Files, movie, picture
from tools import lip_worker, neural_voice as nv, story_direct, video_batch as batch
from tools import performance, video_lipsync as lip, video_speech as speech
from tools.video_characters import digest


class Neural(Files):
    def test_resource_routes(self):
        self.assertIsNone(nv.route(dict(cuda_free_mib=4096,available_mib=8000)))
        self.assertEqual(nv.route(dict(cuda_free_mib=8000,available_mib=5000)),"cuda:0")
        self.assertEqual(nv.route(dict(cuda_free_mib=0,available_mib=13000)),"cpu")

    def test_duration_mapping(self):
        alignment = dict(samples=100,phones=[["m",0,25],["a",25,50],["u",50,75],["$",75,100]])
        cues = speech.aligned_cues(alignment,1)
        self.assertEqual("".join(performance.visemes(cues,24,24)), "A"*6+"D"*6+"F"*6+"X"*6)
        alignment["phones"][1][1] = 26
        with self.assertRaisesRegex(ValueError,"Discontinuous"):
            speech.aligned_cues(alignment,1)

    def test_cast_is_stable_across_resources(self):
        voice = {"engine":"neural","name":"joe","speaker":"Ryan"}
        mem = dict(cuda_free_mib=4096,available_mib=8000)
        with patch.object(nv,"runtime",return_value=self.image), patch.object(nv,"package"), \
             patch.object(nv,"qwen_ready",return_value=True), patch.object(nv,"resources",return_value=mem):
            first,pins = nv.cast({"scout":voice},{},{"scout"})
            self.assertEqual(first["scout"]["engine"],nv.PIPER)
            mem["cuda_free_mib"]=9000
            second,_ = nv.cast({"scout":voice},{"voice_lock":pins},{"scout"})
            self.assertEqual(first,second)
            with self.assertRaisesRegex(ValueError,"Changed voice"):
                nv.cast({"scout":dict(voice,pitch=1.1)},{"voice_lock":pins},{"scout"})

    def test_next_episode_locks_original_lead(self):
        spec = self.root/"episode.json"
        voices = dict(radio={},scout=dict(engine=nv.PIPER,name="joe"))
        line = dict(speaker="scout",text="Home!",shot="shot-001")
        batch.write(spec,dict(version=1,voices=voices,lead="scout",lines=[line]))
        command=["--prompt","Scout looks left.","--audio",str(spec),"--out"]
        def voice(root, spec, line, target, mode):
            speech.write_wav(target,b"\x10\x01"*4000)
            return nv.PIPER,"phonemes",["D","X"]
        with patch.object(nv,"runtime",return_value=self.image),patch.object(nv,"package"), \
             patch.object(speech,"prepare",side_effect=voice):
            story_direct.prepare(story_direct.arguments(command+[str(self.root/"one")]))
            batch.write(spec,dict(version=1,cast="one/audio/cast.json",lines=[line]))
            _,board,_=story_direct.prepare(story_direct.arguments(command+[str(self.root/"two")]))
            self.assertTrue(board["shots"][0]["dialogue"][0]["lead"])

    def test_changed_download_never_published(self):
        with patch.object(nv,"home",return_value=self.root),patch.object(nv.urllib.request,"urlopen",
                    side_effect=lambda *args,**kw: self.image.open("rb")):
            with self.assertRaisesRegex(ValueError,"changed voice"):
                nv.download("joe")
            self.assertFalse((self.root/"joe").exists())

    def test_qwen_instruction(self):
        folder = self.root
        batch.write(folder/"alignment.json",dict(phones=[]))
        with patch.object(nv,"qwen_ready",return_value=True),patch.object(nv,"route",return_value="cpu"), \
             patch.object(nv.subprocess,"run") as run:
            run.return_value.returncode=0
            nv.synthesize(folder,dict(engine="qwen",speaker="Ryan"),dict(text="Fine.",delivery="Very softly"),1)
            job=json.loads(run.call_args.kwargs["input"])
            self.assertEqual(job["instruction"],"Very softly")
            self.assertEqual(job["text"],"Fine.")

    def test_cues_with_real_voices_when_provisioned(self):
        if os.getenv("STUDIO_TEST_VOICES")!="1":
            self.skipTest("Set STUDIO_TEST_VOICES=1 after voices setup")
        for name in ("joe","ljspeech"):
            target = self.root/(name+".wav")
            _,method,shapes=speech.prepare(self.root,dict(engine=nv.PIPER,name=name),
                dict(text="Fine. Back home.",emotion="happy"),target,"phonemes")
            self.assertEqual(method,"phonemes")
            self.assertGreater(len(set(shapes)),2)
            data=batch.read(target.with_suffix(".phones.json"))
            self.assertEqual(data["phones"][-1][2],data["samples"])
            self.assertEqual(len(shapes),(data["final_samples"]+1999)//2000)


class Lips(Files):
    def test_features_and_tracks(self):
        a = lip_worker.mel(np.sin(np.arange(16000)*.07))
        self.assertEqual(a.shape,(80,81))
        self.assertTrue(np.all(np.isfinite(a)) and a.min()>=-4 and a.max()<=4)
        self.assertEqual(lip_worker.box_at([[0,.1,.2,.3,.4],[4,.3,.2,.5,.4]],2,100,50),(20,10,40,20))

    def test_no_offscreen_or_invalid_boxes(self):
        row=dict(line=1,keys=[[0,.2,.3,.6,.5]])
        line=dict(start=3,shapes=["D"],lead=False)
        with self.assertRaisesRegex(ValueError,"visible lead"):
            lip.schedule([row],[line],self.root,self.root,None)
        line.update(lead=True)
        for keys in ([[1,.2,.3,.6,.5]],[[0,.4,.1,.2,.8]],[[0,0,0,2,1]]):
            with self.assertRaises(ValueError):
                lip.schedule([dict(row,keys=keys)],[line],self.root,self.root,None)

    def test_preview_preserves_source_and_blocks_stale_stems(self):
        root = self.root/"production"
        clip = movie(self.root/"source.mp4",[picture(i*5) for i in range(17)])
        speech.write_wav(self.root/"line.wav",(np.sin(np.arange(12000)*.04)*10000).astype("<i2").tobytes())
        spec = self.root/"audio.json"
        batch.write(spec,dict(version=1,voices={"scout":{}},sync="estimated",lines=[
            dict(shot="shot-001",speaker="scout",recording="line.wav",text="Yes")]))
        status=story_direct.main(["--prompt","Scout turns.","--audio",str(spec),"--clip","1="+str(clip),
                                    "--render","--out",str(root)])
        self.assertEqual(status,0)
        video=root/"edit/master.mp4"
        original=digest(video)
        config=self.root/"tracks.json"
        batch.write(config,[dict(line=1,keys=[[0,.1,.3,.3,.5],[5,.3,.3,.5,.5]],atlas="atlas.json")])
        Image.new("RGBA",(36,32),"lime").save(self.root/"sample.png")
        batch.write(self.root/"atlas.json",{k:"sample.png" for k in performance.SHAPES})
        out=self.root/"candidate"
        self.assertEqual(lip.preview(root,config,out),0)
        self.assertEqual(batch.read(out/"review.json")["status"],"needs_review")
        self.assertEqual(digest(video),original)
        self.assertNotEqual(digest(out/"preview.mp4"),original)
        (root/"audio/line-001.wav").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"Changed audio stem"):
            lip.preview(root,config,self.root/"other")

    def test_duplicate_line_is_rejected(self):
        row=dict(line=1,keys=[[0,.1,.2,.4,.5]])
        line=dict(start=1,shapes=["D"],lead=True,file="speech.wav")
        model=self.root/"local.onnx"
        model.touch()
        with self.assertRaisesRegex(ValueError,"duplicate"):
            lip.schedule([row,row],[line],self.root,self.root,model)
