"""Local voice backends and frame-aligned mouth cues. Never install or fetch a model."""
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import wave

import numpy as np

from tools import local_cut, performance
from tools.director import check, filled
from tools.studio_runtime import find_tool

RATE = 48000
FPS = 24
STEP = RATE // FPS
# Pitch and tempo multipliers for synthetic voices. Recordings retain their performance.
DELIVERY = {"neutral": (1, 1), "happy": (1.06, 1.04), "surprised": (1.1, 1.06),
            "angry": (1.03, 1.13), "worried": (1.04, .95), "tired": (.93, .88),
            "focused": (.98, .98)}
AUDIO = {".wav", ".flac", ".mp3", ".ogg", ".m4a", ".aif", ".aiff", ".opus"}


def asset(root, value, extensions=AUDIO):
    check(filled(value), "Provide a relative local asset path")
    path = local_cut.inside(root.resolve(), value)
    check(path.is_file() and path.suffix.lower() in extensions, f"Missing or unsupported asset {value}")
    return path


def number(value, low, high):
    check(type(value) in (int, float) and low <= value <= high, f"Expected {low} to {high}")
    return value


def run(args, folder, text=None, env=None):
    result = subprocess.run(args, input=text.encode("utf8") if text else b"", cwd=folder,
                            env=env, capture_output=True, timeout=180)
    check(result.returncode == 0, result.stderr.decode(errors="replace")[-500:] or "Voice tool failed")
    return result.stdout


@lru_cache(maxsize=1)
def flite_available():
    return b" flite " in local_cut.run("ffmpeg", "-filters")


def backend(voice):
    name = voice.get("engine", "auto")
    if name == "auto":
        if sys.platform == "darwin" and shutil.which("say"):
            return "say"
        if os.name == "nt" and shutil.which("powershell.exe"):
            return "sapi"
        if flite_available():
            return "flite"
        if shutil.which("espeak-ng"):
            return "espeak-ng"
        raise ValueError("No local voice. Use a recording, local Piper model or install eSpeak NG.")
    check(name in ("say", "sapi", "flite", "piper", "espeak-ng"), "Unknown speech engine")
    return name


