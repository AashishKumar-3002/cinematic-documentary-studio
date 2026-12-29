"""Real offline media fixtures for the reference workflow. No model downloads."""
from pathlib import Path
import json
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw
from tools import ltx_pin, video_reference as ref


def picture(x=10, colour="red", background="navy"):
    img = Image.new("RGB", (160, 96), background)
    ImageDraw.Draw(img).rectangle((x, 15, x+45, 80), fill=colour)
    return img


def movie(path, images):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", "160x96", "-r", "24", "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    str(path)], input=b"".join(im.tobytes() for im in images), check=True)
    return path


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.image = self.root / "subject.png"
        picture().save(self.image)


class Reference(Files):
    def test_first_frame(self):
        clip = movie(self.root/"test.mp4", [picture(10+i) for i in range(9)])
        self.assertTrue(ref.validate(self.image, clip)["verified"])
        picture(110).save(self.image)
        self.assertFalse(ref.validate(self.image, clip)["verified"])
        self.assertEqual(ref.still(self.image, (96,64)).size, (96,64))
        Image.new("RGBA", (160,96)).save(self.image)
        with self.assertRaises(ValueError):
            ref.still(self.image)

    def test_pin_requires_visual_evidence(self):
        role = "image-to-video"
        system = dict(device="mps")
        take = dict(model="test", device="mps", role=role, steps=8, chunk=9, first="img.png")
        receipt = dict(job=dict(take=take, size=[320,192], frames=9), device="mps",
                       model=dict(name="test",sha256="test-sha"))
        row = dict(role=role, exit_code=0, stream={"nb_read_frames":"9"}, seconds=10)
        with self.assertRaises(ValueError):
            ltx_pin.save(self.root, row, receipt, system)
        row["conditioning"] = dict(verified=True)
        ltx_pin.save(self.root, row, receipt, system)
        with patch.object(ltx_pin, "runtime", return_value=system):
            self.assertEqual(ltx_pin.resolve(self.root, dict(role=role))[1], "test-sha")


class Keyframes(Files):
    def test_selection_and_manual_time(self):
        from tools.video_keyframes import create
        clip = movie(self.root/"input.mp4", [Image.new("RGB",(160,96))]*6 + [picture()]*18)
        chosen = create(self.root/"best", video=clip)
        self.assertGreater(ref.thumbnail(ref.still(chosen)).std(), 10)
        manual = create(self.root/"manual", video=clip, at=0)
        self.assertLess(ref.thumbnail(ref.still(manual)).std(), 2)
        with self.assertRaises(FileExistsError):
            create(self.root/"manual", video=clip)
        with self.assertRaises(ValueError):
            create(self.root/"bad", video=clip, at=-1)

    def test_prompt_draft(self):
        from tools.video_keyframes import create
        from unittest.mock import Mock
        renderer = Mock()
        renderer.draw.return_value = movie(self.root/"new.mp4", [picture()]*9)
        self.assertTrue(create(self.root/"art", prompt="a square", renderer=renderer).is_file())
        renderer.draw.assert_called_once_with(self.root/"art/draft", "cinematic", "a square", seed=0)


class Characters(Files):
    def test_copy_integrity_and_versioning(self):
        from tools import video_characters as assets
        data = assets.register(self.root, "ember", self.image, "red", [.05,.1,.5,.9])
        self.image.unlink()
        self.assertEqual(assets.list_all(self.root), [data])
        with self.assertRaisesRegex(ValueError, "already"):
            assets.register(self.root, "ember", self.image)
        _, path = assets.load(self.root, "ember")
        picture(72).save(path)
        with self.assertRaisesRegex(ValueError, "Changed"):
            assets.load(self.root, "ember")

    def test_bad_ids_and_regions(self):
        from tools import video_characters as assets
        for name in ["../user", "a/b", "aux", "NUL", ".hidden", "a\\b", ""]:
            with self.assertRaises(ValueError):
                assets.register(self.root, name, self.image)
        with self.assertRaises(ValueError):
            assets.register(self.root, "ember", self.image, region=[0,.5,1,.2])
        self.assertEqual(assets.list_all(self.root), [])


