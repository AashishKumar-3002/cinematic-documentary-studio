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
        with patch("studio_backend.audio_director.audio_sources.recording") as store:
            result = direct(self.src, self.out, Score(cues=[self.cue]), self.root, online=True)
            store.assert_not_called()
        self.assertEqual(result["events"][0]["decision"], "keep-native")
        self.assertEqual(self.src.read_bytes(), (self.out/"master.mp4").read_bytes())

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
