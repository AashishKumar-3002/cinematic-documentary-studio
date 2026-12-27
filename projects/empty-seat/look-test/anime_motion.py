"""Render the four-shot anime study with localized character animation."""

from pathlib import Path
import os
import subprocess
import wave

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps


FPS = 24
SIZE = (540, 960)
LENGTHS = (60, 66, 78, 84)
RATE = 48_000
CAPTIONS = (
    "Somebody punched my ticket.",
    "I was the only one left.",
    "Then someone breathed\non the glass.",
)
VOICE_OFFSETS = (0.12, 2.68, 5.46)
Y, X = np.mgrid[0:SIZE[1], 0:SIZE[0]].astype(np.float32)


def local_mask(x, y, rx, ry):
    return np.exp(-0.5 * (((X - x * SIZE[0]) / rx) ** 2 +
                          ((Y - y * SIZE[1]) / ry) ** 2))


HAND = local_mask(0.49, 0.43, 137, 190)
BREATH = local_mask(0.52, 0.76, 180, 155)
EYES = local_mask(0.399, 0.39, 14, 12) + local_mask(0.653, 0.389, 14, 12)
JAW = local_mask(0.531, 0.543, 29, 18)
GHOST = local_mask(0.577, 0.365, 103, 155)
GHOST_MOUTH = local_mask(0.578, 0.483, 21, 13)


def ease(value):
    value = np.clip(value, 0, 1)
    return value * value * (3 - 2 * value)


def draw_ticket_hole(image, x, y):
    angle = np.linspace(0, 2 * np.pi, 17, endpoint=False)
    radius = 10 * (1 + 0.11 * np.sin(5 * angle) + 0.09 * np.cos(7 * angle))
    contour = np.column_stack((x + radius * np.cos(angle), y + radius * np.sin(angle) * 0.92))
    contour = contour.round().astype(np.int32)
    cv2.fillPoly(image, [contour], (36, 33, 30), lineType=cv2.LINE_AA)
    cv2.polylines(image, [contour], True, (149, 113, 73), 1, lineType=cv2.LINE_AA)


