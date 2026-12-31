"""Native Metal worker. Model packs are data, never the source of a command."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

from tools import local_cut, ltx_resources, video_registry

RUNTIME = "2c99f859348cb2d0bc21427979a71823a63a7604"
HOME = Path(__file__).resolve().parents[1] / ".venv-ltx-mlx"


def executable():
    explicit = os.environ.get("STUDIO_MLX_BINARY")
    if explicit:
        path = Path(explicit).expanduser().absolute()
        return str(path) if path.is_file() and os.access(path, os.X_OK) else None
    return shutil.which(str(HOME / "bin/ltx-2-mlx")) or shutil.which("ltx-2-mlx")


def setup():
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise ValueError("Native MLX requires Apple Silicon")
    subprocess.run([sys.executable, "-I", "-m", "venv", str(HOME)], check=True)
    source = "git+https://github.com/dgrauet/ltx-2-mlx.git@" + RUNTIME + "#subdirectory=packages/"
    subprocess.run([str(HOME / "bin/python"), "-I", "-m", "pip", "--isolated", "install",
                    source + "ltx-core-mlx", source + "ltx-pipelines-mlx"], check=True)
    subprocess.run([str(HOME / "bin/ltx-2-mlx"), "generate", "--help"], check=True)


REQUIRED = {"transformer-distilled.safetensors", "connector.safetensors", "text_encoder.safetensors",
            "audio_vae.safetensors", "vocoder.safetensors", "tokenizer.json", "tokenizer_config.json",
            "vae_decoder_av.safetensors", "vae_decoder_conv.safetensors", "split_model.json",
            "embedded_config.json", "quantize_config.json", "LICENSE",
            "vae_encoder_av.safetensors", "vae_encoder_conv.safetensors",
            "spatial_upscaler_x2_v1_0.safetensors", "text_encoder_config.json"}


def launcher_identity(data):
    # pip's Python console scripts contain the private venv's absolute path.
    # Normalize only the Python interpreter shebang; hash all script code and
    # the locked runtime revision. Non-Python launchers remain byte-exact.
    first, sep, rest = data.partition(b"\n")
    if sep and re.fullmatch(rb"#!/(?:[^\n ]+/)*python(?:[0-9]+(?:\.[0-9]+)*)?", first):
        return b"#!<venv>/" + first.rsplit(b"/", 1)[-1] + b"\n" + rest
    return data


def inspect_pack(directory, model, digest):
    if not model or model["adapter"] != "mlx-native":
        raise ValueError("Register the native pack in the video catalogue")
    source = json.loads((directory / "studio-source.json").read_text(encoding="utf8"))
    if (source["repo"] != model["repo"] or source["adapter"] != model["adapter"]
            or source["revisions"].get(model["repo"]) != model["revision"]):
        raise ValueError("Unexpected MLX pack source")
    required = REQUIRED.copy()
    base_files = source.get("base_files", {})
    required.update(base_files)
    extras = set(model.get("full_only", []))
    present = set()
    total = 0
    sha = hashlib.sha256()
    for p in sorted(directory.iterdir()):
        if (video_registry.linked(p) or not p.is_file() or not p.stat().st_size or
                (p.name != "LICENSE" and p.suffix not in (".json", ".safetensors", ".model", ".jinja"))):
            raise ValueError("Unexpected MLX component: " + p.name)
        if p.name in base_files and p.stat().st_size != base_files[p.name]:
            raise ValueError("Unexpected component size: " + p.name)
        if p.name in extras:
            expected = source.get("optional_files", {}).get(p.name)
            if expected and p.stat().st_size != expected:
                raise ValueError("Unexpected optional component size: " + p.name)
            present.add(p.name)
        required.discard(p.name)
        total += p.stat().st_size
        # A staged upgrade never changes the distilled runtime's inputs.
        # Preserve the old digest algorithm for packs installed before package selection.
        if digest and not (source.get("base_files") and p.name in extras):
            sha.update(json.dumps([p.name, p.stat().st_size]).encode())
            with p.open("rb") as stream:
                for chunk in iter(lambda: stream.read(4 << 20), b""):
                    sha.update(chunk)
    if required:
        raise ValueError("Incomplete native MLX pack: " + ", ".join(sorted(required)))
    if digest:
        cli = executable()
        if not cli:
            raise ValueError("Run video.py setup --engine mlx")
        launcher = Path(cli).read_bytes()
        legacy = sha.copy()
        legacy.update(launcher)
        legacy.update(RUNTIME.encode())
        managed = Path(cli).absolute() == (HOME / "bin/ltx-2-mlx").absolute()
        sha.update(launcher_identity(launcher) if managed else launcher)
        sha.update(RUNTIME.encode())
    package = "full" if present == extras else "distilled"
    return dict(name=model["id"], package=package, backend="mlx-native", bytes=total, revisions=source["revisions"],
                sha256=sha.hexdigest() if digest else None,
                legacy_sha256=legacy.hexdigest() if digest else None, license=str(directory / "LICENSE"))


def guard(model, mem):
    fit = ltx_resources.capacity(mem, model["devices"]["mps"][0])
    return dict(profile="mlx-stream", preview_size=[512, 320],
                **ltx_resources.readiness("mps", mem, fit, model["headroom_mib"]))


def check_audio(path, fps, count):
    """Require meaningful decoded sound and matching timing, including at benchmark time."""
    import numpy as np
    local_cut.verify(path, fps, count, moving=True, sound=True)
    stream = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=start_time,duration", "-of", "json", str(path)]))["streams"][0]
    if abs(float(stream.get("start_time", 0))) > max(.05, 1 / float(fps)):
        raise ValueError("Audio start is out of alignment")
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0",
                                   "-ac", "1", "-ar", "8000", "-f", "f32le", "-"])
    samples = np.frombuffer(raw, dtype="<f4")
    if not samples.size or not np.isfinite(samples).all() or np.max(np.abs(samples)) < 1e-4:
        raise ValueError("Missing or silent benchmark audio")
    return dict(verified=True, duration=float(stream["duration"]), peak=float(np.max(np.abs(samples))))


def render(directory, model, take, folder, work, size, count, fps):
    cli = executable()
    if not cli or platform.system() != "Darwin" or platform.machine() != "arm64":
        raise ValueError("Run video.py setup --engine mlx on Apple Silicon")
    if (take.get("device", "auto") not in ("auto", "mps") or take.get("int8") or take.get("negative")
            or "guide" in take or take.get("steps", model["steps"]) != model["steps"]):
        raise ValueError("Native distilled MLX supports text or frame anchors and its own step schedule")
    if count % 8 != 1 or any(n % 64 for n in size) or fps.denominator != 1:
        raise ValueError("Use 8k+1 frames, integral fps and multiples of 64 for native MLX")
    ltx_resources.wait_for_memory(lambda: guard(model, ltx_resources.snapshot("mps")))
    target = (work / "generated.mp4").absolute()
    args = [cli, "generate", "--model", str(directory.resolve()), "--distilled", "--low-ram",
            "--prompt", take["prompt"], "-H", str(size[1]), "-W", str(size[0]), "-f", str(count),
            "--frame-rate", str(int(fps)), "--seed", str(take.get("seed", 0)), "-o", str(target)]
    anchors = [(0, take.get("first"), 1.0), (count-1, take.get("last"), 1.0)]
    if "hold_frame" in take:
        anchors.append((take["hold_frame"], take["first"], 1.0))
    anchors.extend((k["frame"], k["image"], k["strength"]) for k in take.get("keyframes", []))
    for index, image, strength in sorted(anchors):
        if image:
            args.extend(["--image", str(local_cut.inside(folder, image).resolve()), str(index), str(strength)])
    env = {k:v for k,v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "HF_TOKEN")}
    env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    subprocess.run(args, env=env, cwd=work, check=True, timeout=7200)
    local_cut.verify(target, fps, count, moving=True)
    return target
