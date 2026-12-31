"""Offline procedural effects with shot-local motion cues. No model downloads."""
import re
import wave

import numpy as np

from studio_backend.contracts import SoundLayer, SpatialOptions
from .perception import FPS, frames, motion

RATE = 48000
CUES = {
    "rain": r"rain(?:fall|ing|y)?|drizzle|downpour",
    "wind": r"wind(?:y)?|breeze|gusts?",
    "rail": r"trains?|trams?|locomotives?|railway wheels",
    "footsteps": r"footsteps?|walk(?:s|ing)?|run(?:s|ning)?|jog(?:s|ging)?",
    "door": r"doors? (?:slides?|opens?|closes?|hiss|opening|closing)|pneumatic",
    "impact": r"impact|slams?|knocks?|hits?|thud",
}


def trajectory(activity, text):
    def side(block):
        weights = block.mean(axis=(0, 1))
        if weights.sum() < 1:
            return 0.0, 0.0
        pan = np.average(np.linspace(-1, 1, len(weights)), weights=weights)
        return float(pan), float((block > 0).mean())
    n = max(1, len(activity)//3)
    left, a = side(activity[:n])
    right, b = side(activity[-n:])
    start, end = 1., 1.
    if re.search(r"approach|towards? (?:the )?camera|closer", text):
        start = 4.
    elif re.search(r"reced|depart|moves? away|shrinking", text):
        end = 4.
    elif min(a, b) > .005:
        end = float(np.clip(np.sqrt(a/b), 1, 3))
        start = float(np.clip(np.sqrt(b/a), 1, 3))
    return SpatialOptions(pan_start=left, pan_end=right, distance_start_m=start, distance_end_m=end)


def peaks(activity, kind):
    strength = activity.mean(axis=(1, 2))
    chosen = []
    for index in strength.argsort()[::-1]:
        if strength[index] <= .02:
            break
        if all(abs(index - other) >= 4 for other in chosen):
            chosen.append(int(index))
            if kind != "footsteps":
                break
    return sorted((i + 1)/FPS for i in chosen)


def synth(path, kind, duration, times, seed):
    rng = np.random.default_rng(seed)
    t = np.arange(round(duration * RATE)) / RATE
    noise = rng.standard_normal(len(t))
    def low(width):
        return np.convolve(noise, np.ones(width)/np.sqrt(width), mode="same")
    if kind == "rain":
        signal = .03 * (noise + low(6))
    elif kind == "wind":
        signal = .075 * low(180) * (.7 + .3*np.sin(t*3))
    elif kind == "rail":
        pulse = np.exp(-35*(t % .39)) + .65*np.exp(-45*((t+.1) % .39))
        signal = .09*low(240) + .045*np.sin(2*np.pi*61*t) + .16*pulse*low(36)
    else:
        signal = np.zeros_like(t)
        for when in times:
            start = min(round(when*RATE), max(0, len(t)-RATE//8))
            local = t[:min(len(t)-start, RATE//2)]
            sl = slice(start, start+len(local))
            if kind == "door":
                sound = .14 * noise[sl] * np.exp(-local*7)
            else:
                freq = 95 if kind == "footsteps" else 155
                sound = (.42*np.sin(2*np.pi*freq*local)+.16*noise[sl])*np.exp(-local*24)
            signal[sl] += sound * np.minimum(1, local*500)
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", ""))
        wav.writeframes((np.clip(signal, -1, 1)*32767).astype("<i2").tobytes())


def design(folder, source, duration, prompts):
    if duration > 60 or duration / len(prompts) < .35:
        raise ValueError("Automatic Foley supports 0.35s minimum per beat and up to 60s total")
    samples = frames(source)
    span = duration / len(prompts)
    layers, tracks, events = [], [], []
    for i, prompt in enumerate(prompts):
        text = prompt.lower()
        activity = motion(samples[round(i*span*FPS):round((i+1)*span*FPS)])
        if not len(activity):
            raise ValueError("Missing video samples for Foley beat")
        for kind, pattern in CUES.items():
            if not re.search(r"\b(?:"+pattern+r")\b", text):
                continue
            transient = kind in ("door", "impact", "footsteps")
            times = peaks(activity, kind) if transient else []
            if transient and not times:
                events.append(dict(beat=i+1, kind=kind, skipped="no motion"))
                continue
            track = folder / f"cue-{i}-{kind}.wav"
            synth(track, kind, span, times, i)
            tracks.append(track)
            layer = SoundLayer(label=f"{kind}-{i+1}", start=i*span, duration=span,
                               fade=min(.06, span/5), spatial=None if kind in ("rain", "wind")
                               else trajectory(activity, text))
            layers.append(layer)
            events.append(dict(beat=i+1, kind=kind, offsets=times, layer=layer.model_dump()))
    if not tracks:
        raise ValueError("No supported audible cues with sufficient evidence")
    return layers, tracks, events
