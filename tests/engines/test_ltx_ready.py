import json
import sys
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import os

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
            self.assertFalse(ready.video_download.selected(ready.catalog.entry("compact-095"), p))
        for p in ["text_encoder/config.json", "vae/model.safetensors", "tokenizer/spiece.model"]:
            self.assertTrue(ready.video_download.selected(ready.catalog.entry("compact-095"), p))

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



class MotionRecoveryTest(unittest.TestCase):
    def test_retry_budget(self):
        row = dict(device="mps", backend="ltx", profile="standard", budget_mib=11304, required_mib=8200)
        with patch.object(ready, "mps_bf16_available", return_value=False):
            self.assertEqual(ready.benchmark_job(row, True)["frames"], 25)
            for extra in (dict(profile="small-trial"), dict(budget_mib=8300),
                          dict(device="cuda", cuda_free_mib=3400)):
                job = ready.benchmark_job(dict(row, **extra), True)
                self.assertEqual(job["frames"], 9)
                self.assertNotIn("precision", job["take"])

    def test_bad_numbers_before_uint8(self):
        import numpy as np
        from tools.local_video_ai import decoded_frames
        frames = np.zeros((9, 64, 96, 3), dtype="float32")
        self.assertEqual(decoded_frames(frames, 9, [96, 64])[0].size, (96, 64))
        frames[8, 0, 0, 0] = np.nan
        with self.assertRaisesRegex(ValueError, "Non-finite"):
            decoded_frames(frames, 9, [96, 64])

    def test_motion_stats(self):
        import numpy as np
        frames = np.zeros((25, 54, 96), dtype=np.uint8)
        frames[:, :, :48] = 200
        frames[-1, :4, :4] = 170
        with patch.object(ready.subprocess, "check_output", return_value=frames.tobytes()):
            self.assertEqual(ready.video_models.motion_stats("unused", 25)["rejection"], "low_motion")
        frames[-1, :, :48] = 0
        with patch.object(ready.subprocess, "check_output", return_value=frames.tobytes()):
            self.assertIsNone(ready.video_models.motion_stats("unused", 25)["rejection"])

    def test_runtime_error_does_not_retry(self):
        with TemporaryDirectory() as tmp, patch.object(ready, "run_trial",
                side_effect=ValueError("missing ffmpeg")) as worker:
            with self.assertRaisesRegex(ValueError, "missing ffmpeg"):
                ready.benchmark(dict(device="cpu", installed=True, backend="ltx"), Path(tmp))
            self.assertEqual(worker.call_count, 1)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_motion_recovery_and_pin(self):
        # Replace inference only. Run the actual worker, encoder, verification and pin code.
        from subprocess import Popen
        from tools import ltx_pin
        from tests.fixtures.models import stub_model
        script = """
from pathlib import Path
import sys
from PIL import Image, ImageDraw
from tools import local_video_ai as ai

def infer(take, info, folder, temp, size, count, fps, low_memory):
    for i in range(count):
        im = Image.new("RGB", size, "black")
        if sys.argv[3] != "blank":
            x = 20 + (i * 6 if sys.argv[3] == "moving" else 0)
            ImageDraw.Draw(im).rectangle((x, 15, x + 90, 150), fill="white")
        im.save(temp / f"{i:08}.png")
    return dict(device=take["device"])

ai.infer = infer
try:
    ai.standalone(Path(sys.argv[1]), Path(sys.argv[2]))
except ValueError as exc:
    sys.exit(f"Error: {exc}")
"""
        system = dict(device="mps", gpu="fixture")
        row = dict(device="mps", backend="ltx", installed=True, profile="standard",
                   budget_mib=11304, required_mib=8200, preview_size=[320, 192], blockers=[])
        with TemporaryDirectory() as tmp, patch.dict(ready.os.environ, STUDIO_LTX_ROOT=tmp), \
                patch.object(ready, "ROOT", Path(tmp)), patch.object(ready, "probe", return_value=row), \
                patch.object(ready, "mps_bf16_available", return_value=True), \
                patch.object(ltx_pin, "runtime", return_value=system), patch.object(ready, "install") as install:
            root = Path(tmp)
            stub_model(root / "fixture")
            def launch(cmd, **kw):
                if cmd[0] != sys.executable:
                    return Popen(cmd, **kw)
                self.assertEqual(kw["env"]["HF_HUB_OFFLINE"], "1")
                return Popen([sys.executable, "-c", script, cmd[4], cmd[-1], next(clips)], **kw)

            with patch.object(ready.subprocess, "Popen", side_effect=launch):
                clips = iter(["blank", "moving"])
                good = root / "good"
                good.mkdir()
                report = {}
                ready.auto(report, good, False, True)
                self.assertEqual(report["pinned"], "fixture")
                self.assertTrue((good / report["preview"]).is_file())
                trial = report["trials"][0]
                first = trial["first_attempt"]
                self.assertEqual(first["visual"]["rejection"], "blank_or_low_contrast")
                self.assertTrue((good / first["rejected"]).is_file())
                self.assertFalse((good / "trial-0/render").exists())
                self.assertEqual(trial["stream"]["nb_read_frames"], "25")
                saved, _ = ltx_pin.resolve(root, {})
                self.assertEqual((saved["chunk"], saved["steps"], saved["precision"]), (25, 30, "bf16"))
                pin = ltx_pin.pin_path(root, system)
                before = pin.read_bytes()

                clips = iter(["frozen", "frozen"])
                bad = root / "bad"
                bad.mkdir()
                report = {}
                with self.assertRaisesRegex(ValueError, "Pin unchanged"):
                    ready.auto(report, bad, False, True)
                trial = report["trials"][0]
                for item in (trial["first_attempt"], trial):
                    self.assertEqual(item["visual"]["rejection"], "frozen")
                    self.assertTrue((bad / item["rejected"]).is_file())
                    self.assertTrue((bad / item["log"]).is_file())
                self.assertEqual(before, pin.read_bytes())
                install.assert_not_called()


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

    def test_default_readiness_checks_actual_pin_fingerprint(self):
        from tools import local_video_ai
        path = self.api.pin_path(self.root, self.system)
        base = dict(model="compact-095", render_ready=True, render_blockers=[], waiting_for_memory=False)
        old = path.read_bytes()
        with patch.object(self.api, "runtime", return_value=self.system), \
                patch.object(local_video_ai, "model_root", return_value=self.root), \
                patch.object(local_video_ai, "metadata", return_value={"sha256":"abc"}) as inspect:
            row = dict(base)
            ready.check_pin(row, path, "cinematic", 0)
            self.assertTrue(row["pin_valid"] and row["render_ready"])
            self.assertTrue(row["benchmark_ready"])
            inspect.assert_called_once_with("compact-095", True)
            inspect.return_value = {"sha256":"changed"}
            row = dict(base)
            ready.check_pin(row, path, "cinematic", 0)
            self.assertTrue(row["benchmark_ready"])
            self.assertFalse(row["pin_valid"] or row["render_ready"])
            self.assertIn("fingerprint changed", row["pin_blockers"][0])
            self.assertEqual(path.read_bytes(), old)
            path.unlink()
            row = dict(base)
            ready.check_pin(row, path, "cinematic", 0)
            self.assertFalse(row["render_ready"])
            self.assertIn("No local LTX default", row["pin_blockers"][0])

    def test_mac_shortfall(self):
        self.assertIn("4768 MiB more", ready.blockers("mps",3432)[0])



