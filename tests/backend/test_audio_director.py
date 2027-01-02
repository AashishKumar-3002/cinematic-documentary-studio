import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studio_backend.audio_director import direct, Score, Cue, operations
from tools.studio_runtime import find_tool


class DirectorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root/"film.mp4"
        self.out = self.root/"mix"
        self.cue = Cue(key="bell", kind="effect", start=0, duration=1)
        self.ff("-f", "lavfi", "-i", "testsrc2=s=160x96:d=2", "-f", "lavfi",
                "-i", "sine=d=1", "-c:v", "libx264", self.src)

    def ff(self, *args):
        return operations.run(find_tool("ffmpeg"), "-v", "error", *args)

    def test_native_precedes_download_and_generation(self):
        with patch("studio_backend.audio_director.audio_sources.recordings") as store:
            result = direct(self.src, self.out, Score(cues=[self.cue]), self.root, online=True)
            store.assert_not_called()
        self.assertEqual(result["events"][0]["decision"], "keep-native")
        self.assertEqual(self.src.read_bytes(), (self.out/"master.mp4").read_bytes())


    def test_scene_replacement_is_continuous_and_removes_native(self):
        import numpy as np
        from studio_backend.audio_director import waveform
        self.ff("-f", "lavfi", "-i", "sine=frequency=997:d=2", self.root/"room.wav")
        self.ff("-f", "lavfi", "-i", "sine=frequency=220:d=1", self.root/"bell.wav")
        score = Score(native_mix="replace", cues=[
            dict(key="room", kind="bed", start=0., duration=2., asset_index=1, gain=.6),
            dict(key="bell", kind="effect", start=0., duration=1., asset_index=2, gain=.3),
        ])
        r = direct(self.src, self.out, score, self.root,
                   assets={1: self.root/"room.wav", 2: self.root/"bell.wav"})
        self.assertEqual(r["native_mix_applied"], "replace")
        self.assertEqual([e["decision"] for e in r["events"]], ["provided-asset"]*2)
        self.assertTrue(r["mix_review"]["video_unchanged"])
        mix = __import__("json").loads((self.out/"mix.json").read_text())
        self.assertFalse(mix["layers"][0]["loop"])
        audio = waveform(self.out/"master.mp4", .2, .6)
        spectrum = np.abs(np.fft.rfft(audio*np.hanning(len(audio))))
        freqs = np.fft.rfftfreq(len(audio), 1/8000)
        band = lambda h: spectrum[np.abs(freqs-h)<10].max()
        self.assertLess(band(440), band(997)*.1)

    def test_scene_replacement_rejects_short_or_unresolved_bed(self):
        self.ff("-f", "lavfi", "-i", "sine=d=0.5", self.root/"room.wav")
        score = Score(native_mix="replace", cues=[
            dict(key="room", kind="bed", start=0., duration=2., asset_index=1)])
        with self.assertRaisesRegex(ValueError, "replacement incomplete"):
            direct(self.src, self.out, score, self.root, assets={1:self.root/"room.wav"})
        report = __import__("json").loads((self.out/"direction.json").read_text())
        self.assertEqual(report["native_mix_applied"], "blocked-incomplete")
        self.assertEqual(report["unresolved"], ["room"])
        self.assertFalse((self.out/"master.mp4").exists())

    def test_preserve_native_is_not_semantic_evidence(self):
        report = direct(self.src, self.out, Score(cues=[self.cue]), self.root)
        self.assertEqual(report["native_unverified"], ["bell"])
        self.assertEqual(report["native_mix_applied"], "preserve")

    def test_patch_only_truncated_bed(self):
        self.ff("-f", "lavfi", "-i", "sine=d=1", self.root/"rain.wav")
        result = direct(self.src, self.out, Score(cues=[
            dict(key="rain", kind="bed", start=0, duration=2)]), self.root)
        event, = result["events"]
        self.assertAlmostEqual(event["cue"]["start"], 1, delta=.11)
        self.assertEqual(event["decision"], "local")

    def test_missing_keeps_native_and_flags(self):
        self.cue.missing = True
        result = direct(self.src, self.out, Score(cues=[self.cue]), self.root)
        self.assertEqual(result["events"][0]["decision"], "missing-recording")
        self.assertEqual(self.src.read_bytes(), (self.out/"master.mp4").read_bytes())

    def test_dialogue_continuity(self):
        cue = dict(key="line", kind="dialogue", start=0, duration=1, speaker="a", line="Wait")
        result = direct(self.src, self.out, Score(cast={"a": {"name":"alex"}}, cues=[cue]), self.root)
        self.assertEqual(result["history"][0]["line"], "Wait")
        with self.assertRaisesRegex(ValueError, "Voice changed"):
            direct(self.src, self.root/"next", Score(cast={"a":{"name":"bob"}}), self.root, previous=result)

    def test_vision_cannot_request_speech(self):
        with patch("studio_backend.audio_director.observe", return_value=(
                {"cues":[dict(key="line", kind="dialogue", start=0, duration=1)]}, [0])):
            with self.assertRaisesRegex(ValueError, "Vision"):
                direct(self.src, self.out, Score(), self.root, vision=True)

    def test_recording_wins_over_provider(self):
        self.ff("-f", "lavfi", "-i", "sine=d=1", self.root/"bell.wav")
        self.cue.missing = True
        with patch("studio_backend.audio_director.audio_sources.generate") as generate:
            result = direct(self.src, self.out, Score(cues=[self.cue]), self.root, provider="mmaudio")
            generate.assert_not_called()
        self.assertEqual(result["events"][0]["decision"], "local")

    def test_cannot_recast_reference(self):
        voices = self.root/"voices"
        voices.mkdir()
        voice = voices/"reader.wav"
        voice.write_bytes(b"first")
        cast = Score(cast={"a":dict(engine="chatterbox", name="reader")})
        first = direct(self.src, self.out, cast, self.root, chatterbox=True)
        voice.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "recording changed"):
            direct(self.src, self.root/"two", Score(), self.root, previous=first, chatterbox=True)

    def test_explicit_offset_and_native_duck(self):
        import numpy as np
        from studio_backend.audio_director import waveform
        self.ff("-f", "lavfi", "-i", "sine=frequency=440:d=2", self.root/"bell.wav")
        cue = Cue(key="bell",kind="effect",start=0,duration=.5,asset_index=1, source_start=1,
                  native_gain=0, gain=.01)
        result = direct(self.src,self.out,Score(cues=[cue]),self.root,assets={1:self.root/"bell.wav"})
        self.assertEqual(result["events"][0]["source_start"],1)
        before = waveform(self.src,.1,.2)
        after = waveform(self.out/"master.mp4",.1,.2)
        self.assertLess(np.sqrt(np.mean(after**2)), np.sqrt(np.mean(before**2))*.6)
        self.assertTrue(result["mix_review"]["video_unchanged"])

    def test_recording_segment_and_low_mode(self):
        import numpy as np
        import wave
        from studio_backend.resources import ExecutionPolicy
        path = self.root/"long.wav"
        samples = np.zeros(8000*9)
        t = np.arange(8000)/8000
        samples[8000*5:8000*6] = np.sin(t*440*2*np.pi)*t*.4
        with wave.open(str(path),"wb") as wav:
            wav.setparams((1,2,8000,0,"NONE",""))
            wav.writeframes((samples*32767).astype("<i2").tobytes())
        cue = Cue(key="source-approach",kind="effect",start=0,duration=1,missing=True)
        with patch("studio_backend.adapters.audio_sources.recordings",return_value=iter([(path,{"title":"source approach","id":"test"})])), patch("studio_backend.adapters.audio_sources.generate") as gen:
            result = direct(self.src,self.out,Score(cues=[cue]),self.root,policy=ExecutionPolicy(resource_mode="low"))
            gen.assert_not_called()
        self.assertGreater(result["events"][0]["source_start"],4)
        self.assertEqual(result["events"][0]["decision"],"freesound")

    def test_strict_does_not_fallback(self):
        from studio_backend.resources import ExecutionPolicy
        self.cue.missing = True
        with patch("studio_backend.adapters.audio_selection.admitted",side_effect=ValueError("busy")), patch("studio_backend.adapters.audio_sources.recordings") as recordings:
            with self.assertRaisesRegex(ValueError,"Strict provider"):
                direct(self.src,self.out,Score(cues=[self.cue]),self.root,
                       policy=ExecutionPolicy(mode="strict",provider="mmaudio"),online=True)
            recordings.assert_not_called()
        self.assertFalse((self.out/"master.mp4").exists())

    def test_audio_mps_uses_kernel_headroom(self):
        from types import SimpleNamespace
        from studio_backend.adapters import audio_selection
        from tools import ltx_resources
        hw = SimpleNamespace(stdout=b'{"cuda":false,"cuda_free_mib":0,"cuda_total_mib":0,"mps":true}')
        mem = dict(ram_mib=16384, available_mib=3500, kernel_available_mib=11000,
                   pressure="normal", swap_used_mib=4000, cuda_free_mib=None, cuda_total_mib=None)
        with patch.object(audio_selection.sources, "runtime", return_value="python"), \
             patch.object(audio_selection, "run", return_value=hw), \
             patch.object(ltx_resources, "snapshot", return_value=mem):
            result = audio_selection.admitted("mmaudio")
            self.assertTrue(result["hardware_compatible"])
            self.assertEqual(result["free_mib"], 11000)
            self.assertEqual(result["available_mib"], 3500)
            self.assertEqual(result["device"], "mps")
            mem["pressure"] = "warning"
            with self.assertRaisesRegex(ltx_resources.MemoryDeferred, "pressure is warning"):
                audio_selection.admitted("mmaudio")
            mem.update(pressure="normal", kernel_available_mib=6000)
            with self.assertRaisesRegex(ltx_resources.MemoryDeferred, "Estimated 8192 MiB"):
                audio_selection.admitted("mmaudio")
            mem.update(ram_mib=4096, kernel_available_mib=3000)
            with self.assertRaisesRegex(ValueError, "total RAM"):
                audio_selection.admitted("mmaudio")

    def test_audio_cuda_capacity_and_live_memory(self):
        from types import SimpleNamespace
        from studio_backend.adapters import audio_selection
        from tools import ltx_resources
        gpu = dict(cuda=True, cuda_free_mib=9000, cuda_total_mib=12000, mps=False)
        mem = dict(ram_mib=16384, available_mib=5000, kernel_available_mib=None,
                   pressure="unknown", swap_used_mib=0, cuda_free_mib=None, cuda_total_mib=None)
        with patch.object(audio_selection.sources, "runtime", return_value="python"), \
             patch.object(audio_selection, "run", side_effect=lambda *args, **kw: SimpleNamespace(stdout=__import__("json").dumps(gpu))), \
             patch.object(ltx_resources, "snapshot", side_effect=lambda _: mem.copy()):
            result = audio_selection.admitted("mmaudio")
            self.assertEqual(result["free_mib"], 9000)
            self.assertEqual(result["device"], "cuda")
            gpu["cuda_free_mib"] = 4000
            with self.assertRaisesRegex(ltx_resources.MemoryDeferred, "free CUDA memory"):
                audio_selection.admitted("mmaudio")
            gpu["cuda_total_mib"] = 4096
            with self.assertRaisesRegex(ValueError, "total VRAM"):
                audio_selection.admitted("mmaudio")

    def test_provider_fallback_order(self):
        from studio_backend.resources import ExecutionPolicy
        path = self.root/"generated.wav"
        self.ff("-f","lavfi","-i","sine=d=1",path)
        self.cue.missing = True
        def generator(name,*args):
            if name == "mmaudio":
                raise ValueError("model rejected")
            return path
        with patch("studio_backend.adapters.audio_selection.admitted",return_value={}), patch("studio_backend.adapters.audio_sources.generate",side_effect=generator), patch("studio_backend.adapters.audio_sources.recordings") as recordings:
            result=direct(self.src,self.out,Score(cues=[self.cue]),self.root,policy=ExecutionPolicy(),online=True)
            recordings.assert_not_called()
        self.assertEqual(result["events"][0]["decision"],"thinksound")
        self.assertEqual(result["events"][0]["attempts"][0]["provider"],"mmaudio")

    def test_plan_and_render_managed_jobs(self):
        from studio_backend.service import Studio
        from studio_backend.contracts import CreateProject, Render, InputRef
        s=Studio(self.root/"state")
        s.create(CreateProject(project="audio",title="Test"))
        video=s.import_asset("audio","footage",self.src)
        path=self.root/"bell.wav"
        self.ff("-f","lavfi","-i","sine=d=1",path)
        audio=s.import_asset("audio","effect",path)
        options={"score":{"cues":[{"key":"bell","kind":"effect","start":0,"duration":1,"asset_index":1}]}}
        refs=[InputRef(take=video["id"]),InputRef(take=audio["id"])]
        s.enqueue("audio",Render(capability="audio.plan",slot="plan",inputs=refs,audio_direction=options))
        job=s.work_once()
        self.assertEqual(job["state"],"succeeded",s.job_log("audio",job["id"]))
        prior=job["result"]["take"]
        options["previous_index"]=2
        s.enqueue("audio",Render(capability="video.audio-direct",slot="mix",inputs=refs+[InputRef(take=prior)],audio_direction=options))
        job=s.work_once()
        self.assertEqual(job["state"],"succeeded",s.job_log("audio",job["id"]))
        receipt=s.store.take("audio",job["result"]["take"])["recipe"]["receipt"]
        self.assertEqual(receipt["quality"],"needs_review")
        self.assertTrue(receipt["audio"])

    def test_registry_rejects_escape_and_allows_alias(self):
        from studio_backend.resources import ResourceRegistry
        base=self.root/"sounds"
        base.mkdir()
        (base/"bell.wav").write_bytes(b"bell")
        (self.root/"secret.wav").write_bytes(b"secret")
        registry=ResourceRegistry(libraries={"sounds":str(base)})
        # macOS exposes temporary directories through /var -> /private/var.
        self.assertEqual(registry.resolve("sounds/bell.wav"), (base/"bell.wav").resolve(strict=True))
        with self.assertRaises(ValueError):
            registry.resolve("sounds/../secret.wav")

    def test_voice_fallback_pins_first_success(self):
        from studio_backend.resources import ExecutionPolicy
        from studio_backend.adapters import dialogue
        from studio_backend.contracts import VoiceOptions
        path=self.root/"line.wav"
        self.ff("-f","lavfi","-i","sine=d=0.8",path)
        cue=Cue(key="line",kind="dialogue",start=0,duration=1,speaker="ana",line="Wait",missing=True)
        score=Score(cast={"ana":dict(engine="qwen",speaker="Vivian")},voice_fallbacks={
            "ana":[dict(engine="piper-aligned",name="ljspeech")]},cues=[cue])
        def render(folder,video,cue,voices,library,event,*args):
            self.assertEqual([v.engine for v in voices],["piper-aligned"])
            event.update(decision="piper-aligned",voice_pin={"weights":"test"})
            return path,voices[0]
        with patch.object(dialogue,"render",side_effect=render):
            first=direct(self.src,self.out,score,self.root,policy=ExecutionPolicy(resource_mode="low"))
        self.assertEqual(first["resolved_cast"]["ana"]["engine"],"piper-aligned")
        with patch.object(dialogue,"render",side_effect=render):
            direct(self.src,self.root/"next",score,self.root,previous=first)

    def test_owner_controls_online_jobs(self):
        from studio_backend.contracts import Render
        spec=Render(capability="video.audio-direct", slot="mix",audio_direction={"allow_downloads":True})
        with patch.dict("os.environ",{"RUSHES_RESOURCE_CONFIG":""}):
            with self.assertRaisesRegex(ValueError,"Owner machine"):
                operations.audio_direction(self.root,spec.model_dump(),[self.src])
