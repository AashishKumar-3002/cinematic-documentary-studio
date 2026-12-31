"""Synthetic, silent offline media fixtures shared across regression tests."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from PIL import Image, ImageDraw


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
