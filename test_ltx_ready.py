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
        before = self.api.pin_path(self.root, self.system).read_bytes()
        with self.assertRaises(ValueError):
            self.api.save(self.root, dict(self.report, exit_code=1), self.receipt, self.system)
        self.assertEqual(before, self.api.pin_path(self.root, self.system).read_bytes())

    def test_different_device(self):
        with patch.object(self.api, "runtime", return_value=dict(device="cuda")):
            with self.assertRaises(ValueError):
                self.api.resolve(self.root, {"model":"auto"})
            explicit = dict(model="other")
            self.assertIs(self.api.resolve(self.root, explicit)[0], explicit)

    def test_mac_shortfall(self):
        self.assertIn("4768 MiB more", ready.blockers("mps",3432)[0])


class AdaptiveTest(unittest.TestCase):
    def setUp(self):
        from tools import ltx_resources
        self.resources = ltx_resources
        self.mac = dict(available_mib=5856, kernel_available_mib=None, pressure="normal")

    def test_trial_bounds(self):
        plan = self.resources.plan
        self.assertEqual(plan("mps", self.mac, 4096, True)["preview_size"], [256, 160])
        self.assertFalse(plan("mps", self.mac, 4096, True)["blockers"])
        for compact, small in ((False, True), (True, False)):
            self.assertTrue(plan("mps", self.mac, 4096, compact, small)["blockers"])
        self.assertTrue(plan("mps", self.mac, 6000, True)["blockers"])
        self.assertTrue(plan("mps", dict(self.mac, available_mib=3432), 4096, True)["blockers"])

    def test_pressure_and_unknown(self):
        for pressure in ("critical", "warning", "unknown"):
            self.assertTrue(self.resources.plan("mps", dict(self.mac, pressure=pressure),
                                                4096, True)["blockers"])
        for level in (0, 3000, 9000):
            result = self.resources.plan("mps", dict(self.mac, kernel_available_mib=level), 4096, True)
            self.assertEqual(result["budget_mib"], level)
            self.assertEqual(bool(result["blockers"]), level < 5000)

    def test_cuda(self):
        mem = dict(self.mac, available_mib=9000, cuda_free_mib=3400, pressure="unknown")
        self.assertFalse(self.resources.plan("cuda", mem, 4096, True)["blockers"])
        self.assertTrue(self.resources.plan("cuda", mem, 4096, False)["blockers"])

    def test_install_separate(self):
        from types import SimpleNamespace
        fake = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda:False),
            backends=SimpleNamespace(mps=SimpleNamespace(is_available=lambda:True)), __version__="test")
        with patch.dict(sys.modules, torch=fake), patch.object(self.resources, "snapshot",
                return_value=dict(self.mac,pressure="warning")), patch.object(shutil, "disk_usage",
                return_value=SimpleNamespace(free=30000<<20)), TemporaryDirectory() as temp, \
                patch.object(ready,"ROOT",Path(temp)):
            report = ready.probe(action="install")
            self.assertFalse(report["blockers"])
            self.assertTrue(report["render_blockers"])
            self.assertFalse(report["render_ready"])

    def test_auto_compare_and_reuse(self):
        from tools import local_video_ai as ai, ltx_pin
        system = dict(device="mps")
        def fake_probe(name, *args):
            return dict(model=name, device="mps", preview_size=[256,160], blockers=[])
        def render(row, folder):
            name = row["model"]
            if name == "bad":
                raise ValueError("failed")
            row.update(seconds=8 if name=="fast" else 42, sampled_parent_peak_mib=3000,
                       exit_code=0, stream={"nb_read_frames":"9"})
            (folder/"render").mkdir()
            receipt = dict(device="mps", model=dict(name=name, sha256="abc"), job=dict(
                size=[256,160], frames=9, take=dict(model=name,device="mps",chunk=9,steps=12)))
            (folder/"render/generation.json").write_text(json.dumps(receipt))
        with TemporaryDirectory() as tmp, patch.object(ready,"ROOT",Path(tmp)), \
             patch.object(ai,"model_root",return_value=Path(tmp)), \
             patch.object(ai,"inventory",return_value=[dict(name=n,bytes=10) for n in ["bad","slow","fast"]]), \
             patch.object(ai,"metadata",return_value={"sha256":"abc"}), \
             patch.object(ltx_pin,"runtime",return_value=system), patch.object(ready,"probe",fake_probe), \
             patch.object(ready,"benchmark",side_effect=render) as bench:
            report = {}
            ready.auto(report, Path(tmp), False, False)
            self.assertEqual(report["pinned"],"fast")
            self.assertEqual(report["trials"][0]["failure"],"failed")
            reused = {}
            ready.auto(reused, Path(tmp), False, False)
            self.assertEqual(reused["reused"],"fast")
            self.assertEqual(reused["preview_size"],[256,160])
            self.assertEqual(bench.call_count,3)

    def test_two_devices_same_root(self):
        from tools import ltx_pin
        with TemporaryDirectory() as temp:
            root = Path(temp)
            for os_name, device in [("Windows","cuda"),("Darwin","mps")]:
                system = dict(os=os_name, device=device)
                receipt = dict(device=device, model=dict(name=device,sha256="test"),
                               job=dict(size=[320,192],frames=9,take=dict(
                                   model=device,device=device,steps=12,chunk=9)))
                ltx_pin.save(root,dict(exit_code=0,stream={"nb_read_frames":"9"},seconds=2),receipt,system)
            for os_name, device in [("Windows","cuda"),("Darwin","mps")]:
                with patch.object(ltx_pin,"runtime",return_value=dict(os=os_name,device=device)):
                    self.assertEqual(ltx_pin.resolve(root,{})[0]["model"],device)

    def test_platform_probes(self):
        from types import SimpleNamespace
        fake = SimpleNamespace(cuda=SimpleNamespace(mem_get_info=lambda:(3400<<20,4096<<20)))
        for name, device in [("Windows","cuda"),("Linux","cpu"),("Darwin","mps")]:
            with patch.dict(sys.modules,torch=fake), patch("platform.system",return_value=name), \
                 patch.object(self.resources,"mac_value",side_effect=[38,1]) as read:
                result = self.resources.snapshot(device)
                self.assertEqual(read.call_count, 2 if name=="Darwin" else 0)
                self.assertEqual(result["cuda_free_mib"],3400 if name=="Windows" else None)
                if name=="Darwin":
                    self.assertEqual(result["pressure"],"normal")
                    self.assertEqual(result["kernel_available_mib"],result["ram_mib"]*38//100)