def animate(panel, shot, frame, font):
    seconds = frame / FPS
    pose = (frame // 2 * 2) / FPS  # Hold the drawing for two output frames.
    u = frame / (LENGTHS[shot] - 1)
    scale = 1.024 + (0.071, 0.086, 0.051, 0.120)[shot] * u
    dx = (X - SIZE[0] / 2) / scale + SIZE[0] / 2 - (3 if shot == 1 else 1) * u
    dy = (Y - SIZE[1] / 2) / scale + SIZE[1] / 2 + (17 if shot == 3 else 4) * u
    image = panel
    if shot == 0:
        recoil = max(0, pose - 0.75)
        kick = (1 - np.exp(-42 * recoil)) * np.exp(-7 * recoil)
        flex_x = 2.7 * np.sin(pose * 4.5) + 8.5 * kick
        flex_y = -2.7 * np.sin(pose * 5.6) - 19 * kick
        dx += HAND * flex_x
        dy += HAND * flex_y
        if frame >= 18:
            image = panel.copy()
            draw_ticket_hole(image, 327, 324)
    elif shot == 2:
        eye_dart = 11 * (ease((pose - 1.04) / 0.14) - 0.42 * ease((pose - 2.36) / 0.28))
        catch_breath = 8 * ease((pose - 1.33) / 0.22) * (1 - 0.63 * ease((pose - 2.40) / 0.35))
        dx -= EYES * eye_dart
        dy -= JAW * catch_breath + BREATH * (2.6 * np.sin(3.5 * pose))
    elif shot == 3:
        dy -= GHOST_MOUTH * (7.5 * ease((pose - 1.25) / 0.45))
        dx += GHOST * (3 * ease((pose - 1.12) / 0.8))
    image = cv2.remap(image, dx, dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)

    # Passing streetlights move across the bus. The reveal starts behind a moving shadow.
    if shot == 1:
        sweep = np.exp(-((X - (-170 + seconds * 308)) / 105) ** 2)
        color = np.stack((sweep * 15, sweep * 7, sweep * 2), axis=-1)
        image = np.clip(image + color, 0, 255).astype(np.uint8)
    if shot == 3:
        cleared = ease((X - ((SIZE[0] + 105) - seconds * 610) + 100) / 105)
        shade = 1 - 0.92 * np.maximum(GHOST, 0.40) * (1 - cleared)
        image = np.clip(image * shade[..., None], 0, 255).astype(np.uint8)
        if u > 0.93:
            image = (image * max(0, (1 - u) / 0.07)).astype(np.uint8)

    picture = Image.fromarray(image)
    if shot < len(CAPTIONS) and 0.12 <= seconds <= (2.06, 2.15, 2.60)[shot]:
        draw = ImageDraw.Draw(picture)
        draw.multiline_text((SIZE[0] / 2, 795), CAPTIONS[shot], font=font, anchor="mm",
                            align="center", spacing=2, fill=(252, 243, 216), stroke_width=3,
                            stroke_fill=(15, 16, 18))
    return picture.tobytes()


def mix(output):
    t = np.arange(RATE * 12) / RATE
    noise = np.random.default_rng(41).normal(0, 1, t.size)
    rain = 0.014 * np.diff(noise, prepend=0) + 0.043 * np.convolve(noise, np.ones(23) / 23, "same")
    hum = (0.036 * np.sin(2 * np.pi * 54 * t + 1.3 * np.sin(t * 3.2)) +
           0.012 * np.sin(2 * np.pi * 111 * t))
    punch = np.maximum(t - 0.75, 0)
    snap = 0.30 * noise * np.exp(-punch * 85) * (1 - np.exp(-punch * 950))
    snap += 0.22 * np.sin(2 * np.pi * 191 * punch) * np.exp(-punch * 31) * (1 - np.exp(-punch * 650))
    reveal = np.maximum(t - 9.28, 0)
    fog = np.convolve(noise, np.ones(72) / 72, "same")
    exhale = fog * 0.23 * (1 - np.exp(-reveal * 8)) * np.exp(-reveal * 2.7)
    ride = 1 - 0.38 * ease((t - 7.8) / 1.2)
    fade = np.clip(t / 0.08, 0, 1) * np.clip((12 - t) / 0.25, 0, 1)
    left = (ride * (rain + hum) + 0.85 * snap + 0.66 * exhale) * fade
    right = (ride * (np.roll(rain, 17) + hum) + snap + exhale) * fade
    voice = np.zeros_like(t)
    for index, seconds in enumerate(VOICE_OFFSETS, 1):
        source = output / f"line-{index}.wav"
        raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(source),
                                       "-ar", str(RATE), "-ac", "1", "-f", "f32le", "-"])
        samples = np.frombuffer(raw, "<f4")
        peak = np.max(np.abs(samples))
        start = round(seconds * RATE)
        voice[start:start + len(samples)] += samples * (0.38 / max(0.01, peak))
    stereo = (np.column_stack((left + voice, right + voice)).clip(-1, 1) * 32767).astype("<i2")
    with wave.open(str(output / "mix.wav"), "wb") as mix_file:
        mix_file.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        mix_file.writeframes(stereo.tobytes())


def render(output):
    with Image.open(output / "anime-board.png") as board:
        width, height = board.size
        panels = [np.asarray(ImageOps.fit(board.crop((round(width * i / 4) + 3, 2,
                    round(width * (i + 1) / 4) - 3, height - 2)).convert("RGB"),
                    SIZE, Image.Resampling.LANCZOS)) for i in range(4)]
    font_path = os.environ.get("ANIME_CAPTION_FONT", "C:/Windows/Fonts/arialbd.ttf")
    font = ImageFont.truetype(font_path, 29)
    mix(output)
    out = output / "empty-seat-anime-v2.mp4"
    temp = out.with_name("empty-seat-anime-v2-render.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{SIZE[0]}x{SIZE[1]}", "-r", str(FPS), "-i", "-", "-i", str(output / "mix.wav"),
           "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac",
           "-b:a", "160k", "-movflags", "+faststart", str(temp)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
        with encoder.stdin as pipe:
            for shot, panel in enumerate(panels):
                for frame in range(LENGTHS[shot]):
                    pipe.write(animate(panel, shot, frame, font))
        if encoder.wait():
            raise RuntimeError("FFmpeg encode failed")
    temp.replace(out)


if __name__ == "__main__":
    workspace = Path(__file__).resolve().parents[3]
    render(workspace / ".cache" / "empty-seat" / "anime-motion")
