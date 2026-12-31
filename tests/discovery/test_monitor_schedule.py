"""Check native scheduler definitions and isolated lifecycle operations."""
from tests.fixtures.paths import REPO_ROOT
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(REPO_ROOT / 'tools'))
import monitor_schedule as scheduler


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        cache = scheduler.topic_monitor.ROOT / ".cache/monitor-tests"
        cache.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=cache)
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.root = self.home / "a space $value %name"

    def test_launchd_preserves_argument_boundaries(self):
        label, files = scheduler.jobs("Darwin", self.root, self.root / "python", self.home, 3)
        data = plistlib.loads(next(iter(files.values())).encode())
        self.assertEqual(data["ProgramArguments"],
                         [str(self.root / "python"), str(self.root / "tools/topic_monitor.py"), "run"])
        self.assertEqual(data["StartInterval"], 10800)
        self.assertEqual(data["Label"], label)
        self.assertNotEqual(label, scheduler.jobs("Darwin", self.home, self.root / "python", self.home, 3)[0])

    def test_systemd_preserves_special_path_characters(self):
        with patch.dict(scheduler.os.environ, {"XDG_CONFIG_HOME": str(self.home / ".config")}):
            _, files = scheduler.jobs("Linux", self.root, self.root / "python", self.home, 3)
        service = next(v for p, v in files.items() if p.suffix == ".service")
        timer = next(v for p, v in files.items() if p.suffix == ".timer")
        self.assertIn('ExecStart=:"', service)
        self.assertIn("$value %%name", service)
        self.assertIn("WorkingDirectory=" + str(self.root).replace("%", "%%") + "\n", service)
        self.assertIn("OnUnitActiveSec=3h", timer)
        with self.assertRaises(ValueError):
            scheduler.systemd_quote("bad\npath")

    def test_linux_install_and_remove_keep_other_units(self):
        with patch.dict(scheduler.os.environ, {"XDG_CONFIG_HOME": str(self.home / ".config")}):
            label, files = scheduler.jobs("Linux", self.root, self.root / "python", self.home, 2)
        unrelated = next(iter(files)).parent / "other.service"
        unrelated.parent.mkdir(parents=True)
        unrelated.write_text("preserve")
        with patch.object(scheduler.shutil, "which", return_value="/usr/bin/systemctl"), patch.object(scheduler, "execute") as execute:
            scheduler.configure("Linux", "install", label, files)
            self.assertTrue(all(p.exists() for p in files))
            execute.assert_any_call(["systemctl", "--user", "restart", label + ".timer"])
            scheduler.configure("Linux", "remove", label, files)
        self.assertTrue(all(not p.exists() for p in files))
        self.assertEqual(unrelated.read_text(), "preserve")

    def test_launchd_reinstall_and_remove_only_named_agent(self):
        label, files = scheduler.jobs("Darwin", self.root, self.root / "python", self.home, 2)
        found = subprocess.CompletedProcess([], 0, "", "")
        with patch.object(scheduler.shutil, "which", return_value="/bin/launchctl"), patch.object(scheduler.os, "getuid", return_value=501, create=True), patch.object(scheduler.subprocess, "run", return_value=found), patch.object(scheduler, "execute") as execute:
            scheduler.configure("Darwin", "install", label, files)
            execute.assert_any_call(["launchctl", "bootout", "gui/501/" + label])
            path = next(iter(files))
            self.assertEqual(plistlib.loads(path.read_bytes())["Label"], label)
            execute.assert_any_call(["launchctl", "bootstrap", "gui/501", str(path)])
            scheduler.configure("Darwin", "remove", label, files)
            self.assertFalse(path.exists())

    def test_launchd_inspection_failure_preserves_file(self):
        label, files = scheduler.jobs("Darwin", self.root, self.root / "python", self.home, 2)
        path = next(iter(files))
        path.parent.mkdir(parents=True)
        path.write_text("old")
        failed = subprocess.CompletedProcess([], 1, "", "Permission denied")
        with patch.object(scheduler.shutil, "which", return_value="/bin/launchctl"), patch.object(scheduler.os, "getuid", return_value=501, create=True), patch.object(scheduler.subprocess, "run", return_value=failed):
            with self.assertRaises(RuntimeError):
                scheduler.configure("Darwin", "install", label, files)
        self.assertEqual(path.read_text(), "old")


if __name__ == "__main__":
    unittest.main()