class Style(Files):
    def test_consistent_palette(self):
        from tools import video_direction as vd
        a = vd.prepare("scene one", style="anime", look=self.image)
        b = vd.prepare("scene two", style="anime", look=self.image)
        self.assertEqual(a["palette"], b["palette"])
        self.assertIn("#ff0000", a["prompt"])
        self.assertIn("cel shadows", b["prompt"])
        self.assertEqual(vd.colour_error(a["colour_profile"], ref.thumbnail(picture())), 0)
        self.assertGreater(vd.colour_error(a["colour_profile"], ref.thumbnail(picture(background="white"))), 40)
        with self.assertRaises(ValueError):
            vd.prepare("shot", style="typo")


class Direction(Files):
    def test_motion_and_pose(self):
        from tools.video_direction import prepare
        direct = prepare("vase", camera="locked", pose="upright", motion="leaves flutter")
        for text in ["vase", "Fixed tripod", "upright", "leaves flutter"]:
            self.assertIn(text, direct["prompt"])
        for bad in [dict(camera="zoom-ish"), dict(motion=" "), dict(pose=23)]:
            with self.assertRaises(ValueError):
                prepare("scene", **bad)

    def test_native_dual_anchors(self):
        from tools import local_cut, native_mlx, video_catalog
        from fractions import Fraction
        model = next(m for m in video_catalog.load()["models"] if m["adapter"]=="mlx-native")
        take = dict(prompt="leaves flutter", seed=42, first=self.image.name, last="end.png")
        picture(60).save(self.root/take["last"])
        with patch("platform.system",return_value="Darwin"), patch("platform.machine",return_value="arm64"), \
                patch.object(native_mlx,"executable",return_value="mlx"), \
                patch.object(native_mlx.ltx_resources,"snapshot",return_value=dict(
                    ram_mib=16384, available_mib=9000, pressure="normal")), \
                patch.object(local_cut,"verify"), patch.object(subprocess,"run") as run:
            native_mlx.render(self.root,model,take,self.root,self.root,[512,320],49,Fraction(24))
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[-8:], ["--image", str(self.image.resolve()), "0", "1.0",
                                    "--image", str((self.root/"end.png").resolve()), "48", "1.0"])
        self.assertEqual(cmd[cmd.index("--seed")+1], "42")


class Continuity(Files):
    def review(self, images, **options):
        from tools.video_continuity import examine
        path = movie(self.root/(str(len(list(self.root.glob("*.mp4"))))+".mp4"), images)
        return examine(path, **options)

    def test_motion_and_subject(self):
        region = [.09, .22, .28, .72]
        good = self.review([picture(10+i) for i in range(25)], region=region,
                           reference=self.image, expected=dict(frames=25, size=[160,96]))
        self.assertTrue(good["passed"], good)
        bad = self.review([picture()]*3 + [picture(colour="lime")]*5, region=region)
        self.assertIn("subject_drift", bad["events"])
        self.assertGreaterEqual(bad["events"]["subject_drift"]["first_frame"], 3)

    def test_flash_colour_and_holds(self):
        bad = self.review([picture()]*13 + [picture(background="white")]*5, end=self.image)
        for reason in ["end_frame_mismatch","palette_drift","luma_jump","frozen_run"]:
            self.assertIn(reason, bad["events"])
        with self.assertRaisesRegex(ValueError, "count"):
            self.review([picture()]*3, expected=dict(size=[160,96], frames=9))

    def test_travel_and_crop(self):
        from tools.video_continuity import fitted_region
        self.assertAlmostEqual(fitted_region(self.image, [.35,.2,.65,.8], (96,96))[0], .25)
        result = self.review([picture(10+2*i) for i in range(22)],
                             region=[.04,.1,.38,.9], travel=.10)
        self.assertIn("subject_travel", result["events"])

    def test_locked_camera(self):
        import numpy as np
        from tools.video_continuity import camera_shift
        first = np.random.default_rng(7).uniform(0,255,(54,96,3))
        self.assertEqual(camera_shift(first, np.roll(first, 4, axis=1)), [4,0])
        self.assertIsNone(camera_shift(first, first))
