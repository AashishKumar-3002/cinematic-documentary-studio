"""Exercise the shared invocation contract without downloading weights."""
from contextlib import nullcontext
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tools import diffusers_runtime as runtime


class DiffusersRuntime(unittest.TestCase):
    def setUp(self):
        torch = SimpleNamespace(inference_mode=nullcontext, Generator=Mock())
        torch.Generator.return_value.manual_seed.side_effect = lambda seed: seed
        context = patch.dict(sys.modules, torch=torch)
        context.start()
        self.addCleanup(context.stop)
        self.pipe = Mock(studio_prompts=None, return_value=SimpleNamespace(frames=[["frame"]]))
        self.args = (dict(prompt="tram", negative="blur", seed=42, steps=50), [832, 480], 49, 24)

    def test_local_loading(self):
        cls = Mock()
        runtime.load(cls, "bundle", "bf16", tokenizer=None)
        cls.from_pretrained.assert_called_once_with("bundle", torch_dtype="bf16", tokenizer=None,
                                                   local_files_only=True, use_safetensors=True)

    def test_text_and_image(self):
        for interface, image in [(runtime.FRAMES, None), (runtime.FIRST_IMAGE, object())]:
            frames = runtime.infer(self.pipe, interface, *self.args, conditioning=image)
            self.assertEqual(frames, ["frame"])
            kwargs = self.pipe.call_args.kwargs
            self.assertEqual(kwargs.get("image"), image)
            self.assertEqual(kwargs["negative_prompt"], "blur")
            self.assertNotIn("frame_rate", kwargs)
            self.assertEqual(kwargs["num_inference_steps"], 50)
            self.assertEqual(kwargs["generator"], 42)

    def test_conditions_and_precomputed_prompts(self):
        self.pipe.studio_prompts = {"prompt_embeds": "encoded"}
        runtime.infer(self.pipe, runtime.CONDITIONS, *self.args, conditioning=["keyframe"],
                      offset=8, sampler={"guidance_scale": 1.0})
        kwargs = self.pipe.call_args.kwargs
        self.assertEqual(kwargs["generator"], 50)
        self.assertEqual(kwargs["conditions"], ["keyframe"])
        self.assertNotIn("prompt", kwargs)
        self.assertEqual(kwargs["prompt_embeds"], "encoded")
        self.assertEqual(kwargs["guidance_scale"], 1.0)

    def test_joint_output(self):
        self.pipe.return_value = (["frames"], ["sound"])
        self.assertEqual(runtime.infer(self.pipe, runtime.AUDIO_VIDEO, *self.args), ("frames", "sound"))
        self.assertFalse(self.pipe.call_args.kwargs["return_dict"])
        self.assertEqual(self.pipe.call_args.kwargs["frame_rate"], 24)
        self.pipe.return_value = (["frames"], None)
        with self.assertRaises(ValueError):
            runtime.infer(self.pipe, runtime.AUDIO_VIDEO, *self.args)

    def test_reject_incompatible_inputs_before_inference(self):
        with self.assertRaises(ValueError):
            runtime.infer(self.pipe, runtime.FIRST_IMAGE, *self.args)
        with self.assertRaises(ValueError):
            runtime.infer(self.pipe, runtime.FRAMES, *self.args, conditioning=object())
        self.pipe.assert_not_called()
