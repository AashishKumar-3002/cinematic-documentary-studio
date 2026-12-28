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
