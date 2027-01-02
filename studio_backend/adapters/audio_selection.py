"""Select a timed recording or an optional model for one non-dialogue cue."""
import json
import os
from pathlib import Path
import re
import subprocess

import numpy as np

from . import audio_sources as sources
from .operations import run, find_tool, probe
from ..resources import AUDIO_PROVIDERS, ExecutionPolicy

FAILURES = (ValueError, OSError, subprocess.SubprocessError, KeyError)
def admitted(name):
    """Use the same capacity and live-pressure rules as video workers."""
    from tools import ltx_resources as memory

    python = sources.runtime(name)
    code = (
        "import torch,json; "
        "cuda=torch.cuda.is_available(); "
        "free,total=torch.cuda.mem_get_info() if cuda else (0,0); "
        "print(json.dumps({'cuda':cuda,'cuda_free_mib':free//1048576,"
        "'cuda_total_mib':total//1048576,'mps':torch.backends.mps.is_available()}))"
    )

    def hardware():
        return json.loads(run(python, "-I", "-c", code, timeout=30).stdout)

    detected = hardware()
    floor = AUDIO_PROVIDERS[name]["cuda_free_mib"]
    if detected["cuda"]:
        device = "cuda"
    elif name == "mmaudio" and detected["mps"]:
        device = "mps"
    elif name == "chatterbox":
        device = "cpu"
    else:
        raise ValueError(f"{name} requires a supported accelerator; use recordings")

    def assess():
        # The backend environment need not have torch. Query CUDA through
        # the isolated provider, then combine it with a host memory snapshot.
        mem = memory.snapshot("cpu")
        if device == "cuda":
            gpu = hardware()
            if not gpu["cuda"]:
                raise ValueError("CUDA became unavailable")
            mem.update(cuda_free_mib=gpu["cuda_free_mib"], cuda_total_mib=gpu["cuda_total_mib"])
            fit = memory.capacity(mem, 0, floor)
            need = 0
        else:
            need = max(floor, 8192)
            fit = memory.capacity(mem, need)
        live = memory.readiness(device, mem, fit, need)
        free = mem["cuda_free_mib"] if device == "cuda" else live["budget_mib"]
        return dict(**mem, **live, device=device, free_mib=free, estimated=True)

    return memory.wait_for_memory(assess)


def pcm(path, duration, start=0, rate=8000):
    raw = run(find_tool("ffmpeg"), "-v", "error", "-ss", start, "-i", path,
              "-t", duration, "-map", "0:a:0", "-ar", rate, "-ac", 1,
              "-f", "f32le", "-").stdout
    return np.frombuffer(raw, "<f4")


def levels(samples):
    if not samples.size or not np.isfinite(samples).all():
        raise ValueError("Invalid audio samples")
    peak = float(np.max(np.abs(samples)))
    if peak <= .001:
        raise ValueError("Silent audio")
    return peak, float(np.sqrt(np.mean(samples**2)))


