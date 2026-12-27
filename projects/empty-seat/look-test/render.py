"""Edit original storyboard art into a short vertical horror look test."""

import math
from pathlib import Path
import random
import subprocess
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageOps


FPS = 24
SIZE = (540, 960)
SHOT_LENGTHS = (44, 51, 85)
SAMPLE_RATE = 48_000


def load_panels(board):
    with Image.open(board) as picture:
        picture = picture.convert("RGB")
        width, height = picture.size
        panels = [picture.crop((round(i * width / 3) + 2, 0,
                                round((i + 1) * width / 3) - 2, height))
                  for i in range(3)]
    return [ImageOps.fit(panel, SIZE, Image.Resampling.LANCZOS) for panel in panels]


def rain_field():
    rng = random.Random(239)
    return [(rng.uniform(0, 540), rng.uniform(0, 360),
             rng.uniform(36, 115), rng.uniform(4, 15), rng.randint(8, 47))
            for _ in range(170)]


def compose(panel, shot, frame_index, frame_count, drops):
    progress = frame_index / (frame_count - 1)
    time = frame_index / FPS
    width, height = SIZE
    scale = 1.015 + (0.041, 0.080, 0.092)[shot] * (1 - (1 - progress) ** 2)
    rect_width, rect_height = width / scale, height / scale
    drift_x = (width - rect_width) * (0.43 + 0.10 * math.sin(progress * math.pi))
    drift_y = (height - rect_height) * (0.45, 0.48, 0.30)[shot]
    image = panel.transform(SIZE, Image.Transform.EXTENT,
                            (drift_x, drift_y, drift_x + rect_width, drift_y + rect_height),
                            Image.Resampling.BICUBIC)
    if shot != 1:
        overlay = Image.new("RGBA", SIZE)
        draw = ImageDraw.Draw(overlay)
        for x, start, speed, length, opacity in drops:
            if shot == 0 and x < width * 0.59:
                continue
            y = 80 + (start + time * speed) % 360
            edge = min(1, (y - 80) / 35, (440 - y) / 60)
            draw.line((x, y, x - 0.15 * length, y + length),
                      fill=(146, 183, 211, round(opacity * edge)), width=1)
        image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    if shot == 2:
        # Begin with a brief light drop on the reveal cut, then let the eyes resolve.
        brightness = 1 - 0.31 * math.exp(-time * 9)
        if progress > 0.9:
            brightness *= (1 - progress) / 0.1
        image = ImageEnhance.Brightness(image).enhance(brightness)
    return image


def make_foley(destination):
    duration = sum(SHOT_LENGTHS) / FPS
    t = np.arange(round(duration * SAMPLE_RATE), dtype=np.float64) / SAMPLE_RATE
    rng = np.random.default_rng(17)
    noise = rng.normal(0, 1, t.size)
    rain = np.diff(noise, prepend=noise[0]) * 0.015
    rain += np.convolve(noise, np.ones(24) / 24, mode="same") * 0.032
    engine = 0.027 * np.sin(2 * np.pi * 56 * t + 1.1 * np.sin(2 * np.pi * 0.51 * t))
    engine += 0.013 * np.sin(2 * np.pi * 112 * t + 0.8 * np.sin(2 * np.pi * 0.41 * t))

    # A brief off-screen seat creak pulls attention toward the window.
    creak_time = np.maximum(0, t - 1.66)
    creak_envelope = (1 - np.exp(-82 * creak_time)) * np.exp(-7 * creak_time)
    creak_phase = 2 * np.pi * (291 * creak_time - 92 * creak_time**2)
    creak = 0.12 * creak_envelope * (np.sin(creak_phase) + 0.28 * np.sin(2.1 * creak_phase))
    creak += 0.065 * creak_envelope * np.convolve(noise, np.ones(12) / 12, mode="same")

    reveal_time = np.maximum(0, t - sum(SHOT_LENGTHS[:2]) / FPS)
    impact = 0.11 * (1 - np.exp(-130 * reveal_time)) * np.exp(-11 * reveal_time)
    impact *= np.sin(2 * np.pi * (57 * reveal_time - 13 * reveal_time**2))
    fade = np.clip(t / 0.07, 0, 1) * np.clip((duration - t) / 0.28, 0, 1)
    left = (rain + engine + 0.52 * creak + impact) * fade
    right = (np.roll(rain, 21) + engine + creak + impact) * fade
    stereo = ((1.8 * np.column_stack((left, right))).clip(-1, 1) * 32767).astype("<i2")
    with wave.open(str(destination), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(stereo.tobytes())


def render(output):
    panels = load_panels(output / "storyboard.png")
    drops = rain_field()
    make_foley(output / "foley.wav")
    movie = output / "empty-seat-look-test.mp4"
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{SIZE[0]}x{SIZE[1]}", "-r", str(FPS), "-i", "-",
           "-i", str(output / "foley.wav"), "-c:v", "libx264", "-crf", "17",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags",
           "+faststart", str(movie)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
        with encoder.stdin as pipe:
            for shot, (panel, length) in enumerate(zip(panels, SHOT_LENGTHS)):
                for index in range(length):
                    frame = compose(panel, shot, index, length, drops)
                    pipe.write(frame.tobytes())
        if encoder.wait():
            raise RuntimeError("FFmpeg look-test encoding failed")


if __name__ == "__main__":
    workspace = Path(__file__).resolve().parents[3]
    render(workspace / ".cache" / "empty-seat" / "look-test")
