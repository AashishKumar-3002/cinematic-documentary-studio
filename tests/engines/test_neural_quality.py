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
