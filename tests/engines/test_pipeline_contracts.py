import json
from pathlib import Path
import tempfile
import unittest

from tools import pipeline_contracts as contracts, video_models


class PipelineContracts(unittest.TestCase):
    def test_layout_controls_conditioning(self):
        index = dict(video_models.WAN, _class_name="WanPipeline")
        self.assertEqual(contracts.routes(index)[1], {contracts.TEXT: "WanPipeline"})
        index["expand_timesteps"] = True
        self.assertEqual(contracts.routes(index)[1][contracts.IMAGE], "WanImageToVideoPipeline")
        for extra in (dict(transformer_2=index["transformer"]), dict(custom=["hub", "Unknown"]),
                      dict(_class_name="UntrustedPipeline")):
            self.assertFalse(contracts.routes(dict(index, **extra))[1])

    def test_legacy_cache_needs_matching_receipt(self):
        model = dict(id="local", source="huggingface-index", repo="example/weights",
                     revision="a"*40, adapter="wan", tasks=[contracts.TEXT], rank={"cinematic": 92})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root / "local"
            directory.mkdir()
            (directory / "model_index.json").write_text(json.dumps(dict(
                video_models.WAN, _class_name="WanPipeline", expand_timesteps=True)))
            for revision in ("b"*40, "a"*40):
                receipt = dict(repo=model["repo"], revisions={model["repo"]: revision})
                (directory / "studio-source.json").write_text(json.dumps(receipt))
                result = contracts.upgrade(model, root)
                self.assertEqual(contracts.IMAGE in result["rank"], revision == model["revision"])
                self.assertEqual(result["id"], model["id"])
            self.assertEqual(model["tasks"], [contracts.TEXT])
