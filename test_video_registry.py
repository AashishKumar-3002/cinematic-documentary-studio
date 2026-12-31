import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import video_registry as registry, video_maintenance as maintenance
from tools import local_video_ai as ai
import ltx_ready as ready


RECIPE = ready.catalog.entry("compact-095")
ENCODER = ready.catalog.load()["sources"][RECIPE["encoder"]]


class LibraryTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home/"cache"
        self.root.mkdir()
        self.external = self.home/"travel SSD"
        self.model = self.external/"my custom video"
        self.model.mkdir(parents=True)
        (self.model/"phosphene_quant_manifest.json").write_text('{"bits":4}')
        env = patch.dict(os.environ, STUDIO_MODEL_DIRS="", STUDIO_LTX_ROOT=str(self.root))
        env.start()
        self.addCleanup(env.stop)

    def cli(self,*args):
        launcher = Path(ready.__file__).parent/"video.py"
        return json.loads(subprocess.check_output([sys.executable,str(launcher),*args],cwd=self.home))

    def test_default_cache_only(self):
        with patch("pathlib.Path.home", return_value=self.home):
            self.assertFalse(registry.catalog(self.root))
            self.assertFalse(self.cli("models")["detected"])
        with patch.dict(os.environ, STUDIO_MODEL_DIRS=str(self.external)):
            self.assertEqual(self.cli("models")["detected"][0]["name"],"my-custom-video")
            self.assertEqual(registry.locate(self.root,"my-custom-video"),self.model)

    def test_two_roots_and_collision(self):
        other = self.home/"alternate"/self.model.name
        other.mkdir(parents=True)
        (other/"model_index.json").write_text("{}")
        with patch.dict(os.environ, STUDIO_MODEL_DIRS=os.pathsep.join(map(str,[self.external,other]))):
            self.assertEqual(set(registry.catalog(self.root).values()),{self.model,other})
            self.assertNotIn("my-custom-video", registry.catalog(self.root))

    def test_encoder_shards(self):
        enc = self.home/"different volume"/"encoder"
        enc.mkdir(parents=True)
        for name in ["config.json","tokenizer_config.json","tokenizer.json","model.safetensors.index.json"]:
            (enc/name).write_text("{}")
        idx = enc/"model.safetensors.index.json"
        idx.write_text(json.dumps({"weight_map":{"k":"../outside.safetensors"}}))
        with self.assertRaises(ValueError):
            registry.encoder_files(enc)
        idx.write_text(json.dumps({"weight_map":{"x":"b.safetensors","y":"a.safetensors"}}))
        self.assertEqual(registry.encoder_files(enc),["a.safetensors","b.safetensors"])

    def test_cleanup(self):
        for i in range(5):
            folder = self.home/f"ltx-report-{i:08d}"
            folder.mkdir()
            report = folder/"report.json"
            report.write_text(json.dumps(dict(action="check",status="failed" if i==3 else "passed")))
            os.utime(report,(100+i,100+i))
            if i==2:
                (folder/"output.mp4").touch()
            if i==4:
                (folder/"local.log").touch()
        before = maintenance.cleanup(self.home)
        self.assertEqual(len(before["old_checks"]),1)
        self.assertEqual(len(list(self.home.glob("ltx-report-*"))),5)
        maintenance.cleanup(self.home,apply=True)
        self.assertFalse((self.home/"ltx-report-00000000").exists())
        self.assertEqual(len(list(self.home.glob("ltx-report-*"))),4)

    def test_reuse_existing_download_without_hub(self):
        from tools.tests.test_local_video_ai import LocalGeneration
        bundle = self.root/RECIPE["id"]
        LocalGeneration.stub(bundle)
        revisions = {RECIPE["repo"]:RECIPE["revision"],ENCODER["repo"]:ENCODER["revision"]}
        (bundle/"studio-compact.json").write_text(json.dumps(revisions))
        (bundle/"text_encoder/model.safetensors").rename(bundle/"text_encoder/compact.safetensors")
        with patch.object(ready,"ROOT",self.root), patch.dict(sys.modules,huggingface_hub=None):
            self.assertEqual(ready.install(RECIPE["id"]), revisions)
            self.assertEqual(ai.inventory()[0]["name"], RECIPE["id"])
            (bundle/"text_encoder/compact.safetensors").unlink()
            with self.assertRaisesRegex(ValueError,"Incomplete"):
                ready.install(RECIPE["id"])

    def test_fresh_download_and_reuse(self):
        from tools.tests.test_local_video_ai import LocalGeneration
        from tools import ltx_resources
        from types import SimpleNamespace
        source = self.home/"source"
        LocalGeneration.stub(source)
        (source/"LICENSE").rename(source/RECIPE["license"])
        (source/"text_encoder/model.safetensors").unlink()
        (source/ENCODER["file"]).write_bytes(b"test")
        downloads = []
        def info(repo,files_metadata,revision):
            return SimpleNamespace(sha=revision,siblings=[
                SimpleNamespace(rfilename=p.relative_to(source).as_posix(),size=p.stat().st_size)
                for p in source.rglob("*") if p.is_file() and (p.name==ENCODER["file"])==(repo==ENCODER["repo"])])
        def fetch(repo_id, filename, revision, local_dir):
            downloads.append(filename)
            target = local_dir/filename
            target.parent.mkdir(exist_ok=True,parents=True)
            target.write_bytes((source/filename).read_bytes())
            return target
        hub = SimpleNamespace(HfApi=lambda:SimpleNamespace(model_info=info),hf_hub_download=fetch)
        with patch.object(ready,"ROOT",self.root), patch.dict(sys.modules,huggingface_hub=hub), \
             patch.object(ltx_resources,"weight_mib",return_value=6047), \
             patch.object(ready.shutil,"disk_usage",return_value=SimpleNamespace(free=30<<30)):
            receipt = ready.install(RECIPE["id"])
            self.assertIn(ENCODER["file"], downloads)
            downloads.clear()
            self.assertEqual(ready.install(RECIPE["id"]), receipt)
            self.assertFalse(downloads)

    def test_realistic_memory_budget(self):
        from tools import ltx_resources as r
        mac = dict(available_mib=5158, kernel_available_mib=10485, pressure="normal")
        self.assertFalse(r.plan("mps",mac,6047,True)["blockers"])
        self.assertTrue(r.plan("mps",dict(mac,pressure="warning"),6047,True)["blockers"])
        win = dict(available_mib=9400,kernel_available_mib=None,pressure="unknown",cuda_free_mib=3400)
        self.assertFalse(r.plan("cuda",win,6047,True)["blockers"])
        self.assertTrue(r.plan("cuda",dict(win,cuda_free_mib=1500),6047,True)["blockers"])
