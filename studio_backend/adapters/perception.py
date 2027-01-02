"""Bounded offline motion and appearance estimates shared by sound and animation."""
import subprocess

import numpy as np

from tools.studio_runtime import find_tool

FPS = 12


def frames(path):
    raw = subprocess.check_output([
        find_tool("ffmpeg"), "-nostdin", "-v", "error", "-i", str(path),
        "-vf", f"fps={FPS},scale=96:54", "-frames:v", str(60 * FPS),
        "-pix_fmt", "rgb24", "-f", "rawvideo", "-"
    ], timeout=90)
    samples = np.frombuffer(raw, np.uint8).reshape(-1, 54, 96, 3)
    if len(samples) < 2:
        raise ValueError("Need at least two video samples")
    return samples


def motion(samples):
    delta = np.abs(np.diff(samples.astype(np.int16), axis=0)).mean(axis=3)
    # Suppress compression noise and whole-frame illumination changes.
    return np.maximum(delta - np.median(delta, axis=(1, 2))[:, None, None] - 6, 0)


def anchor(source, target):
    samples = frames(source)
    # Prefer a detailed frame near the middle, avoiding transitions.
    edges = np.abs(np.diff(samples.astype(float), axis=2)).mean(axis=(1, 2, 3))
    margin = len(samples) // 4
    index = margin + int(edges[margin:len(samples)-margin].argmax())
    subprocess.run([find_tool("ffmpeg"), "-nostdin", "-v", "error", "-i", str(source),
                    "-vf", f"fps={FPS},select=eq(n\\,{index})", "-frames:v", "1",
                    "-update", "1", str(target)], check=True, timeout=90)
    if not target.is_file():
        raise ValueError("Reference frame unavailable")
    return index / FPS


def appearance(reference, output):
    from PIL import Image
    with Image.open(reference) as image:
        ref = np.asarray(image.convert("RGB").resize((96, 54)))
    samples = frames(output)
    # Match the most active patch over a spatial search grid. A colour match
    # cannot establish a person's identity, especially with similar costumes.
    activity = motion(samples).mean(axis=0)
    windows = [(y, x) for y in range(0, 37, 6) for x in range(0, 73, 6)]
    def patch(frame, pos):
        y, x = pos
        return frame[y:y+18, x:x+24]
    pos = max(windows, key=lambda p: patch(activity, p).mean()) if activity.any() else (18, 36)
    def signature(frame, p):
        rgb = patch(frame, p).astype(int) // 32
        return np.bincount((rgb @ [64, 8, 1]).ravel(), minlength=512) / (18 * 24)
    expected = signature(ref, pos)
    scores = [max(float(np.minimum(expected, signature(frame, p)).sum()) for p in windows)
              for frame in samples[np.linspace(0, len(samples)-1, min(len(samples), 7), dtype=int)]]
    return dict(method="active-patch-colour-v1", region_xy=list(reversed(pos)), scores=scores,
                flagged=bool(scores[0] < .4 or np.median(scores[1:]) < .24),
                limitation="Appearance drift heuristic only. Review identity and framing manually.")
