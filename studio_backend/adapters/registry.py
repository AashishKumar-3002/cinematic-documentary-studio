"""Explicit capability registry; existing engines continue to choose their own models."""
from __future__ import annotations

import json
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import signal

from tools.studio_runtime import find_tool
from ..contracts import Render


class Deferred(ValueError):
    pass


class Adapter:
    def __init__(self, id, capabilities, ready, build):
        self.id = id
        self.capabilities = capabilities
        self.ready = ready
        self.build = build


def media_ready(root):
    # Cut room uses PATH; the worker adds tools/bin to PATH.
    available = all(find_tool(name, False) for name in ("ffmpeg", "ffprobe"))
    return available, "FFmpeg and FFprobe found" if available else "Install FFmpeg and FFprobe"


def video_python(root):
    versions = dict.fromkeys((f"{sys.version_info.major}.{sys.version_info.minor}", "3.12", "3.11"))
    for version in versions:
        python = root / f".venv-ltx-{version}" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if python.is_file():
            return python
    return None


def video_ready(root):
    available = video_python(root) is not None and (root / "tools/runtime/ltx_ready.py").is_file()
    return available, ("Local video environment found; role pin and memory checked at execution"
                       if available else "Set up and benchmark the local video runtime with video.py auto")


def media_build(root, folder, spec, inputs):
    (folder / "media.json").write_text(json.dumps({"inputs": inputs, "trims": spec["trims"]}), encoding="utf8")
    return [sys.executable, "-m", "studio_backend.adapters.media", str(folder)], folder / "generated.mp4", None


def video_build(root, folder, spec, inputs):
    report = folder / "engine-report"
    role = spec["role"] or ("image-to-video" if inputs else "cinematic")
    args = [str(video_python(root)), "-Es", str(root / "video.py"), "generate", "--role", role,
            "--prompt=" + spec["prompt"], "--seed", str(spec["seed"]), "--report-dir", str(report)]
    if spec["frames"] is not None:
        args.extend(["--frames", str(spec["frames"])])
    if spec["bits"] is not None:
        args.extend(["--bits", str(spec["bits"])])
    if inputs:
        args.extend(["--image", str(folder / inputs[0]["file"])])
    return args, report / "render/generated.mp4", report / "report.json"


ADAPTERS = {
    a.id: a for a in [
        Adapter("cut-room", ("video.hold", "video.compose"), media_ready, media_build),
        Adapter("local-video", ("video.generate", "video.animate"), video_ready, video_build),
    ]
}


def capability_list(root):
    answer = []
    for a in ADAPTERS.values():
        ready, reason = a.ready(root)
        answer.extend({"id": capability, "executor": a.id, "configured": ready, "reason": reason,
                       "local": True, "review": "proposal"} for capability in a.capabilities)
    # Expose other existing engines as legacy references, not callable capabilities.
    return {"operations": answer, "legacy": [
        {"operation": "model.catalog", "command": "python video.py catalog", "api_connected": False},
        {"operation": "engine.discovery", "command": "python studio.py engines", "api_connected": False},
        {"operation": "film.production", "command": "python video.py produce", "api_connected": False},
        {"operation": "longform.production", "command": "python video.py longform", "api_connected": False},
        {"operation": "character.performance", "command": "python studio.py motion", "api_connected": False},
    ]}


def choose(root, spec: Render, kinds):
    cap = spec.capability
    if cap == "video.hold":
        valid = kinds == ["image"]
    elif cap == "video.compose":
        valid = bool(kinds) and all(k == "video" for k in kinds)
    elif cap == "video.generate":
        valid = not kinds and bool(spec.prompt) and spec.role != "image-to-video"
    else:
        valid = kinds == ["image"] and bool(spec.prompt) and spec.role in (None, "image-to-video")
    if not valid:
        raise ValueError("Inputs or prompt do not match the capability")
    if spec.trims and (cap != "video.compose" or len(spec.trims) != len(kinds) or
                       any(len(x) != 2 or not 0 <= x[0] < x[1] for x in spec.trims)):
        raise ValueError("Provide one valid [start,end] frame range per composition input")
    if cap in ("video.hold", "video.compose"):
        if spec.prompt or spec.role or spec.frames or spec.bits or spec.seed != 42:
            raise ValueError("Neural generation parameters do not apply to deterministic conform")
    elif spec.frames is not None and spec.frames % 8 != 1:
        raise ValueError("Use 8k+1 frames")
    for a in ADAPTERS.values():
        if cap in a.capabilities:
            ready, reason = a.ready(root)
            if ready:
                return a.id
            raise ValueError(reason)
    raise ValueError("Capability unavailable")


