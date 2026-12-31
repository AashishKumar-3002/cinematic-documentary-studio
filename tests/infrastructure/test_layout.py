"""Protect the refactored layout and backwards-compatible runtime boundaries."""
import importlib
import subprocess
import sys
import unittest
from unittest.mock import patch

from tests.fixtures.paths import REPO_ROOT


class LayoutTests(unittest.TestCase):
    def test_no_loose_first_party_tests(self):
        # Ignore third-party packages and the user's untracked, ignored runtime caches.
        import pathlib
        import shutil
        if not shutil.which("git") or not (REPO_ROOT / ".git").exists():
            self.skipTest("Tracked-layout assertion needs a Git checkout")
        result = subprocess.check_output(["git", "ls-files", "--cached", "--others",
                                          "--exclude-standard", "-z"], cwd=REPO_ROOT)
        paths = {pathlib.PurePosixPath(raw) for raw in result.decode("utf-8").split("\0")
                 if raw and (REPO_ROOT / raw).is_file()}
        self.assertNotIn(pathlib.PurePosixPath("smoke_ltx_compact.py"), paths)
        self.assertFalse([p for p in paths if p.parts[0] in {"tools", "studio_backend"}
                          and p.name.startswith("test_") and p.suffix == ".py"])
        self.assertEqual({p.name for p in paths if len(p.parts) == 1 and p.suffix == ".py"},
                         {"studio.py", "video.py", "ltx_ready.py"})

    def test_legacy_ltx_import_and_launchers(self):
        runtime = importlib.import_module("tools.runtime.ltx_ready")
        self.assertIs(importlib.import_module("ltx_ready"), runtime)
        self.assertEqual(runtime.BASE, REPO_ROOT)
        self.assertEqual(runtime.LAUNCHER, REPO_ROOT / "ltx_ready.py")
        for launcher in ["ltx_ready.py", "video.py"]:
            proc = subprocess.run([sys.executable, str(REPO_ROOT / launcher), "--help"],
                                  cwd=REPO_ROOT, capture_output=True, text=True, check=True)
            self.assertIn("usage:", proc.stdout.lower())

    def test_setup_smoke_is_explicit_and_checkout_relative(self):
        runtime = importlib.import_module("tools.runtime.ltx_ready")
        with patch.object(runtime.subprocess, "run") as run, patch.object(runtime.shutil, "which", return_value=None):
            runtime.setup()
        args = run.call_args.args[0]
        self.assertEqual(args[1:], ["-Es", "-m", "tests.smoke.ltx_compact"])
        self.assertEqual(run.call_args.kwargs["cwd"], REPO_ROOT)
        self.assertTrue((REPO_ROOT / "tests/smoke/ltx_compact.py").is_file())

    def test_dependency_forwarders_resolve(self):
        for path in [REPO_ROOT / "requirements.txt", REPO_ROOT / "studio_backend/requirements.txt",
                     REPO_ROOT / "requirements/test.txt"]:
            references = [line[3:].strip() for line in path.read_text().splitlines() if line.startswith("-r ")]
            self.assertEqual(len(references), 1)
            self.assertTrue((path.parent / references[0]).resolve().is_file())