# User input travels in environment values and UTF-8 files, never in program text.
SAPI = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    if ($env:STUDIO_SPEAKER) { $voice.SelectVoice($env:STUDIO_SPEAKER) }
    $voice.SetOutputToWaveFile([IO.Path]::GetFullPath('voice.wav'))
    $voice.Speak([IO.File]::ReadAllText([IO.Path]::GetFullPath('line.txt')))
} finally { $voice.Dispose() }
"""


def speak(folder, root, voice, text):
    engine = backend(voice)
    name = voice.get("name")
    check(name is None or (filled(name) and not name.startswith("-")), "Invalid local voice name")
    (folder/"line.txt").write_text(text, encoding="utf8")
    out = folder/"voice.wav"
    selector = ["-v", name] if name else []
    if engine == "say":
        out = folder/"voice.aiff"
        run(["say", *selector, "-o", out, "-f", "line.txt"], folder)
    elif engine == "sapi":
        run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SAPI], folder,
            env=dict(os.environ, STUDIO_SPEAKER=name or ""))
    elif engine == "espeak-ng":
        run(["espeak-ng", *selector, "-w", out, "-f", "line.txt"], folder)
    elif engine == "flite":
        name = name or "slt"
        check(re.fullmatch("[a-zA-Z0-9_]+", name) and flite_available(), "Check FFmpeg Flite and voice name")
        run([find_tool("ffmpeg"), "-nostdin", "-v", "error", "-f", "lavfi", "-i",
             f"flite=textfile=line.txt:voice={name}", out], folder)
    else:
        from tools import video_local
        model = asset(root, name, {".onnx"}) if name else video_local.CACHE/"voices"/(video_local.VOICE+".onnx")
        check(model.is_file() and Path(str(model)+".json").is_file(), "Piper requires local ONNX and ONNX.json files")
        python = video_local.py("python")
        command = [python, "-m", "piper"] if python.is_file() else ["piper"]
        run([*command, "-m", model, "-f", out], folder, text+"\n")
    return engine, out


def pcm(path, filters="anull"):
    return local_cut.run("ffmpeg", "-nostdin", "-protocol_whitelist", "file", "-i", path,
                         "-map", "0:a:0", "-af", filters, "-ar", str(RATE), "-ac", "1", "-f", "s16le", "-")


def write_wav(path, data, channels=1):
    with wave.open(str(path), "wb") as writer:
        writer.setparams((channels, 2, RATE, 0, "NONE", ""))
        writer.writeframes(data)


def estimate(samples):
    """Approximate mouth opening from energy and high-frequency content at each frame."""
    frames = np.pad(samples, (0, -len(samples) % STEP)).reshape(-1, STEP).astype(np.float32)
    energy = np.sqrt(np.mean(frames**2, axis=1))
    level = energy / max(1., float(np.percentile(energy[energy > 0], 90)))
    hiss = np.abs(np.diff(frames, axis=1)).mean(axis=1) / np.maximum(energy, 1.)
    # Similar loudness can mask vowel changes. Use low-band energy to narrow
    # rounded shapes instead of leaving the jaw fully open through whole words.
    power = np.abs(np.fft.rfft(frames*np.hanning(STEP)))**2
    low = power[:,12:24].sum(axis=1) / np.maximum(power[:,12:100].sum(axis=1), 1.)
    return ["X" if v < .055 else "G" if h > .42 else "B" if v < .25 else
            "F" if f > .9 else "E" if f > .62 else "C" if v < .9 else "D"
            for v, h, f in zip(level, hiss, low)]


def aligned_cues(alignment, total):
    """Map Piper IPA to rig visemes, on the final post-processed audio clock."""
    phones = alignment["phones"]
    check(phones and alignment["samples"] > 0 and phones[-1][2] == alignment["samples"],
          "Incomplete neural alignment")
    cues = []
    previous = 0
    for i,(phone, first, last) in enumerate(phones):
        check(first == previous < last, "Discontinuous phoneme timing")
        previous = last
        if phone in ("ˈ","ˌ") and i+1 < len(phones):
            phone = phones[i+1][0]
        if phone == "ː" and cues:
            value = cues[-1]["value"]
        else:
            value = next((v for group,v in (("^$_ .,:;?!","X"),("bmp","A"),("fv","G"),
                         ("uʊw","F"),("oɔɒ","E"),("aɑæʌ","D"),("iɪɛeəɐɜɚ","C"),("l","H"))
                         if phone in group),"B")
        cues.append(dict(start=first*total/alignment["samples"],end=last*total/alignment["samples"],value=value))
    return dict(mouthCues=cues)


def prepare(root, voice, line, target, sync):
    """Return the exact performance used by both the audio mixer and rig."""
    text = line.get("text")
    emotion = line.get("emotion", "neutral")
    check(filled(text) and "\x00" not in text and emotion in DELIVERY, "Check speech text and emotion")
    speed = number(voice.get("speed", 1), .75, 1.3)
    pitch = number(voice.get("pitch", 1), .8, 1.2)
    from tools import neural_voice
    alignment = None
    with TemporaryDirectory(dir=target.parent) as tmp:
        folder = Path(tmp).resolve()
        if "recording" in line:
            engine = "recording"
            data = pcm(asset(root, line["recording"]))
        elif voice.get("engine") in neural_voice.ENGINES:
            engine = voice["engine"]
            p, t = DELIVERY[emotion]
            aligned = engine == neural_voice.PIPER
            alignment = neural_voice.synthesize(folder,voice,line,speed*t if aligned else 1)
            shift = pitch*(p if aligned else 1)
            tempo = (1 if aligned else speed)/shift
            filters = "anull" if tempo == shift == 1 else (
                f"aresample={RATE},asetrate={round(RATE*shift)},aresample={RATE},atempo={tempo:.6f}")
            data = pcm(folder/"voice.wav",filters)
        else:
            engine, sound = speak(folder, root, voice, text)
            p, t = DELIVERY[emotion]
            shift = p * pitch
            data = pcm(sound, filters=f"aresample={RATE},asetrate={round(RATE*shift)},"
                       f"aresample={RATE},atempo={t*speed/shift:.6f}")
        samples = np.frombuffer(data, dtype="<i2")
        check(len(samples) and np.max(np.abs(samples.astype(np.int32))) > 164, "Empty or silent dialogue")
        write_wav(target, data)
        count = (len(samples)+STEP-1)//STEP
        if "cues" in line:
            cues = json.loads(asset(root, line["cues"], {".json"}).read_text(encoding="utf8"))
            method = "provided"
        elif sync in ("auto","phonemes") and alignment and alignment["phones"]:
            cues = aligned_cues(alignment,len(samples)/RATE)
            method = "phonemes"
            target.with_suffix(".phones.json").write_text(json.dumps(
                dict(**alignment, final_samples=len(samples), final_rate=RATE, **cues)),encoding="utf8")
        elif sync == "phonemes":
            raise ValueError("Phoneme mode needs an aligned Piper voice or supplied cues")
        elif sync == "rhubarb" or (sync == "auto" and shutil.which("rhubarb")):
            cues = json.loads(run(["rhubarb", "-f", "json", "-r", "phonetic", target.resolve()], folder))
            method = "rhubarb"
        else:
            return engine, "estimated", estimate(samples)
        shapes = performance.visemes(cues, count, FPS)
        check(cues["mouthCues"][-1]["end"] <= (count+1)/FPS, "Mouth cues extend past the line")
        check(any(k not in ("X", "A") for k in shapes), "No mouth movement in dialogue cues")
        return engine, method, shapes