def windows(samples, cue):
    """Score overlapping 50 ms RMS envelopes, including rising/falling sources."""
    levels(samples)
    blocks = samples[:len(samples)//400*400].reshape(-1, 400)
    envelope = np.sqrt(np.mean(blocks**2, axis=1))
    width = min(len(envelope), max(1, round(cue.duration*20)))
    if not width or (cue.kind == "effect" and width < cue.duration*16):
        return []
    pos = cue.position
    delta = (pos.distance_end_m - pos.distance_start_m) if pos and pos.distance_end_m else 0
    text = (cue.key + " " + cue.movement).lower()
    rising = delta < 0 or bool(re.search("approach|closer", text))
    falling = delta > 0 or bool(re.search("depart|reced|away", text))
    choices = []
    stride = max(1, width//12)
    for i in sorted({*range(0, len(envelope)-width+1, stride), len(envelope)-width}):
        part = envelope[i:i+width]
        top = float(part.max())
        if top < .0005:
            continue
        n = max(1, width//3)
        slope = float(part[-n:].mean()-part[:n].mean())/top
        fullness = float(part.mean())/top
        shape = slope if rising else -slope if falling else fullness if cue.kind == "bed" else 0
        if cue.kind == "effect" and not (rising or falling):
            active = np.flatnonzero(part > .25*top)
            shape = 1 - abs(float(active[0])/width - .08) - .3*fullness
        score = shape + .3*top/float(envelope.max())
        choices.append((score, i/20))
    result = []
    for score, start in sorted(choices, key=lambda x: -x[0]):
        if all(abs(t-start) >= cue.duration/2 for _, t in result):
            result.append((score, start))
        if len(result) == 3:
            break
    return result


def semantic(cue, entries):
    """Compare actual waveforms to cue and distractor labels with local CLAP."""
    folder = Path(os.environ.get("RUSHES_CLAP_ROOT", ""))
    if not folder.is_absolute() or not folder.is_dir():
        raise ValueError("Set RUSHES_CLAP_ROOT to a local Transformers CLAP snapshot")
    labels = [(cue.description or cue.key.replace("-", " ")) + " " + cue.movement,
              "unrelated background noise", "people speaking", "music", "silence"]
    job = dict(model=str(folder), labels=labels, files=[str(p) for p in entries])
    result = subprocess.run([sources.runtime("clap"), "-I", Path(__file__).with_name("clap_worker.py")],
                            input=json.dumps(job).encode(), capture_output=True, check=True, timeout=300)
    scores = json.loads(result.stdout)
    if len(scores) != len(entries) or not np.isfinite(scores).all():
        raise ValueError("Invalid CLAP result")
    return scores


def excerpt(folder, path, start, duration, name):
    clip = folder / f"{name}.wav"
    run(find_tool("ffmpeg"), "-v", "error", "-ss", start, "-i", path,
        "-t", duration, "-map", "0:a:0", "-ar", 48000, "-ac", 2, clip)
    return clip


def verify_length(path, cue, require_full):
    if require_full and float(probe(path)["format"]["duration"]) + .04 < cue.duration:
        raise ValueError("Continuous scene bed is shorter than requested")


def choose(folder, video, cue, library, online, policy, event, allow_meta, clap, *, require_full=False):
    attempts = event["attempts"] = []
    available = ["mmaudio", "thinksound"] + (["audiogen"] if allow_meta else []) + ["recordings"]
    if cue.kind == "bed" or policy.resource_mode == "balanced":
        available.remove("recordings")
        available.insert(0, "recordings")
    names = policy.candidates(available, lightweight=("recordings",))
    # A named local recording is an owner-supplied asset, unless explicitly overridden.
    path, credit = sources.local(cue.key, library)
    if path and (policy.mode == "auto" or policy.provider == "recordings"):
        try:
            verify_length(path, cue, require_full)
            levels(pcm(path, cue.duration))
            event.update(decision="local", credit=credit)
            return path
        except FAILURES as exc:
            attempts.append(dict(provider="local", skipped=str(exc)))
    for name in names:
        if name == "recordings":
            # Check existing recordings now. Network download is a separate final fallback.
            path = recorded(folder, cue, library, False, event, clap, require_full=require_full)
            if path:
                return path
            continue
        attempt = {"provider": name}
        attempts.append(attempt)
        try:
            if name == "audiogen" and not allow_meta:
                raise ValueError("AudioGen requires explicit noncommercial opt-in")
            attempt["admission"] = admitted(name)
            work = folder / name
            work.mkdir()
            path = sources.generate(name, work, video, cue)
            verify_length(path, cue, require_full)
            if float(probe(path)["format"]["duration"]) < cue.duration*.9:
                raise ValueError("Generated sound too short")
            levels(pcm(path, cue.duration))
            if clap:
                clip = excerpt(work, path, 0, cue.duration, "check")
                attempt["margin"] = semantic(cue, [clip])[0]
                if attempt["margin"] <= 0:
                    raise ValueError("Generated cue scored below a distractor")
            event["decision"] = name
            return path
        except FAILURES as exc:
            attempt["skipped"] = str(exc)[-300:]
    if "recordings" in names and online:
        path = recorded(folder, cue, library, True, event, clap, require_full=require_full)
        if path:
            return path
    if event.get("decision") != "unconfirmed-recording":
        event["decision"] = "missing-recording" if "recordings" in names else "resource-required"
    if policy.mode == "strict":
        event["strict_failed"] = True
    return None


def recorded(folder, cue, library, online, event, clap, *, require_full=False):
    attempts = event["attempts"]
    path, credit = sources.local(cue.key, library)
    if path:
        try:
            verify_length(path, cue, require_full)
            levels(pcm(path, cue.duration))
            event.update(decision="local", credit=credit)
            return path
        except FAILURES:
            pass
    candidates = []
    for path, row in sources.recordings(cue.key, library, online, event):
        try:
            verify_length(path, cue, require_full)
            spans = windows(pcm(path, 600), cue)
        except FAILURES as exc:
            attempts.append(dict(id=row["id"], skipped=str(exc)))
            continue
        words = set(cue.key.split("-"))
        title = row["title"].lower()
        relevance = len(words.intersection(re.findall("[a-z]+", title)))/len(words)
        for score, offset in spans:
            if require_full and offset + cue.duration > float(probe(path)["format"]["duration"]) + .04:
                continue
            candidates.append((score + .25*relevance, offset, path, row))
    if not candidates:
        event["decision"] = "missing-recording"
        return None
    clips = [excerpt(folder, p, t, cue.duration, f"candidate-{int(online)}-{i}")
             for i, (_, t, p, _) in enumerate(candidates)]
    margins = semantic(cue, clips) if clap else [0.] * len(clips)
    ranking = event["candidates"] = [
        dict(id=row["id"], start=t, score=float(s)+m, margin=m if clap else None)
        for (s, t, _, row), m in zip(candidates, margins)]
    valid = [i for i, m in enumerate(margins) if not clap or m > 0]
    if not valid:
        event["decision"] = "unconfirmed-recording"
        return None
    best = max(valid, key=lambda i: ranking[i]["score"])
    _, start, _, row = candidates[best]
    event.update(decision="freesound", source_start=start, credit=row)
    return clips[best]
