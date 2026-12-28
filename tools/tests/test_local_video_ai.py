from fractions import Fraction
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tools import local_video_ai as ai, local_cut, shot_engines


class LocalGeneration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        env = patch.dict(os.environ, STUDIO_LTX_ROOT=str(self.root))
        env.start()
        self.addCleanup(env.stop)
        self.model = self.root / "test"
        self.stub(self.model)
        self.take = dict(route="ltx", model="test", prompt="Lantern crossing", need="motion")

    @staticmethod
    def stub(path):
        path.mkdir(exist_ok=True)
        (path / "model_index.json").write_text(json.dumps(ai.COMPONENTS))
        (path / "LICENSE").write_text("Test only")
        for k in ("scheduler", "tokenizer"):
            (path / k).mkdir()
            (path / k / (k + "_config.json")).write_text("{}")
        for key in ("vae", "text_encoder", "transformer"):
            (path / key).mkdir()
            (path / key / "config.json").write_text("{}")
            (path / key / "model.safetensors").write_bytes(b"fixture")

    def test_schedule(self):
        for n in range(2, 260):
            spans = list(ai.schedule(n, 81))
            rebuilt = []
            for start, stop, padded in spans:
                self.assertTrue(stop - start <= padded <= 81 and padded % 8 == 1)
                rebuilt.extend(range(start + int(start > 0), stop))
            self.assertEqual(rebuilt, list(range(n)))

    def test_inputs(self):
        self.assertEqual(local_cut.sources({"take": self.take, "id": "A"}), [])
        for extra in [dict(seed=-1), dict(steps=True), dict(chunk=10), dict(first="a", guide="b")]:
            with self.assertRaises(ValueError):
                ai.inputs({**self.take, **extra})
        with self.assertRaisesRegex(ValueError, "End conditioning"):
            ai.generate(self.root, {**self.take, "last": "end.png"}, self.root, [96, 64], 12, Fraction(24))

    def test_weight_and_reference_invalidation(self):
        (self.root / "a.png").write_bytes(b"A")
        shot = dict(id="A", take=dict(self.take, first="a.png"))
        plan = dict(delivery=dict(size=[96, 64]), spec={}, canon={})

        def record():
            return local_cut.record(self.root, plan, shot, 1)

        before = record()
        (self.model / "vae/model.safetensors").write_bytes(b"changed")
        self.assertNotEqual(before, record())
        before = record()
        (self.root / "a.png").write_bytes(b"B")
        self.assertNotEqual(before, record())

    def test_reject_unsafe_or_unlicensed(self):
        with self.assertRaises(ValueError):
            ai.metadata("../test")
        (self.model / "weights.bin").touch()
        self.assertIn("error", ai.inventory()[0])
        (self.model / "LICENSE").unlink()
        with self.assertRaisesRegex(ValueError, "licence"):
            ai.metadata("test")

    def test_install(self):
        def download(**kw):
            self.assertNotIn("*", kw["allow_patterns"])
            self.stub(kw["local_dir"])

        with patch.dict(sys.modules, huggingface_hub=SimpleNamespace(snapshot_download=download)):
            with self.assertRaises(ValueError):
                ai.install("copy", "test/repo", "main", "LICENSE")
            self.assertEqual(ai.install("copy", "test/repo", "a" * 40, "LICENSE")["name"], "copy")
            with self.assertRaises(ValueError):
                ai.install("copy", "test/repo", "a" * 40, "LICENSE")

    @patch("tools.local_video_ai.infer")
    def test_oom_retries_once(self, infer):
        infer.side_effect = RuntimeError("out of memory")
        dev = SimpleNamespace(is_available=lambda: False)
        with patch.dict(sys.modules, torch=SimpleNamespace(cuda=dev, backends=SimpleNamespace(mps=dev))):
            with self.assertRaisesRegex(ValueError, "out of memory"):
                ai.generate(self.root, self.take, self.root, [96, 64], 17, Fraction(24))
        self.assertEqual([call.args[-1] for call in infer.call_args_list], [False, True])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg")
    def test_missing_model_falls_back_to_clip(self):
        (self.root / "build/local").mkdir(parents=True)
        local_cut.run("ffmpeg", "-f", "lavfi", "-i", "testsrc2=s=96x64:r=24:d=1", self.root / "ok.mp4")
        shot = {
            "id": "A",
            "in": 0,
            "out": 12,
            "take": dict(
                route="auto",
                need="motion",
                candidates=[dict(self.take, model="absent", quality=100), dict(route="clip", src="ok.mp4")],
            ),
        }
        plan = dict(spec={}, canon={}, shots=[shot], delivery=dict(size=[96, 64]))
        inventory = shot_engines.registry(self.root)
        inventory["routes"]["ltx"].update(runtime=sys.executable, reason=None)
        target, report = local_cut.dispatch(
            self.root, plan, 0, 1, inventory, self.root, Fraction(24), False
        )
        self.assertTrue(target.is_file())
        self.assertIn("Unknown local model", report["attempts"][0]["reason"])
        self.assertEqual(report["selected"], 1)


