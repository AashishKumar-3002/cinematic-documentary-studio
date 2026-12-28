"""Offline adapter contracts. These tests do not load vendor weights."""
import os
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from tools import video_models as vm, local_video_ai as ai, ltx_resources
import ltx_ready as ready


class Adapters(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = self.root/"Phosphene Models"
        for pack,files in vm.PACKS.items():
            directory = self.base/pack
            directory.mkdir(parents=True)
            for name in files:
                (directory/name).write_text("{}")
        self.script = self.root/"mlx_warm_helper.py"
        self.script.write_text("""
import os, json, subprocess, sys
msg = json.loads(sys.stdin.readline())
assert msg['action']=='generate'
assert json.loads(sys.stdin.readline())['action']=='exit'
p = msg['params']
assert os.environ['LTX_GEMMA'].endswith('gemma4-12b-ltx25-q4')
assert os.environ['LTX_LOW_RAM_STREAM']=='1' and os.environ['HF_HUB_OFFLINE']=='1'
assert p['model_dir']==os.environ['LTX_MODEL'] and p['steps']==8
subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=512x320:rate=24',
                '-frames:v',str(p['frames']),p['output_path']],check=True)
print(json.dumps({'id':msg['id'],'event':'done'}))
""")
        env = patch.dict(os.environ,STUDIO_LTX_ROOT=str(self.root),
                         STUDIO_MODEL_DIRS=str(self.base), LTX_HELPER_SCRIPT=str(self.script),
                         LTX_HELPER_PYTHON=sys.executable)
        env.start()
        self.addCleanup(env.stop)
        for key,value in (("system","Darwin"),("machine","arm64")):
            ctx = patch("platform."+key,return_value=value)
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_headless_job(self):
        job = dict(size=[512,320], fps="24", frames=9,
                   take=dict(route="ltx",model=vm.MLX,device="mps",steps=8,prompt="A moving kite"))
        spec = self.root/"job.json"
        spec.write_text(json.dumps(job))
        with patch.object(ltx_resources,"snapshot",return_value=dict(ram_mib=16384,available_mib=6086,
                          kernel_available_mib=10977,pressure="normal")):
            result = ai.standalone(spec,self.root/"out")
        receipt = json.loads(Path(result["receipt"]).read_text())
        self.assertEqual(receipt["backend"],"mlx")
        self.assertGreater(vm.screen(result["video"])["median_luma_change"],0)

    def test_missing_gemma_no_download(self):
        (self.base/vm.GEMMA/"tokenizer.json").unlink()
        with patch.object(ready,"install") as fetch, patch.object(ready,"ROOT", self.root), \
             patch.object(sys,"platform","darwin"):
            with self.assertRaisesRegex(ValueError,"No replacement"):
                ready.auto({}, self.root, True, True)
            fetch.assert_not_called()

    def test_model_invalidation(self):
        original = ai.metadata(vm.MLX,True)
        (self.base/vm.GEMMA/"config.json").write_text("changed")
        self.assertNotEqual(ai.metadata(vm.MLX,True)["sha256"],original["sha256"])

    def test_windows(self):
        with patch("platform.system",return_value="Windows"):
            with self.assertRaisesRegex(ValueError,"Apple Silicon"):
                ai.metadata(vm.MLX)

    def test_wan(self):
        from tools.tests.test_local_video_ai import LocalGeneration
        directory = self.base/"wan"
        LocalGeneration.stub(directory)
        (directory/"model_index.json").write_text(json.dumps(dict(vm.WAN,_class_name="WanPipeline")))
        self.assertEqual(ai.metadata("wan")["backend"],"wan")
        with self.assertRaisesRegex(ValueError,"text only"):
            vm.render_wan(directory,{"first":"not.png"},None,None,9,24)

    def test_frozen(self):
        video = self.root/"bad.mp4"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=320x192:r=24",
                        "-frames:v","9",str(video)],check=True)
        with self.assertRaisesRegex(ValueError,"frozen"):
            vm.screen(video)
