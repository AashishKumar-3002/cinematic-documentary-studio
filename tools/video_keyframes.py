"""Generate a draft locally, or select a sharp, stable frame from an existing shot."""
import json
import math
from fractions import Fraction
from pathlib import Path
import subprocess

import numpy as np

from tools import video_reference as ref


def score(image):
    rgb = ref.thumbnail(image)
    gray = rgb @ np.array([.299, .587, .114])
    detail = sum(np.mean(np.abs(np.diff(gray, axis=i))) for i in (0, 1))
    clipped = ((gray < 4) | (gray > 251)).mean()
    return gray, min(float(detail), 36) + min(float(gray.std()), 60) / 5 - 10 * clipped


def choose(video, at=None):
    """Bound memory and seek count independently of source length."""
    if at is not None:
        if not math.isfinite(at) or at < 0:
            raise ValueError("Use a finite, nonnegative time in seconds")
        return ref.frame(video, at), dict(seconds=at, method="manual")
    meta = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
        "stream=duration,avg_frame_rate:format=duration", "-of", "json", str(Path(video).resolve())]))
    if not meta.get("streams"):
        raise ValueError("Expected a video stream")
    duration = float(meta["streams"][0].get("duration") or meta["format"].get("duration", 0))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Cannot determine duration. Specify --at.")
    fps = meta["streams"][0].get("avg_frame_rate", "0/0")
    interval = 1/float(Fraction(fps)) if fps not in ("0/0", "0/1") else .04
    samples = []
    times = np.linspace(0, max(0, duration * .95 - interval), min(12, max(1, math.ceil(duration * 8))))
    for t in np.unique(times):
        t = round(float(t), 6)
        gray, detail = score(ref.frame(video, t))
        samples.append((t, gray, detail))
    candidates = []
    for i, (t, gray, detail) in enumerate(samples):
        if gray.std() < 3:
            continue
        nearby = [np.abs(gray - samples[j][1]).mean() for j in (i-1, i+1) if 0 <= j < len(samples)]
        change = float(np.mean(nearby)) if nearby else 0
        candidates.append(dict(seconds=t, score=round(detail - .22 * change, 3)))
    if not candidates:
        raise ValueError("No usable keyframe. Check the source for blank frames.")
    winner = max(candidates, key=lambda item: item["score"])
    return ref.frame(video, winner["seconds"]), dict(**winner, method="ranked", candidates=candidates)


def create(folder, *, video=None, at=None, prompt=None, renderer=None, role="cinematic", seed=0):
    if bool(video) == bool(prompt) or (at is not None and not video):
        raise ValueError("Choose a video with optional time, or a prompt")
    folder.mkdir(parents=True, exist_ok=False)
    if prompt:
        if not prompt.strip():
            raise ValueError("Provide a keyframe description")
        video = renderer.draw(folder / "draft", role, prompt, seed=seed)
    image, evidence = choose(video, at)
    path = folder / "reference.png"
    image.save(path)
    evidence.update(source=str(video), reference=path.name, prompt=prompt)
    (folder / "keyframe.json").write_text(json.dumps(evidence, indent=2), encoding="utf8")
    return path
