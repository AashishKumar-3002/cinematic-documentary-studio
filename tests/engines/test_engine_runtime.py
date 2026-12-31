import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools import engine_checks, engine_runtime as runtime, shot_engines as engines


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.root = Path(tmp.name).resolve()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, {"STUDIO_BLOODSHOT_BINARY": "", "STUDIO_BLOODSHOT_ROOT": "",
                                      "STUDIO_TRUST_BLOODSHOT": "", "NODE_PATH": ""})
        env.start()
        self.addCleanup(env.stop)

    def put(self, path, content=""):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        path.chmod(0o755)
        return path

    def test_checkout_and_tracked_source(self):
        launcher = self.put("bloodshot/scripts/bloodshot" + (".cmd" if os.name == "nt" else ""))
        self.put("bloodshot/workspace.blood")
        compiler = self.put("bloodshot/.toolchain/release/bin/blood")
        with patch.dict(os.environ, {"STUDIO_BLOODSHOT_ROOT": str(self.root / "bloodshot"), "BLOOD_BIN": ""}):
            self.assertEqual(runtime.bloodshot(self.root), (str(launcher), str(compiler)))
        src = self.put("studio/demo.blood", "A")
        self.put("bloodshot/src/examples/studio/demo.blood", "B")
        with patch.object(engines, "invoke") as invoke:
            with self.assertRaisesRegex(ValueError, "differs"):
                engines.bloodshot_render(str(launcher), "demo", src, self.root / "out.mp4")
            invoke.assert_not_called()
            src.write_text("B")
            engines.bloodshot_render(str(launcher), "demo", src, self.root / "out.mp4")
            self.assertEqual([c.args[0][1] for c in invoke.call_args_list], ["verify", "render"])
            with self.assertRaises(ValueError):
                engines.bloodshot_render(str(launcher), "../demo", src, self.root / "out.mp4")

    def test_global_and_managed_paths(self):
        local = self.put(".cache/engines/core/node_modules/hyperframes/bin/hyperframes.mjs")
        global_rem = self.put("global/@remotion/cli/remotion-cli.js")
        with patch.dict(os.environ, {"NODE_PATH": str(self.root / "global")}), \
                patch.object(runtime, "capture", return_value=""):
            found = runtime.discover(self.root)
            self.assertEqual(found["hyperframes"], str(local))
            self.assertEqual(found["remotion"], str(global_rem))

    def test_three_is_independent(self):
        found = dict(ffmpeg="f", ffprobe="p", node="node", browser="chrome", threejs="three",
                     puppeteer="puppeteer", hyperframes=None, remotion=None, blender=None,
                     bloodshot_launcher=None, bloodshot_binary=None)
        with patch.object(runtime, "discover", return_value=found), \
                patch.object(engines, "hardware", return_value={}), patch.dict(os.environ, {"STUDIO_TRUST_WEB": "1"}):
            result = engines.registry(self.root)["routes"]
            self.assertTrue(result["threejs"]["available"])
            self.assertIn("Missing hyperframes.", result["hyperframes"]["reason"])
            self.assertFalse(result["remotion"]["available"])

    def test_setup_rolls_back_on_npm_failure(self):
        existing = self.put(".cache/engines/core/proof", "unchanged")
        self.put("package.json", "{}")
        self.put("package-lock.json", "{}")
        with patch.object(runtime.shutil, "which", return_value="npm"), \
                patch.object(runtime.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, stderr=b"offline")):
            with self.assertRaisesRegex(ValueError, "offline"):
                runtime.setup(self.root, True)
        self.assertEqual(existing.read_text(), "unchanged")

    def test_verify_distinguishes_missing_and_failed(self):
        inventory = {"routes": {"blender": {"available": False, "reason": "missing"},
                                "clip": {"available": True}}}
        with patch.object(engine_checks, "smoke", side_effect=ValueError("encoder failed")):
            result = engine_checks.verify(self.root, inventory)
        self.assertEqual(result["blender"]["state"], "skipped")
        self.assertEqual(result["clip"]["state"], "failed")

    def test_telemetry_opt_out(self):
        with patch.object(engines, "invoke") as invoke:
            with self.assertRaisesRegex(ValueError, "did not export"):
                engines.external({"route":"hyperframes", "src":"index.html"}, self.root, self.root,
                                 "hf", 12, 24, None, {"browser":"chrome"}, [320, 180])
            env = invoke.call_args.args[2]
            self.assertEqual(env["HYPERFRAMES_NO_TELEMETRY"], "1")
            self.assertEqual(env["DO_NOT_TRACK"], "1")
