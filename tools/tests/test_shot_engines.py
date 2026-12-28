import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import shot_engines as engines


class BackendTests(unittest.TestCase):
    def test_windows_and_mac_without_nvidia(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(engines, "probe", return_value=""):
            with patch.object(engines.platform, "system", return_value="Windows"), \
                    patch("ctypes.windll", create=True) as dll:
                dll.kernel32.GlobalMemoryStatusEx.return_value = 0
                self.assertEqual(engines.hardware(Path(temp))["gpu"], [])
            with patch.object(engines.platform, "system", return_value="Darwin"), \
                    patch.object(engines, "probe", side_effect=["8589934592", "", "Apple M1"]):
                mac = engines.hardware(Path(temp))
                self.assertTrue(mac["gpu"][0]["unified_memory"])
                self.assertEqual(mac["ram_mb"], 8192)

    def test_native_film_must_match(self):
        inventory = {"routes": {"bloodshot": {"runtime": "/films/gauge", "reason": None}},
                     "hardware": {"available_mb": 2048, "disk_mb": 1000, "gpu": []}}
        take = {"route": "bloodshot", "film": "other"}
        self.assertIn("match", engines.blocked(take, inventory))
        take["film"] = "gauge"
        self.assertIsNone(engines.blocked(take, inventory))
        take["min_ram_mb"] = 4096
        self.assertIn("ram", engines.blocked(take, inventory))

    def test_adapter_commands(self):
        out = Path("render.mp4")
        def build(route, src):
            return engines.command({"route": route, "composition": "Demo"}, Path(src), out, "tool", 12)
        self.assertEqual(build("bloodshot", "demo.blood"), ["tool", "-o", out, "--preset", "master"])
        self.assertIn("--disable-autoexec", build("blender", "demo.blend"))
        self.assertIn("Demo", build("remotion", "main.ts"))
        for route in ("threejs", "hyperframes"):
            self.assertIn("--output", build(route, "demo/index.html"))

    def test_dependency_and_intent_validation(self):
        with self.assertRaisesRegex(ValueError, "downgrade"):
            list(engines.candidates({"route": "auto", "need": "performance",
                                     "candidates": [{"route": "clip", "need": "hold"}]}))
