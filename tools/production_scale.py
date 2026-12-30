"""Bound intermediate disk use and avoid loading a second model during diffusion."""
from contextlib import closing
from itertools import islice
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from PIL import Image

from tools.director import check


def upscale(images, size, stage, executable):
    width, height = size
    with closing(images):
        while batch := list(islice(images, 8)):
            with TemporaryDirectory(dir=stage) as tmp:
                root = Path(tmp)
                source, out = root/"input", root/"output"
                source.mkdir()
                out.mkdir()
                for i, image in enumerate(batch):
                    image.save(source/f"{i:03}.png")
                subprocess.run([executable, "-i", str(source), "-o", str(out),
                                "-n", "realesrgan-x4plus", "-s", "4", "-t", "128", "-f", "png"],
                               check=True, timeout=600, stdin=subprocess.DEVNULL)
                for i in range(len(batch)):
                    with Image.open(out/f"{i:03}.png") as image:
                        check(image.size == (width*4, height*4), "Unexpected Real-ESRGAN dimensions")
                        yield image.convert("RGB")