@unittest.skipUnless(
    os.getenv("STUDIO_TEST_LTX") == "1", "Opt-in real CPU inference with random tiny weights"
)
class TinyLTX(unittest.TestCase):
    def test_offline_inference(self):
        from diffusers import (
            LTXPipeline,
            AutoencoderKLLTXVideo,
            LTXVideoTransformer3DModel,
            FlowMatchEulerDiscreteScheduler,
        )
        from transformers import T5Config, T5EncoderModel, T5TokenizerFast
        import torch
        import sentencepiece as sp
        from PIL import Image

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        env = patch.dict(os.environ, STUDIO_LTX_ROOT=str(root), HF_HUB_OFFLINE="1")
        env.start()
        self.addCleanup(env.stop)
        torch.manual_seed(1)
        sp.SentencePieceTrainer.train(
            sentence_iterator=iter(["A blue lantern swings gently", "A bird flying over a mountain"]),
            model_prefix=str(root / "token"),
            vocab_size=32,
            pad_id=0,
            unk_id=2,
            bos_id=-1,
            eos_id=1,
            hard_vocab_limit=False,
        )
        tok = T5TokenizerFast(vocab_file=str(root / "token.model"), extra_ids=0)
        text = T5EncoderModel(
            T5Config(vocab_size=64, d_model=32, d_kv=8, d_ff=64, num_layers=1, num_heads=4)
        )
        vae = AutoencoderKLLTXVideo(
            latent_channels=8,
            block_out_channels=(16,) * 4,
            decoder_block_out_channels=(16,) * 4,
            layers_per_block=(1,) * 5,
            decoder_layers_per_block=(1,) * 5,
        )
        net = LTXVideoTransformer3DModel(
            in_channels=8,
            out_channels=8,
            num_attention_heads=2,
            attention_head_dim=32,
            cross_attention_dim=64,
            num_layers=1,
            caption_channels=32,
        )
        pipe = LTXPipeline(FlowMatchEulerDiscreteScheduler(), vae, text, tok, net)
        pipe.save_pretrained(root / "tiny")
        (root / "tiny/LICENSE").write_text("Synthetic test only")
        Image.new("RGB", (96, 64), "blue").save(root / "a.png")
        Image.new("RGB", (96, 64), "red").save(root / "b.png")
        for i, extra in enumerate(
            [dict(chunk=9), dict(first="a.png", last="b.png", int8=True), dict(guide="0/generated.mp4")]
        ):
            take = dict(
                route="ltx",
                device="cpu",
                model="tiny",
                prompt="A blue lantern swings gently",
                steps=2,
                **extra
            )
            job = root / "job.json"
            job.write_text(json.dumps(dict(size=[96, 64], fps="24000/1001", frames=17, take=take)))
            result = ai.standalone(job, root / str(i))
            local_cut.verify(Path(result["video"]), Fraction(24000, 1001), 17, True)

        # Production path uses the same inference, timing checks and receipts.
        shot = {"id": "A", "in": 0, "out": 17, "take": dict(take, need="motion")}
        plan = dict(spec={}, canon={}, shots=[shot], delivery=dict(size=[96, 64]))
        (root / "build/local").mkdir(parents=True)
        work = root / "work"
        work.mkdir()
        target, report = local_cut.dispatch(
            root, plan, 0, 1, shot_engines.registry(root), work, Fraction(24000, 1001), False
        )
        self.assertEqual(report["attempts"][0]["generation"]["device"], "cpu")
        self.assertTrue(target.is_file())
