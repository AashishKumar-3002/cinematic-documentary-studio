from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import native_mlx, video_guidance as guides


class Guides(unittest.TestCase):
    def test_validation(self):
        for config in ({"every":0}, {"every":17}, {"every":48}, {"strength":float("nan")}, {"strength":True}):
            with self.assertRaises(ValueError):
                guides.schedule(config, 49)
        keys = guides.schedule({}, 25)
        for data in (dict(hold_frame=8), dict(guide="clip.mp4"), dict(keyframes=keys[::-1])):
            with self.assertRaises(ValueError):
                guides.paths(dict(dict(first="ref.png", keyframes=keys), **data))

    def test_mlx_receives_ordered_strengths(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            take = dict(first="reference.png", last="end.png", prompt="a gust",
                        keyframes=guides.schedule(dict(every=16),49))
            for file in ("reference.png", "end.png"):
                (folder / file).touch()
            self.enterContext(patch.object(native_mlx, "executable", return_value="mlx"))
            self.enterContext(patch("platform.machine", return_value="arm64"))
            self.enterContext(patch("platform.system", return_value="Darwin"))
            self.enterContext(patch.object(native_mlx, "ltx_resources"))
            self.enterContext(patch.object(native_mlx, "guard"))
            self.enterContext(patch.object(native_mlx.local_cut, "verify"))
            run = self.enterContext(patch.object(native_mlx.subprocess, "run"))
            native_mlx.render(folder, dict(steps=8), take, folder, folder, [512,320], 49, Fraction(24))
            args = run.call_args.args[0]
            self.assertEqual([args[i+2:i+4] for i,x in enumerate(args) if x=="--image"],
                             [["0","1.0"],["16","0.4"],["32","0.4"],["48","1.0"]])

    def test_diffusers_owns_overlap_once(self):
        import sys
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        import numpy as np
        from PIL import Image
        from tools import local_video_ai as ai

        modules = {mod:MagicMock(__version__="fixture") for mod in ("torch", "diffusers", "transformers")}
        modules["diffusers.pipelines.ltx.pipeline_ltx_condition"] = SimpleNamespace(LTXVideoCondition=dict)
        calls = []

        def model(**kwargs):
            calls.append([(k["frame_index"], k.get("strength")) for k in kwargs["conditions"]])
            return SimpleNamespace(frames=[np.zeros((17,64,64,3))])

        with TemporaryDirectory() as tmp, patch.dict(sys.modules, modules):
            folder = Path(tmp).resolve()
            Image.new("RGB",(64,64)).save(folder/"reference.png")
            take = dict(first="reference.png", last="reference.png", prompt="reach",
                        chunk=17, keyframes=guides.schedule({},33))
            with patch.object(ai, "load_model", return_value=(model,"cpu")), patch.object(ai.video_catalog,"entry",return_value=None):
                ai.infer(take, {"name":"fixture"}, folder, folder, [64,64], 33, 24, False)
            self.assertEqual(calls, [[(0,None),(8,.4),(16,.4)],[(0,None),(8,.4),(16,None)]])
            self.assertEqual(len(list(folder.glob("0*.png"))),33)