def execute(root, store, job):
    spec = job["spec"]
    adapter = ADAPTERS[spec["executor"]]
    folder = store.jobs / job["id"]
    folder.mkdir(exist_ok=False)
    inputs = []
    for i, ref in enumerate(spec["inputs"]):
        take = store.take(job["project"], ref["take"])
        if not store.valid_blob(take["blob"]):
            raise ValueError("Input blob missing or corrupt")
        filename = f"input-{i}{take['extension']}"
        shutil.copyfile(store.blobs / take["blob"], folder / filename)
        inputs.append({"file": filename, "kind": take["kind"]})
    command, output, report = adapter.build(root, folder, spec, inputs)
    env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
               PATH=str(root / "tools/bin")+os.pathsep+os.environ.get("PATH", ""))
    # No shell, arbitrary user flags, model download or remote provider.
    with (folder / "engine.log").open("wb") as log:
        options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        process = subprocess.Popen(command, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT, **options)
        try:
            code = process.wait(timeout=spec["timeout_seconds"])
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            if os.name == "nt":
                # Best-effort native process-tree cleanup.
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], stdout=log, stderr=log, check=False)
                if process.poll() is None:
                    process.kill()
            else:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            process.wait()
            raise ValueError("Job interrupted or timed out; inspect engine.log")
    if code == 75:
        raise Deferred("Runtime deferred generation; inspect engine.log and submit when ready")
    if code != 0 or not output.is_file():
        raise ValueError(f"Engine failed (exit {code}); inspect engine.log")
    # Probe generated output, not just process exit.
    probe = subprocess.run([find_tool("ffprobe"), "-v", "error", "-show_streams", "-of", "json", str(output)],
                           capture_output=True, text=True, timeout=30, check=True)
    streams = json.loads(probe.stdout)["streams"]
    video = next((s for s in streams if s["codec_type"] == "video"), None)
    if not video or not video.get("width") or not video.get("height"):
        raise ValueError("Missing video stream")
    receipt = {"executor": adapter.id, "size": [video["width"], video["height"]],
               "fps": video.get("avg_frame_rate"), "frames": video.get("nb_frames"),
               "audio": any(s["codec_type"] == "audio" for s in streams),
               "log": f"jobs/{job['id']}/engine.log", "quality": "technical only"}
    if report:
        detail = json.loads(report.read_text(encoding="utf8"))
        if detail.get("status") != "passed":
            raise ValueError("Video runtime did not pass its verification")
        receipt.update({k:detail[k] for k in ("model", "backend", "hardware", "render_seconds", "continuity") if k in detail})
        receipt["report"] = f"jobs/{job['id']}/engine-report/report.json"
        receipt["report_sha256"] = hashlib.sha256(report.read_bytes()).hexdigest()
        if detail.get("model"):
            selected = next((r for r in detail.get("recommendations", []) if r.get("model") == detail["model"]), None)
            if selected:
                receipt["model_revision"] = selected.get("revision")
        generation = output.parent / "generation.json"
        if generation.is_file():
            receipt["generation_receipt"] = f"jobs/{job['id']}/engine-report/render/generation.json"
            receipt["generation_sha256"] = hashlib.sha256(generation.read_bytes()).hexdigest()
            generated = json.loads(generation.read_text(encoding="utf8"))
            if "model" in generated:
                receipt["model_identity"] = generated["model"]
    return {"kind": "video", "blob": store.save_blob(output), "extension": ".mp4", "receipt": receipt}
