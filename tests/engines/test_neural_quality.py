import unittest
from tools import neural_quality as quality


class NeuralQualityTests(unittest.TestCase):
    recipe = dict(adapter="wan", preview_size=[832,480], devices={"cuda":[26000,20480]})
    pin = dict(size=[832,480], steps=30, frames=25, system={"device":"cuda"})

    def test_preview_and_native_profile(self):
        self.assertEqual(quality.plan(self.pin, self.recipe, 49, "preview")["size"], [832,480])
        new = quality.plan(self.pin, self.recipe, 49, "production")
        self.assertEqual(new["size"], [1280,704])
        self.assertEqual(new["steps"],50)
        self.assertEqual(new["guidance_scale"],5.0)
        self.assertFalse(new["production_verified"])
        self.assertEqual(self.pin["steps"],30)
        self.assertEqual(quality.plan(self.pin, self.recipe, 49, "production", "test", 40)["negative"], "test")

    def test_unsupported_layout_and_capacity(self):
        for recipe in (None, {"adapter":"ltx"}, {"adapter":"wan"}):
            with self.assertRaises(ValueError):
                quality.plan(self.pin, recipe, 49, "production")
        with self.assertRaises(ValueError):
            quality.plan(dict(self.pin, system={"device":"mps"}), self.recipe, 49, "production")
        with self.assertRaises(ValueError):
            quality.plan(self.pin, self.recipe, 241, "production")
        mem = dict(ram_mib=65536, available_mib=49152, pressure="normal",
                   cuda_total_mib=24576, cuda_free_mib=23500)
        self.assertFalse(quality.production_admission(self.recipe, mem,49)["blockers"])
        mem["cuda_free_mib"] = 18000
        result = quality.production_admission(self.recipe, mem,49)
        self.assertTrue(result["hardware_compatible"])
        self.assertTrue(result["memory_blockers"])

    def test_profile_matrix(self):
        from tools.video_catalog import entry
        systems = [
            ("ltx25-mlx-q4", "mps", 16, None, [640,384], 8),
            ("ltx098-2b-distilled", "cuda", 16, 4096, [512,320], 8),
            ("ltx2-av", "cuda", 96, 32768, [832,480], 30),
            ("wan21-1.3b", "cuda", 64, 16384, [832,480], 30),
        ]
        for model, device, ram, vram, size, steps in systems:
            system = dict(device=device, memory_gib=ram, vram_mib=vram)
            plan = quality.plan(dict(self.pin,system=system),entry(model),49,"production")
            self.assertEqual((plan["size"],plan["steps"]), (size,steps))
            self.assertFalse(plan["production_verified"])
        with self.assertRaises(ValueError):
            quality.production_profile(entry("ltx2-av"),dict(device="cuda",memory_gib=16,vram_mib=4096),49)
