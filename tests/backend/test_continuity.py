import array
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from studio_backend import benchmark
from studio_backend.adapters.operations import review_times, run
from studio_backend.contracts import RunDraft, SoundOptions
from studio_backend.pipeline import correction
from studio_backend.service import Studio
from tools.studio_runtime import find_tool


class ContinuityTests(unittest.TestCase):
    def test_samples_within_each_shot(self):
        for n in range(2, 7):
            times = review_times(3.375 * n, n)
            self.assertEqual([int(t / 3.375) for t in times],
                             [i for i in range(n) for _ in range(2)])
        self.assertEqual(len(review_times(6, 1)), 5)

    def test_action_feedback(self):
        result = correction({"semantic": {"verdict": "revise", "evidence": "Check direction",
                             "defects": [{"frame": 3, "issue": "Action reversed"}]}})
        self.assertIn("Sample 3: Action reversed", result)

    def test_draft_routes_managed_tracks(self):
        studio = Mock()
        studio.store.project.return_value = {"revision": 0}
        draft = RunDraft(title="Demo", prompt="An arrival", expected_revision=0,
                         tracks=[{"take": "a"*64}], sound=SoundOptions(layers=[{"label": "rain"}]))
        plan = Studio.draft_run(studio, "test", draft)
        self.assertEqual([s.id for s in plan.steps], ["plan", "film", "mix", "mix-review"])
        self.assertEqual(plan.steps[2].sources[1].take, "a"*64)
        draft.tracks.clear()
        with self.assertRaises(ValueError):
            Studio.draft_run(studio, "test", draft)

    def test_remix_timing_loop_and_picture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clip, bed, cue = root/"source.mp4", root/"bed.wav", root/"cue.wav"
            benchmark.ff("-f", "lavfi", "-i", "testsrc2=s=320x192:r=24:d=2",
                         "-f", "lavfi", "-i", "sine=frequency=220:d=2", clip)
            for freq, path in [(440, bed), (880, cue)]:
                benchmark.ff("-f", "lavfi", "-i", f"sine=frequency={freq}:duration=0.4", path)
            plan = root/"plan.json"
            plan.write_text(json.dumps({"mode": "replace", "layers": [
                {"label": "bed", "gain": 0.1, "loop": True},
                {"label": "cue", "start": 1, "fade": 0.02}]}))
            args = ["--remix", str(clip), "--sound-plan", str(plan), "--track", str(bed),
                    "--track", str(cue), "--out", str(root/"out")]
            self.assertEqual(benchmark.main(args), 0)
            master = root/"out"/"master.mp4"
            def digest(path):
                return run(find_tool("ffmpeg"), "-v", "error", "-i", path, "-map", "0:v",
                           "-c", "copy", "-f", "hash", "-").stdout
            self.assertEqual(digest(clip), digest(master))
            pcm = array.array("h", run(find_tool("ffmpeg"), "-v", "error", "-i", master,
                              "-ac", 1, "-ar", 8000, "-f", "s16le", "-").stdout)
            before, during, after = [max(pcm[i:i+800]) for i in (6000, 9000, 14000)]
            self.assertTrue(50 < before < 900 and 50 < after < 900)
            self.assertGreater(during, 4 * before)

    def test_brief_compiles_before_inference(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/"edit"
            with patch.object(benchmark, "Studio", side_effect=RuntimeError("stop before inference")):
                with self.assertRaisesRegex(RuntimeError, "stop before inference"):
                    benchmark.main(["--neural", "--brief", "A boat arrives. A sailor boards. The boat leaves.",
                                    "--continuity", "White hull", "--out", str(out)])
            prompts = json.loads((out/"storyboard.json").read_text())["render_prompts"]
            self.assertEqual(len(prompts), 3)
            self.assertTrue(all("White hull" in prompt for prompt in prompts))
            self.assertIn("sailor boards", prompts[1])
