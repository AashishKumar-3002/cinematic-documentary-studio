"""Owner-only optional providers. No project-supplied executable paths."""
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from .operations import run, find_tool

ROOT = Path(__file__).resolve().parents[2]
SFX = ROOT / ".agents/skills/video-shotcraft/assets/scripts/sfx-source.py"


def local(key, library):
    for ext in ("wav", "flac", "mp3"):
        path = library / f"{key}.{ext}"
        if path.is_file():
            return path, {"provider": "local"}
    return None, {}


def recordings(key, library, online, event):
    cache = library / "freesound" / key
    manifest = cache / "audio-manifest.json"
    existing = json.loads(manifest.read_text(encoding="utf8"))["assets"] if manifest.exists() else []
    if online and len(existing) < 3:
        try:
            result = run(sys.executable, SFX, "search", key.replace("-", " "), "--limit", "6")
            rows = json.loads(result.stdout)["results"]
            ids = [str(r["id"]) for r in rows if r["id"] not in {a["id"] for a in existing}]
            if ids:
                run(sys.executable, SFX, "get", *ids[:3-len(existing)], "--out-dir", cache)
        except (ValueError, OSError, subprocess.SubprocessError, KeyError) as exc:
            event["search_warning"] = str(exc)[-300:]
    if manifest.exists():
        for row in json.loads(manifest.read_text(encoding="utf8"))["assets"]:
            path = cache / Path(row["file"]).name
            if row["license"] == "CC0-1.0" and path.is_file():
                if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
                    raise ValueError(f"Changed Freesound asset for {key}")
                yield path, row


def runtime(provider):
    key = f"RUSHES_{provider.upper()}_PYTHON"
    path = Path(os.getenv(key, ""))
    if not path.is_absolute() or not path.is_file():
        raise ValueError(f"Configure {key} with an absolute interpreter path")
    return path


def generate(provider, folder, video, cue, reference=None):
    python = runtime(provider)
    launcher = [python, "-I", Path(__file__).with_name("offline_audio.py")]
    duration = str(cue.duration)
    description = cue.description or cue.key.replace("-", " ")
    prompt = cue.line or (f"{description}. {cue.movement}. Natural location sound, no speech or music. "
                          + ("Continuous ambience, no abrupt resets or repeated short loops." if cue.kind == "bed"
                             else "Isolated, synchronized foreground sound; no unrelated background."))
    if provider in ("audiogen", "chatterbox"):
        output = folder / "audio.wav"
        job = dict(provider=provider, text=cue.line or prompt, duration=cue.duration,
                   reference=str(reference), output=str(output),
                   root=os.getenv(f"RUSHES_{provider.upper()}_ROOT"))
        subprocess.run([*launcher, Path(__file__).with_name("audio_worker.py")],
                       input=json.dumps(job).encode(), check=True, timeout=1200)
        return output
    key = f"RUSHES_{provider.upper()}_ROOT"
    root = Path(os.getenv(key, ""))
    if not root.is_absolute() or not root.is_dir():
        raise ValueError(f"Configure {key} with an absolute checkout path")
    videos = folder / "videos"
    videos.mkdir()
    clip = videos / "demo.mp4"
    run(find_tool("ffmpeg"), "-v", "error", "-ss", cue.start, "-i", video,
        "-t", duration, "-an", "-c:v", "libx264", clip)
    results = folder / "results" / "audios"
    results.mkdir(parents=True)

    def invoke(script, *args):
        subprocess.run([*launcher, script, *args], cwd=root, check=True, timeout=1200)

    if provider == "mmaudio":
        invoke("demo.py", "--video", clip, "--duration", duration, "--prompt", prompt,
               "--negative_prompt", "music, speech, static, distortion",
               "--skip_video_composite", "--output", results)
        return results / "demo.flac"
    if provider != "thinksound":
        raise ValueError("Unsupported provider")
    table = folder / "cot.csv"
    with table.open("w", encoding="utf8", newline="") as stream:
        csv.writer(stream).writerows([["id", "caption", "caption_cot"], ["demo", prompt, prompt]])
    invoke("extract_latents.py", "--duration_sec", duration, "--root", videos,
           "--tsv_path", table, "--save-dir", results)
    invoke("predict.py", "--duration-sec", duration, "--results-dir", results)
    files = list(results.glob("*_batch_size1/demo.wav"))
    if len(files) != 1:
        raise ValueError("ThinkSound produced no unique demo.wav")
    return files[0]