class CapacityTest(unittest.TestCase):
    def setUp(self):
        from tools import ltx_resources as resources
        self.resources = resources
        self.busy = dict(ram_mib=16384, available_mib=3193, kernel_available_mib=6389,
                         pressure="warning", swap_used_mib=9741, cuda_free_mib=None)
        self.idle = dict(self.busy, pressure="normal", kernel_available_mib=10977)

    def test_total_memory_determines_eligibility(self):
        for device, active, idle in [
            ("mps", self.busy, self.idle),
            ("cpu", dict(self.busy, pressure="unknown"), dict(self.idle, available_mib=11000)),
            ("cuda", dict(self.busy, pressure="unknown", cuda_total_mib=4096, cuda_free_mib=1024),
             dict(self.idle, pressure="unknown", available_mib=11000, cuda_total_mib=4096, cuda_free_mib=3400)),
        ]:
            with self.subTest(device=device):
                busy = self.resources.plan(device, active, 6047, True)
                free = self.resources.plan(device, idle, 6047, True)
                self.assertTrue(busy["hardware_compatible"] and free["hardware_compatible"])
                self.assertEqual(busy["minimum_ram_mib"], free["minimum_ram_mib"])
                self.assertTrue(busy["memory_blockers"])
                self.assertFalse(free["blockers"])
                small = self.resources.plan(device, dict(active, ram_mib=4096), 6047, True)
                self.assertFalse(small["hardware_compatible"])
                self.assertFalse(small["memory_blockers"])
        win = dict(self.busy, cuda_total_mib=2048, cuda_free_mib=1024, pressure="unknown")
        limited = self.resources.plan("cuda", win, 6047, True)
        self.assertEqual(limited["minimum_vram_mib"], 2400)
        self.assertIn("total VRAM", limited["hardware_blockers"][0])
        self.assertFalse(limited["memory_blockers"])
        self.assertTrue(ready.video_models.mlx_guard(self.busy)["hardware_compatible"])
        self.assertTrue(ready.video_models.mlx_guard(self.busy)["memory_blockers"])

    def test_mac_check_and_deferred_cli(self):
        from types import SimpleNamespace
        from tools import ltx_pin
        from tests.fixtures.models import stub_model
        torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda:False),
            backends=SimpleNamespace(mps=SimpleNamespace(is_available=lambda:True)), __version__="test")
        with TemporaryDirectory() as tmp, patch.dict(sys.modules, torch=torch), \
                patch.dict(ready.os.environ, STUDIO_MODEL_DIRS=""), \
                patch.object(ready, "ROOT", Path(tmp)), patch.object(ready, "BASE", Path(tmp)), \
                patch.object(ready.os, "chdir"), patch.object(ready, "bootstrap", return_value=None), \
                patch.object(ready, "benchmark") as bench, patch.object(ready, "install") as install, \
                patch.object(self.resources, "snapshot", return_value=self.busy), \
                patch.object(self.resources, "weight_mib", return_value=6047), \
                patch.object(ltx_pin, "runtime", return_value={"device":"mps"}), \
                patch.object(shutil, "which", return_value="ffmpeg"), patch("builtins.print"):
            model = Path(tmp) / "compact-095"
            stub_model(model)
            (model / "studio-compact.json").write_text("{}")
            (model / "text_encoder/compact.safetensors").write_bytes(b"test")
            with patch.object(sys, "argv", ["video.py", "check"]):
                self.assertEqual(ready.main(), 0)
            with patch.object(sys, "argv", ["video.py", "auto", "--refresh"]):
                self.assertEqual(ready.main(), 75)
            reports = {r["action"]: r for path in Path(tmp).glob("ltx-report-*/report.json")
                       for r in [json.loads(path.read_text())]}
            self.assertTrue(reports["check"]["hardware_compatible"])
            self.assertFalse(reports["check"]["any_ready"])
            self.assertEqual(reports["check"]["eligible_models"], ["compact-095"])
            result = reports["auto"]
            self.assertEqual(result["status"], "deferred")
            self.assertEqual(result["eligible_models"], result["deferred_models"])
            self.assertEqual(result["trials"][0]["budget_mib"], 3193)
            self.assertNotIn("failure", result["trials"][0])
            self.assertNotIn("pinned", result)
            bench.assert_not_called()
            install.assert_not_called()

    def test_worker_waits_after_launch_race(self):
        fit = self.resources.capacity(self.busy, 15360)
        before = self.resources.readiness("mps", self.busy, fit, 7168)
        after = self.resources.readiness("mps", self.idle, fit, 7168)
        with patch.dict(os.environ, {self.resources.WAIT_DEADLINE:"100"}), \
                patch.object(self.resources.time, "monotonic", return_value=10), \
                patch.object(self.resources.time, "sleep") as sleep, \
                patch.object(self.resources, "snapshot", side_effect=[self.busy, self.idle]) as snapshot:
            got = self.resources.wait_for_memory(lambda: self.resources.readiness(
                "mps", self.resources.snapshot("mps"), fit, 7168))
            self.assertEqual(got, after)
            self.assertEqual(snapshot.call_count, 2)
            sleep.assert_called_once_with(10)
        with patch.dict(os.environ, {self.resources.WAIT_DEADLINE:"100"}), \
                patch.object(self.resources.time, "monotonic", return_value=101), \
                patch.object(self.resources.time, "sleep") as sleep:
            with self.assertRaises(self.resources.MemoryDeferred):
                self.resources.wait_for_memory(lambda: before)
            sleep.assert_not_called()
        with patch.dict(os.environ, {self.resources.WAIT_DEADLINE:"100"}), \
                patch.object(self.resources.time, "monotonic", return_value=1), \
                patch.object(self.resources.time, "sleep") as sleep:
            with self.assertRaisesRegex(ValueError, "total RAM"):
                self.resources.wait_for_memory(lambda: dict(hardware_blockers=["Need total RAM"],
                                                            memory_blockers=[]))
            sleep.assert_not_called()

    def test_deadline_inherited_and_restored(self):
        import subprocess
        name = self.resources.WAIT_DEADLINE
        with patch.dict(os.environ, {name:"42"}):
            with self.resources.memory_deadline(123):
                child = subprocess.check_output([sys.executable, "-c",
                    f"import os; print(os.environ[{name!r}])"], text=True)
                self.assertEqual(child.strip(), "123")
            self.assertEqual(os.environ[name], "42")
            with self.resources.memory_deadline(None):
                self.assertNotIn(name, os.environ)
            self.assertEqual(os.environ[name], "42")

    def test_native_snapshot_does_not_import_torch(self):
        with patch.dict(sys.modules, torch=None):
            for device in ("mps", "cpu"):
                self.assertGreater(self.resources.snapshot(device)["ram_mib"], 0)

    def test_worker_rechecks_pressure(self):
        with patch.object(self.resources, "snapshot", return_value=self.busy):
            with self.assertRaises(ready.MemoryDeferred):
                self.resources.guard(Path("unused"), "mps", True)

    def test_wait_starts_benchmark(self):
        from tools import local_video_ai, ltx_pin
        busy = dict(model="compact-095", device="mps", waiting_for_memory=True, blockers=["pressure"])
        idle = dict(model="compact-095", device="mps", render_ready=True, blockers=[], preview_size=[320,192])
        def render(row, folder):
            self.assertEqual(os.environ[self.resources.WAIT_DEADLINE], "20")
            row.update(seconds=10, sampled_parent_peak_mib=4000)
            (folder / "render").mkdir()
            (folder / "render/generation.json").write_text(json.dumps(
                dict(model=dict(name=row["model"]), job=dict(size=row["preview_size"]))))
        with TemporaryDirectory() as tmp, patch.object(ready, "probe", side_effect=[busy, idle]), \
                patch.object(ready.time, "sleep") as sleep, patch.object(ready.time, "monotonic", return_value=1), \
                patch.object(local_video_ai, "inventory", return_value=[dict(name="compact-095", bytes=1)]), \
                patch.object(ready, "benchmark", side_effect=render) as bench, \
                patch.object(ltx_pin, "runtime"), patch.object(ltx_pin, "save", return_value="compact-095"):
            report = {}
            ready.auto(report, Path(tmp), False, True, deadline=20)
            sleep.assert_called_once_with(10)
            bench.assert_called_once()
            self.assertEqual(report["pinned"], "compact-095")

    def test_wait_rechecks_and_times_out(self):
        pending = dict(model="compact-095", device="mps", waiting_for_memory=True, blockers=["pressure"])
        available = dict(model="compact-095", render_ready=True, blockers=[])
        with patch.object(ready, "probe", side_effect=[pending, available]) as probe, \
                patch.object(ready.time, "monotonic", return_value=5), patch.object(ready.time, "sleep") as sleep:
            self.assertIs(ready.execution_probe("compact-095", "generate", deadline=25), available)
            self.assertEqual(probe.call_count, 2)
            sleep.assert_called_once_with(10)
        with patch.object(ready, "probe", return_value=pending), \
                patch.object(ready.time, "monotonic", side_effect=[5, 8]), patch.object(ready.time, "sleep") as sleep:
            row = ready.execution_probe("compact-095", "benchmark", deadline=8)
            sleep.assert_called_once_with(3)
            with self.assertRaises(ready.MemoryDeferred):
                ready.require_ready(row)

    def test_busy_candidate_prevents_partial_pin(self):
        from tools import local_video_ai, ltx_pin
        def fake_probe(name, *args):
            busy = name == "large"
            return dict(model=name, hardware_compatible=True, waiting_for_memory=busy,
                        blockers=["pressure"] if busy else [], preview_size=[320,192])
        def render(row, folder):
            (folder / "render").mkdir()
            (folder / "render/generation.json").write_text(json.dumps(
                dict(model=dict(name=row["model"]), job=dict(size=row["preview_size"]))))
        with TemporaryDirectory() as tmp, patch.object(ready, "probe", fake_probe), \
                patch.object(ready, "benchmark", side_effect=render) as bench, \
                patch.object(local_video_ai, "inventory", return_value=[
                    dict(name="small", bytes=1), dict(name="large", bytes=2)]), \
                patch.object(ltx_pin, "save") as save:
            report = {}
            with self.assertRaises(ready.MemoryDeferred):
                ready.auto(report, Path(tmp), False, True)
            self.assertEqual(report["eligible_models"], ["small", "large"])
            self.assertEqual(report["deferred_models"], ["large"])
            bench.assert_called_once()
            save.assert_not_called()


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
            report = ready.probe("compact-095", action="install")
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
                self.assertEqual(result["cuda_total_mib"], 4096 if name=="Windows" else None)
                if name=="Darwin":
                    self.assertEqual(result["pressure"],"normal")
                    self.assertEqual(result["kernel_available_mib"],result["ram_mib"]*38//100)
