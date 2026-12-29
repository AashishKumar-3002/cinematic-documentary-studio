"""Offline first-frame preparation and conditioning evidence."""
from io import BytesIO
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image, ImageOps


def still(path, size=None):
    with Image.open(path, formats=("JPEG", "PNG", "WEBP", "TIFF", "BMP", "GIF")) as source:
        if getattr(source, "n_frames", 1) != 1 or min(source.size) < 32:
            raise ValueError("Supply a single still at least 32 pixels on each side")
        image = ImageOps.exif_transpose(source).convert("RGBA")
        if image.getchannel("A").getextrema()[1] == 0:
            raise ValueError("The reference is fully transparent")
        background = Image.new("RGB", image.size, "black")
        background.paste(image, mask=image.getchannel("A"))
        return ImageOps.fit(background, tuple(size), Image.Resampling.LANCZOS) if size else background


def frame(video, seconds=0):
    raw = subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-ss", str(seconds), "-i", str(Path(video).resolve()),
        "-map", "0:v:0", "-frames:v", "1", "-c:v", "png", "-f", "image2pipe", "-"])
    if not raw:
        raise ValueError(f"No video frame at {seconds} seconds")
    return still(BytesIO(raw))


def thumbnail(image):
    return np.asarray(image.resize((96, 54), Image.Resampling.BOX), dtype=np.float32)


def compare(reference, candidate):
    """Check coarse composition and colour. This does not recognize identities."""
    error = np.abs(reference - candidate)
    # Look at the worst tile as well as the mean, so a missing small subject
    # on a uniform background cannot pass on background similarity alone.
    worst = error.reshape(3, 18, 4, 24, 3).mean(axis=(1, 3, 4)).max()
    mean = error.mean()
    return dict(mean_rgb_error=round(float(mean), 2), worst_tile=round(float(worst), 2),
                verified=bool(mean <= 38 and worst <= 85))


def validate(reference, video):
    first = frame(video)
    return compare(thumbnail(still(reference, first.size)), thumbnail(first))
