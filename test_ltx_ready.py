import json
import sys
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import ltx_ready as ready


class ReadyTest(unittest.TestCase):
    def test_host(self):
        self.assertTrue(ready.blockers("mps", 2500))
        self.assertFalse(ready.blockers("mps", 10000))
        self.assertTrue(ready.blockers("cpu", 10000))

    def test_cuda(self):
        self.assertFalse(ready.blockers("cuda", 9000, 25000, 3500))
        self.assertTrue(ready.blockers("cuda", 9000, 25000, 1000))
        self.assertTrue(ready.blockers("cuda", 9000, 5000, 3500))

    def test_download(self):
        for p in ["text_encoder/model.safetensors", "transformer/script.py", "ltx.safetensors",
                  "text_encoder/model.safetensors.index.json", "../LICENSE"]:
            self.assertFalse(ready.wanted(p))
        for p in ["text_encoder/config.json", "vae/model.safetensors", "tokenizer/spiece.model"]:
            self.assertTrue(ready.wanted(p))

    def test_missing(self):
        with self.assertRaises(ValueError):
            ready.benchmark({"installed": False}, Path("."))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_benchmark(self):
        from subprocess import Popen
        with TemporaryDirectory() as temp:
            for count in (9, 8):
                folder = Path(temp)/str(count)
                folder.mkdir()
                def fixture(cmd, **kwargs):
                    spec = json.loads(Path(cmd[4]).read_text())
                    self.assertEqual(spec["take"]["device"], "cpu")
                    out = Path(cmd[-1])
                    out.mkdir()
                    (out/"generation.json").write_text("{}")
                    return Popen(["ffmpeg","-v","error","-f","lavfi","-i",
                                  "testsrc2=size=320x192:rate=24","-frames:v",str(count),
                                  str(out/"generated.mp4")], **kwargs)
                report = dict(installed=True,device="cpu")
                with patch.object(ready.subprocess, "Popen", side_effect=lambda c,**kw:
                                  fixture(c,**kw) if c[0]==sys.executable else Popen(c,**kw)):
                    if count==9:
                        ready.benchmark(report, folder)
                        self.assertEqual(report["stream"]["nb_read_frames"], "9")
                    else:
                        with self.assertRaisesRegex(ValueError, "timing"):
                            ready.benchmark(report, folder)


class IsolationTest(unittest.TestCase):
    def test_pythonpath_shadow(self):
        import os
        import subprocess
        with TemporaryDirectory() as temp:
            Path(temp, "studio_shadow_test.py").write_text("raise RuntimeError('global package')")
            with patch.dict(os.environ, {"PYTHONPATH": temp, "PIP_TARGET": temp}):
                env = ready.isolated_env()
                self.assertNotIn("PYTHONPATH", env)
                self.assertNotIn("PIP_TARGET", env)
                subprocess.run([sys.executable, "-Es", "-c",
                                "import importlib.util as u; assert u.find_spec('studio_shadow_test') is None"],
                               env=env, check=True)

    def test_relaunch(self):
        with patch.object(ready.sys, "version_info", (3, 13)), \
             patch.object(ready.shutil, "which", return_value="/other/python3.12"), \
             patch.object(ready.subprocess, "call", return_value=0) as run:
            self.assertEqual(ready.bootstrap("setup"), 0)
            self.assertEqual(run.call_args.args[0][:2], ["/other/python3.12", "-Es"])


class PinTests(unittest.TestCase):
    def setUp(self):
        from tools import ltx_pin
        self.api = ltx_pin
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.system = dict(device="mps", gpu="M4")
        self.receipt = dict(model=dict(name="compact-095", sha256="abc"), device="mps",
            job=dict(size=[320,192], frames=9, take=dict(model="compact-095", device="mps", steps=12, chunk=9)))
        self.report = dict(exit_code=0, stream={"nb_read_frames":"9"}, seconds=21)
        self.api.save(self.root, self.report, self.receipt, self.system)

    def test_reuse(self):
        with patch.object(self.api, "runtime", return_value=self.system):
            for prompt in ["rain", "snow"]:
                take, digest = self.api.resolve(self.root, dict(prompt=prompt))
                self.assertEqual((take["model"], take["device"], take["prompt"], digest),
                                 ("compact-095","mps",prompt,"abc"))

    def test_failed_replacement(self):
        before = (self.root/".ltx-pin.json").read_bytes()
        with self.assertRaises(ValueError):
            self.api.save(self.root, dict(self.report, exit_code=1), self.receipt, self.system)
        self.assertEqual(before, (self.root/".ltx-pin.json").read_bytes())

    def test_different_device(self):
        with patch.object(self.api, "runtime", return_value=dict(device="cuda")):
            with self.assertRaises(ValueError):
                self.api.resolve(self.root, {"model":"auto"})
            explicit = dict(model="other")
            self.assertIs(self.api.resolve(self.root, explicit)[0], explicit)

    def test_mac_shortfall(self):
        self.assertIn("4768 MiB more", ready.blockers("mps",3432)[0])
