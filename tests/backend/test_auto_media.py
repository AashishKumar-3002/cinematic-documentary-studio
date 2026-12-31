import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace

import numpy as np
from studio_backend import benchmark
from studio_backend.adapters import perception, registry
from studio_backend.adapters.foley import trajectory, peaks
from studio_backend.adapters.operations import run
from tools.studio_runtime import find_tool


class AutoMediaTests(unittest.TestCase):
    def test_recurring_group_uses_first_take(self):
        args = SimpleNamespace(shot=["a", "b", "c", "d"], identity_group=["cat", "-", "cat", "cat"],
            vision="off", quality="preview", negative_prompt=None, steps=None, role="cinematic",
            bits=4, frames=49, timeout=600, memory_wait=0)
        steps = benchmark.neural_steps(args, [])
        animated = [s for s in steps if s.operation.capability == "video.animate"]
        self.assertEqual([s.id for s in animated], ["shot-03", "shot-04"])
        for step in animated:
            self.assertEqual(step.sources[0].step, "shot-01")
            registry.validate(step.operation, ["video"])
            with self.assertRaises(ValueError):
                registry.validate(step.operation, ["audio"])

    def test_motion_direction(self):
        activity = np.zeros((12, 54, 96))
        activity[:4, :, :20] = 1
        activity[-4:, :, -20:] = 1
        pos = trajectory(activity, "receding")
        self.assertLess(pos.pan_start, -.5)
        self.assertGreater(pos.pan_end, .5)
        self.assertGreater(pos.distance_end_m, pos.distance_start_m)
        self.assertEqual(peaks(activity*0, "impact"), [])

    def test_remix_and_anchor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, out, ref = root/"test.mp4", root/"out", root/"ref.png"
            def ff(*args):
                return run(find_tool("ffmpeg"), "-v", "error", *args).stdout
            ff("-f", "lavfi", "-i", "testsrc2=s=320x192:r=24:d=3", "-c:v", "libx264", src)
            perception.anchor(src, ref)
            self.assertFalse(perception.appearance(ref, src)["flagged"])
            ff("-f", "lavfi", "-i", "color=white:s=320x192:d=1", root/"white.mp4")
            self.assertTrue(perception.appearance(ref, root/"white.mp4")["flagged"])
            result = benchmark.main(["--remix", str(src), "--out", str(out), "--auto-foley",
                "replace", "--foley-beat", "train approaches in rain", "--foley-beat", "footsteps"])
            self.assertEqual(result, 2)
            self.assertEqual(json.loads((out/"benchmark.json").read_text())["status"], "needs_review")
            events = json.loads((out/"benchmark.json").read_text())["delivery"]["events"]
            self.assertEqual([e["kind"] for e in events], ["rain", "rail", "footsteps"])
            self.assertTrue(events[-1]["offsets"])
            def digest(path):
                return ff("-i", path, "-map", "0:v", "-c", "copy", "-f", "hash", "-")
            self.assertEqual(digest(src), digest(out/"master.mp4"))
            audio = ff("-i", out/"master.mp4", "-map", "0:a", "-f", "f32le", "-")
            self.assertGreater(np.abs(np.frombuffer(audio, "<f4")).max(), .01)
