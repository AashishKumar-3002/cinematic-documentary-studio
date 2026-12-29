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
