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
import time
from importlib.util import find_spec

from tools.studio_runtime import find_tool
from ..contracts import Render


class Deferred(ValueError):
    pass


class Cancelled(ValueError):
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
    return [sys.executable, "-m", "studio_backend.adapters.media", str(folder)], folder / "generated.mp4", folder / "composition.json"


def video_build(root, folder, spec, inputs):
    workflow = (spec.get("generation") or {}).get("workflow")
    if workflow:
        from .comfy import manifest
        graph, digest = manifest(workflow, spec)
        (folder / "workflow.json").write_text(json.dumps(dict(spec=spec, inputs=inputs, workflow=graph, digest=digest)))
        return [sys.executable, "-m", "studio_backend.adapters.comfy", str(folder)], folder / "generated.mp4", folder / "report.json"
    report = folder / "engine-report"
    role = spec["role"] or ("image-to-video" if inputs else "cinematic")
    args = [str(video_python(root)), "-Es", str(root / "video.py"), "generate", "--role", role,
            "--prompt=" + (spec["prompt"] + ("\nProject continuity: " + spec["context"] if spec.get("context") else "")), "--seed", str(spec["seed"]), "--report-dir", str(report)]
    # Leave part of the overall job timeout for actual inference (including
    # hashing and final verification). Explicit zero retains fail-fast mode.
    wait = spec.get("memory_wait_seconds")
    if wait is None:
        wait = min(600, spec["timeout_seconds"] // 2)
    args.extend(["--wait", str(min(wait, spec["timeout_seconds"] // 2))])
    if spec["frames"] is not None:
        args.extend(["--frames", str(spec["frames"])])
    if spec["bits"] is not None:
        args.extend(["--bits", str(spec["bits"])])
    if generation := spec.get("generation"):
        args.extend(["--quality", generation["quality"]])
        if generation.get("negative_prompt") is not None:
            args.append("--negative-prompt=" + generation["negative_prompt"])
        if generation.get("steps") is not None:
            args.extend(["--steps", str(generation["steps"])])
    if inputs:
        args.extend(["--image", str(folder / inputs[0]["file"])])
    return args, report / "render/generated.mp4", report / "report.json"


def production_python(root):
    return video_python(root) or (Path(sys.executable) if all(find_spec(x) for x in ("numpy", "PIL")) else None)


def production_ready(root):
    ready, message = media_ready(root)
    available = ready and production_python(root) is not None
    return available, "Local production runtime; individual model/vision prerequisites verified by the engine" if available else (
        message if not ready else "Install the existing video runtime or requirements/production.txt")


def voice_ready(root):
    from tools import neural_voice
    ready = neural_voice.qwen_ready() or (neural_voice.runtime().is_file() and any(
        (neural_voice.home()/name/"model.onnx").is_file() for name in neural_voice.CATALOG["voices"]))
    return ready, "Local voice runtime and weights found; hash verified at execution" if ready else (
        "Run video.py voices setup --reviewed-licenses explicitly")


def puppet_ready(root):
    ok, reason = media_ready(root)
    return (True, "Procedural character rig; Pillow available") if ok and find_spec("PIL") else (
        False, "Install FFmpeg and requirements/production.txt")


def lipsync_ready(root):
    ok, reason = puppet_ready(root)
    return ok, "Atlas sync available; neural route requires operator-pinned ONNX and voice runtime" if ok else reason


def native_ready(root):
    from tools.engine_runtime import discover
    tools = discover(root)
    ok = bool(tools["ffmpeg"] and tools["ffprobe"] and (tools["blender"] or (
        tools["bloodshot_launcher"] and tools["blood_compiler"] and (
            os.getenv("STUDIO_BLOODSHOT_ROOT") or os.getenv("STUDIO_TRUST_BLOODSHOT") == "1")) or (
        tools["bloodshot_binary"] and os.getenv("STUDIO_BLOODSHOT_BINARY_SHA256") and os.getenv("STUDIO_BLOODSHOT_SOURCE_SHA256"))))
    return ok, "Local trusted renderer; exact route checked for the imported scene" if ok else "Configure Blender or an explicitly trusted Bloodshot checkout"


def operation_build(root, folder, spec, inputs):
    (folder / "operation.json").write_text(json.dumps({"spec": spec, "inputs": inputs}), encoding="utf8")
    cap = spec["capability"]
    name = {"video.sound": "generated.mp4", "video.audio-direct": "audio-direction/master.mp4",
            "audio.plan": "audio-direction/direction.json", "audio.speech": "voice.wav",
            "video.review": "review.json", "production.plan": "plan.json",
            "character.performance": "generated.mp4", "video.lipsync": "preview.mp4", "video.native": "generated.mp4"}[cap]
    report = folder / ("review.json" if cap == "video.review" else "operation-report.json")
    return [sys.executable, "-m", "studio_backend.adapters.operations", str(folder)], folder / name, report if cap in (
        "video.sound", "video.audio-direct", "audio.plan", "audio.speech", "video.review", "character.performance", "video.lipsync", "video.native") else None


def production_build(root, folder, spec, inputs):
    cap = spec["capability"]
    opt = spec["production"] or {}
    output = folder / "engine-report"
    cmd = [str(production_python(root)), "-Es", str(root / "video.py")]
    if cap == "video.finish" and spec.get("finishing") is not None:
        (folder/"finishing-job.json").write_text(json.dumps(dict(source=inputs[0]["file"],options=spec["finishing"],source_timeline=inputs[0].get("picture_timeline"))),encoding="utf8")
        return [sys.executable,"-m","studio_backend.finishing","_job",str(folder)], output/"master.mp4",output/"finish.json"
    if cap == "video.finish":
        cmd += ["enhance", str(folder / inputs[0]["file"]), "--out", str(output),
                "--upscaler", opt.get("upscaler", "neural"), "--faces", opt.get("faces", "auto")]
        if len(inputs) == 2:
            cmd += ["--reference", str(folder / inputs[1]["file"])]
        return cmd, output / "master.mp4", output / "cinema.json"
    from .operations import build_plan
    expected_plan = build_plan(spec)
    planned = [i for i in inputs if i["kind"] == "report"]
    if planned and json.loads((folder / planned[0]["file"]).read_text(encoding="utf8")) != expected_plan:
        raise ValueError("Production does not match the approved storyboard; submit a revised plan")
    source = folder / "story.txt"
    source.write_text(spec["prompt"], encoding="utf8")
    if cap == "production.episode":
        from tools.story_plan import split_story
        board = json.loads(json.dumps(expected_plan["board"]))
        videos = [i for i in inputs if i["kind"]=="video"]
        clips = dict(zip(opt.get("clip_beats") or range(1,len(videos)+1),[i["file"] for i in videos]))
        images = [i["file"] for i in inputs if i["kind"]=="image"]
        if any(n > expected_plan["shot_count"] for n in clips):
            raise ValueError("Footage beat exceeds the approved episode plan")
        if images and 1 in clips:
            raise ValueError("Choose opening art or opening footage, not both")
        offset = 0
        for chapter in board["chapters"]:
            for scene in chapter["scenes"]:
                count = len(split_story(scene["text"]))
                scene["clips"] = {str(n-offset):file for n,file in clips.items() if offset < n <= offset+count}
                if offset == 0 and images:
                    scene["image"] = images[0]
                scene["audio"] = "auto"
                offset += count
        source = folder/"episode-script.json"
        source.write_text(json.dumps(board,ensure_ascii=False),encoding="utf8")
        cmd += ["longform", str(source), "--out", str(output), "--scene-beats", str(opt.get("scene_beats", 4))]
        expected = output / "episode.json"
        video = None  # edition is resolved from the verified native delivery receipt
    else:
        cmd += ["produce", "--file", str(source), "--out", str(output), "--max-shots", str(opt.get("max_shots", 24)),
                "--faces", opt.get("faces", "auto")]
        if opt.get("audio") == "narrate":
            cmd += ["--narrate"]
        else:
            cmd += ["--audio", opt.get("audio", "auto")]
        videos = [i for i in inputs if i["kind"] == "video"]
        for n, entry in zip(opt.get("clip_beats") or range(1, len(videos)+1), videos):
            cmd += ["--clip", f"{n}={folder / entry['file']}"]
        images = [i for i in inputs if i["kind"] == "image"]
        if images:
            cmd += ["--image", str(folder / images[0]["file"])]
        if spec.get("context"):
            cmd += ["--context="+spec["context"]]
        expected, video = output / "delivery.json", output / "project/finish/master.mp4"
    cmd += ["--quality", opt.get("quality", "production"), "--upscaler", opt.get("upscaler", "auto"),
            "--vision", opt.get("vision", "auto"), "--seed", str(spec["seed"]),
            "--max-renders", str(opt.get("max_renders", 1)), "--wait", "0"]
    if opt.get("studio"):
        cmd += ["--studio", opt["studio"]]
    for flag in ("bits", "frames"):
        if spec[flag] is not None:
            cmd += ["--"+flag, str(spec[flag])]
    if spec.get("resume_from"):
        # Only an internal, validated failed/deferred job can supply a checkpoint path.
        old = folder.parent / spec["resume_from"] / "engine-report"
        checkpoint = old / ("episode.json" if cap == "production.episode" else "job.json")
        if checkpoint.is_file():
            # Native checkpoints refer to staged absolute paths. Keep that checkpoint in
            # place; the new job owns its own log and records its provenance.
            output = old
            cmd = [str(production_python(root)), "-Es", str(root / "video.py"),
                   "longform" if cap == "production.episode" else "produce", "--resume", str(old), "--wait", "0"]
            expected = old / ("episode.json" if cap == "production.episode" else "delivery.json")
            video = None if cap == "production.episode" else old / "project/finish/master.mp4"
    return cmd, video, expected


ADAPTERS = {
    a.id: a for a in [
        Adapter("cut-room", ("video.hold", "video.compose"), media_ready, media_build),
        Adapter("local-video", ("video.generate", "video.animate"), video_ready, video_build),
        Adapter("media-operations", ("video.sound", "video.review", "video.audio-direct", "audio.plan"), media_ready, operation_build),
        Adapter("procedural-rig", ("character.performance",), puppet_ready, operation_build),
        Adapter("local-lipsync", ("video.lipsync",), lipsync_ready, operation_build),
        Adapter("trusted-native", ("video.native",), native_ready, operation_build),
        Adapter("local-voice", ("audio.speech",), voice_ready, operation_build),
        Adapter("story-planner", ("production.plan",), lambda root: (True, "Local story planner"), operation_build),
        Adapter("production", ("production.film", "production.episode", "video.finish"), production_ready, production_build),
    ]
}

DOMAINS = {
    "video.hold": "assembly", "video.compose": "assembly", "video.generate": "visuals", "video.animate": "visuals",
    "video.finish": "finishing", "video.sound": "audio", "video.audio-direct": "audio", "audio.plan": "audio", "video.review": "review", "audio.speech": "audio",
    "production.plan": "direction", "production.film": "production", "production.episode": "production",
    "character.performance": "visuals", "video.lipsync": "audio", "video.native": "visuals",
}


def capability_list(root, domains=None):
    answer = []
    for a in ADAPTERS.values():
        caps = [cap for cap in a.capabilities if domains is None or DOMAINS[cap] in domains]
        if not caps:
            continue
        ready, reason = a.ready(root)
        answer.extend({"id": capability, "executor": a.id, "domain": DOMAINS[capability], "configured": ready,
                       "reason": reason, "local": True, "review": "proposal",
                       **({"visual_continuity": "Canonical managed references; see docs/VISUAL_CONTINUITY_DIRECTOR.md"}
                          if capability in ("video.animate", "video.review") else {})} for capability in caps)
    return {"operations": answer, "schema": "Render", "legacy": [
        {"operation": "web.compositions", "command": "python studio.py motion", "api_connected": False},
        {"operation": "engine.provision", "command": "python video.py auto", "api_connected": False},
    ]}


def validate(spec: Render, kinds):
    cap = spec.capability
    kinds = list(kinds)
    p = spec.production
    visual = spec.visual_continuity
    if visual is not None:
        from .visual_continuity import validate_inputs
        validate_inputs(spec, kinds)
    valid = {
        "video.hold": kinds == ["image"],
        "video.compose": bool(kinds) and all(k == "video" for k in kinds),
        "video.generate": not kinds and bool(spec.prompt) and spec.role != "image-to-video",
        "video.animate": (visual is not None or kinds in (["image"], ["video"])) and bool(spec.prompt) and spec.role in (None, "image-to-video"),
        "video.finish": kinds in (["video"], ["video", "image"]),
        "video.audio-direct": bool(kinds) and kinds[0] == "video" and spec.audio_direction is not None,
        "audio.plan": bool(kinds) and kinds[0] == "video" and spec.audio_direction is not None,
        "video.sound": kinds == ["video"] + ["audio"] * (len(spec.sound.layers) if spec.sound and spec.sound.layers else 1),
        "video.review": kinds == ["video"] or visual is not None,
        "audio.speech": not kinds and bool(spec.prompt) and spec.voice is not None,
        "production.plan": not kinds and bool(spec.prompt),
        "production.film": bool(spec.prompt) and kinds.count("image") <= 1 and kinds.count("report") <= 1 and all(k in ("image", "video", "report") for k in kinds),
        "production.episode": bool(spec.prompt) and kinds.count("image") <= 1 and kinds.count("report") <= 1 and all(k in ("image","video","report") for k in kinds),
        "character.performance": kinds in ([], ["image"], ["audio"], ["image","audio"], ["audio","image"]) and spec.performance is not None,
        "video.lipsync": len(kinds)>=2 and kinds[:2]==["video","audio"] and all(k=="image" for k in kinds[2:]) and spec.lipsync is not None,
        "video.native": kinds in (["scene.blender"], ["scene.bloodshot"]) and spec.native is not None,
    }[cap]
    if cap == "video.finish" and spec.finishing is not None and (kinds != ["video"] or p is not None):
        raise ValueError("Finishing director accepts one video and finishing options, not legacy production options or a reference image")
    if not valid:
        raise ValueError("Inputs or prompt do not match the capability")
    if cap in ("video.audio-direct", "audio.plan"):
        opt = spec.audio_direction
        prior = opt.previous_index
        if prior is not None and (prior >= len(kinds) or kinds[prior] not in ("report", "video")):
            raise ValueError("Previous audio bible must be a managed audio report or directed video")
        supplied = {c.asset_index for c in opt.score.cues if c.asset_index is not None}
        if any(i >= len(kinds) or kinds[i] != "audio" for i in supplied):
            raise ValueError("Audio cue asset_index must reference a managed audio input")
        if supplied | ({prior} if prior is not None else set()) != set(range(1, len(kinds))):
            raise ValueError("Unexpected audio direction inputs")
    if spec.trims and (cap != "video.compose" or len(spec.trims) != len(kinds) or
                       any(len(x) != 2 or not 0 <= x[0] < x[1] for x in spec.trims)):
        raise ValueError("Provide one valid [start,end] frame range per composition input")
    neural = cap in ("video.generate", "video.animate", "production.film", "production.episode", "production.plan")
    if spec.memory_wait_seconds is not None and cap not in ("video.generate", "video.animate"):
        raise ValueError("Memory wait only applies to direct video generation")
    if not neural and (spec.role or spec.frames or spec.bits or spec.seed != 42):
        raise ValueError("Neural generation parameters do not apply to this operation")
    if spec.frames is not None and spec.frames % 8 != 1:
        raise ValueError("Use 8k+1 frames")
    if spec.context and cap not in ("video.generate","video.animate","production.plan","production.film","production.episode"):
        raise ValueError("Creative context does not apply to this operation")
    if spec.role and cap not in ("video.generate", "video.animate"):
        raise ValueError("Only direct video generation accepts a model role")
    if spec.prompt and cap not in ("video.generate", "video.animate", "production.plan", "production.film",
                                  "production.episode", "audio.speech", "video.review"):
        raise ValueError("Prompt does not apply to this operation")
    for name, allowed in (("generation", {"video.generate", "video.animate"}), ("finishing", {"video.finish"}), ("production", {"production.plan", "production.film", "production.episode", "video.finish"}),
                          ("voice", {"audio.speech"}), ("sound", {"video.sound"}), ("audio_direction", {"audio.plan", "video.audio-direct"}), ("review", {"video.review"}),
                          ("performance", {"character.performance"}), ("lipsync", {"video.lipsync"}), ("native", {"video.native"})):
        if getattr(spec, name) is not None and cap not in allowed:
            raise ValueError(f"{name} options do not apply to this operation")
    if cap == "audio.speech":
        if spec.voice.engine == "qwen" and not spec.voice.speaker:
            raise ValueError("Choose an installed Qwen CustomVoice speaker")
        if spec.voice.speaker and spec.voice.engine in ("neural","qwen") and spec.voice.speed != 1:
            raise ValueError("Qwen CustomVoice does not support the aligned-voice speed parameter")
        if spec.voice.engine != "qwen" and not spec.voice.name:
            raise ValueError("Choose a pinned aligned voice as the fallback")
    if cap == "video.lipsync":
        opt = spec.lipsync
        if opt.keys[0].frame != 0 or any(k.frame >= opt.frames for k in opt.keys) or any(
            a.frame >= b.frame for a,b in zip(opt.keys,opt.keys[1:])):
            raise ValueError("Use increasing mouth keyframe indices starting at zero")
        for key in opt.keys:
            l,t,r,b = key.box
            if min(r-l,b-t) < .01:
                raise ValueError("Invalid normalized mouth or face box")
        if opt.atlas_shapes:
            if len(set(opt.atlas_shapes)) != len(opt.atlas_shapes) or len(kinds)-2 != len(opt.atlas_shapes) or (
                    len(opt.shapes) != opt.frames or not set(opt.shapes) <= set(opt.atlas_shapes)):
                raise ValueError("Atlas images and frame shapes must match")
        elif len(kinds) != 2 or opt.shapes:
            raise ValueError("Neural lipsync uses two inputs and no atlas shapes")
    if cap == "video.native":
        if spec.native.width % 2 or spec.native.height % 2:
            raise ValueError("Native video dimensions must be even")
        if (kinds == ["scene.bloodshot"]) != bool(spec.native.film):
            raise ValueError("Bloodshot requires the registered film ID; Blender does not")
    if cap == "video.finish" and p and p.upscaler not in ("neural", "regional", "lanczos"):
        raise ValueError("Finishing requires explicit neural, regional or lanczos upscaler")
    if p and p.clip_beats:
        if cap not in ("production.plan","production.film","production.episode") or len(set(p.clip_beats)) != len(p.clip_beats):
            raise ValueError("Map unique numbered beats")
        if cap != "production.plan" and len(p.clip_beats) != kinds.count("video"):
            raise ValueError("Map one numbered beat per footage input")
    if p and p.quality == "preview" and p.upscaler != "auto" and cap != "video.finish":
        raise ValueError("Preview uses automatic scaling")
    if cap in ("video.generate", "video.animate") and len(spec.prompt) > 8000:
        raise ValueError("Direct generation prompt exceeds 8000 characters")
    if cap in ("production.film", "production.episode") and ((p.format if p else "film") != ("episode" if cap == "production.episode" else "film")):
        raise ValueError("Production format must match the capability")
    if cap == "production.episode" and p and (p.audio != "auto" or p.faces != "auto"):
        raise ValueError("Episode uses its own per-scene audio and face policies")
    return cap


def output_kind(cap):
    return "audio" if cap == "audio.speech" else "report" if cap in ("video.review", "production.plan", "audio.plan") else "video"


def choose(root, spec: Render, kinds):
    cap = validate(spec, kinds)
    if spec.generation and spec.generation.workflow:
        from .comfy import manifest
        manifest(spec.generation.workflow, spec.model_dump())
        if not media_ready(root)[0]:
            raise ValueError("ComfyUI output verification requires FFmpeg")
        return "local-video"
    if cap == "video.finish" and spec.finishing is not None:
        if not media_ready(root)[0]:
            raise ValueError("Finishing requires FFmpeg and FFprobe")
        return "production"
    for a in ADAPTERS.values():
        if cap in a.capabilities:
            ready, reason = a.ready(root)
            if ready:
                return a.id
            raise ValueError(reason)
    raise ValueError("Capability unavailable")

def _digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def engine_reason(report):
    """Surface bounded, structured errors rather than dumping arbitrary logs."""
    if report and report.is_file():
        try:
            data = json.loads(report.read_text(encoding="utf8"))
            reason = data.get("reason") or data.get("defer_reason") or data.get("error")
            if isinstance(reason, str) and reason.strip():
                return " ".join(reason.split())[:480]
        except (ValueError, OSError, TypeError, AttributeError):
            pass
    return None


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
        if spec["capability"] in ("video.audio-direct", "audio.plan") and i == spec["audio_direction"].get("previous_index"):
            recipe = take["recipe"]
            if recipe.get("operation", {}).get("capability") not in ("audio.plan", "video.audio-direct"):
                raise ValueError("Previous take must be an audio director result")
            receipt = recipe.get("receipt", {})
            prior_path = store.directory / receipt.get("report", "")
            if (not prior_path.is_file() or not prior_path.resolve().is_relative_to(store.jobs.resolve())
                    or _digest(prior_path) != receipt.get("report_sha256")):
                raise ValueError("Previous audio bible missing or changed")
            shutil.copyfile(prior_path, folder / "previous-audio.json")
        filename = f"input-{i}{take['extension']}"
        shutil.copyfile(store.blobs / take["blob"], folder / filename)
        entry = {"file": filename, "kind": take["kind"]}
        if take["kind"] == "video" and spec["capability"] in ("video.compose","video.finish","video.sound","video.audio-direct"):
            prior = take["recipe"].get("receipt",{})
            if prior.get("picture_timeline") is not None:
                from ..finishing import timeline
                entry["picture_timeline"] = timeline.verify(prior["picture_timeline"],prior,take["blob"])
        inputs.append(entry)
    reference = None
    binding = None
    if spec["capability"] == "video.animate" and spec.get("visual_continuity"):
        from .visual_continuity import bind
        binding = bind(folder, spec, inputs)
        inputs = [{"file": "continuity-anchor.png", "kind": "image"}]
        # The one actual opening-frame binding is distinct from review-only references.
        desc = "; ".join(f"{r['entity']}: {r['description']}; visible: {r['visible_details']}"
                         for r in spec["visual_continuity"]["references"])
        framing = spec["visual_continuity"].get("framing")
        if framing:
            desc += "\nRequired composition throughout the shot: " + framing
        spec = dict(spec, prompt=spec["prompt"] + "\nPreserve visual continuity: " + desc)
    elif spec["capability"] == "video.animate" and inputs[0]["kind"] == "video":
        from .perception import anchor
        reference = folder / "anchor.png"
        anchor_time = anchor(folder / inputs[0]["file"], reference)
        inputs = [{"file": reference.name, "kind": "image"}]
    command, output, report = adapter.build(root, folder, spec, inputs)
    env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
               PATH=str(root / "tools/bin")+os.pathsep+os.environ.get("PATH", ""))
    with (folder / "engine.log").open("wb") as log:
        options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        process = subprocess.Popen(command, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT, **options)
        deadline = time.monotonic() + spec["timeout_seconds"]
        try:
            while process.poll() is None:
                if store.job(job["project"], job["id"])["state"] == "cancelling":
                    raise Cancelled("Cancelled by operator")
                if time.monotonic() >= deadline:
                    raise ValueError("Job timed out; inspect engine.log")
                try:
                    process.wait(timeout=min(.5, max(.01, deadline-time.monotonic())))
                except subprocess.TimeoutExpired:
                    pass
            code = process.returncode
        except BaseException:
            if process.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], stdout=log, stderr=log, check=False)
                    if process.poll() is None:
                        process.kill()
                else:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                process.wait()
            raise
    if code == 75:
        reason = engine_reason(report)
        raise Deferred(reason or "Runtime deferred generation; inspect engine.log and resume when ready")
    cap = spec["capability"]
    acceptable = (0, 2) if cap in ("production.film", "production.episode", "video.finish") else (0,)
    if code not in acceptable:
        reason = engine_reason(report)
        raise ValueError(f"Engine failed (exit {code}): {reason}" if reason
                         else f"Engine failed (exit {code}); inspect engine.log")
    if report and not report.is_file():
        raise ValueError("Engine did not deliver its required verification receipt; inspect checkpoint and logs")
    detail = json.loads(report.read_text(encoding="utf8")) if report else {}
    if cap == "production.episode":
        delivery = detail.get("delivery")
        if not delivery:
            raise ValueError("Episode not complete; inspect native checkpoint and logs")
        edition = delivery.get("edition", "")
        if not edition or Path(edition).name != edition or edition in (".", ".."):
            raise ValueError("Invalid native episode edition")
        # The native receipt owns the edition location and its file hashes.
        output = report.parent / "edits" / edition / "master.mp4"
        report = output.parent / "cinema.json"
        if not output.is_file() or not report.is_file():
            raise ValueError("Episode delivery missing")
        if delivery.get("files", {}).get("master.mp4") != _digest(output):
            raise ValueError("Episode delivery hash mismatch")
        detail = json.loads(report.read_text(encoding="utf8"))
    if not output or not output.is_file() or not output.resolve().is_relative_to(store.jobs.resolve()):
        raise ValueError("Engine has no completed artifact; inspect retained native checkpoint")
    kind = output_kind(cap)
    quality = detail.get("status", "technical_pass")
    if cap in ("video.generate", "video.animate") and quality != "passed":
        raise ValueError("Video runtime did not pass its verification")
    if cap in ("production.film", "production.episode", "video.finish", "character.performance", "video.lipsync", "video.native", "video.review", "audio.speech", "video.audio-direct", "audio.plan") and quality not in ("technical_pass", "needs_review"):
        raise ValueError("Native delivery is not verified")
    if cap == "production.film" and detail.get("files", {}).get("master.mp4") != _digest(output):
        raise ValueError("Film delivery hash mismatch")
    if cap == "video.finish" and detail.get("sha256") != _digest(output):
        raise ValueError("Finishing delivery hash mismatch")
    if code == 2:
        quality = "needs_review"
    receipt = {"executor": adapter.id, "log": f"jobs/{job['id']}/engine.log",
               "quality": "needs_review" if quality == "needs_review" else "technical_pass",
               "creative_review": "pending"}
    if binding is not None:
        if (detail.get("conditioning") or {}).get("verified") is not True:
            raise ValueError("Engine did not verify opening-frame conditioning")
        receipt["visual_binding"] = dict(binding, conditioning=detail["conditioning"])
        receipt["quality"] = "needs_review"
    if reference is not None:
        from .perception import appearance
        evidence = appearance(reference, output)
        receipt["identity_reference"] = dict(seconds=anchor_time, **evidence)
        if evidence["flagged"]:
            receipt["quality"] = "needs_review"
    if spec.get("resume_from"):
        receipt["resumed_from"] = spec["resume_from"]
    if kind != "report":
        probe = subprocess.run([find_tool("ffprobe"), "-v", "error", "-show_streams", "-of", "json", str(output)],
                               capture_output=True, text=True, timeout=30, check=True)
        streams = json.loads(probe.stdout)["streams"]
        video = next((s for s in streams if s["codec_type"] == "video"), None)
        audio = next((s for s in streams if s["codec_type"] == "audio"), None)
        if kind == "video":
            if not video or not video.get("width") or not video.get("height"):
                raise ValueError("Missing video stream")
            receipt.update(size=[video["width"], video["height"]], fps=video.get("avg_frame_rate"), frames=video.get("nb_frames"))
        elif not audio:
            raise ValueError("Missing audio stream")
        receipt["audio"] = bool(audio)
    if kind == "video":
        from ..finishing import timeline
        picture_clock = detail.get("picture_timeline")
        if cap == "production.film":
            # The delivery manifest binds the native shot report and master.
            cinema_path = output.parent / "cinema.json"
            if detail.get("files",{}).get("cinema.json") != _digest(cinema_path):
                raise ValueError("Film timeline receipt hash mismatch")
            cinema = json.loads(cinema_path.read_text(encoding="utf8"))
            picture_clock = timeline.record(receipt["frames"], receipt["fps"],
                timeline.rows_cuts(cinema["shots"],int(receipt["frames"])), _digest(output))
        elif cap == "production.episode":
            if delivery.get("files",{}).get("cinema.json") != _digest(report):
                raise ValueError("Episode timeline receipt hash mismatch")
            picture_clock = timeline.record(receipt["frames"], receipt["fps"],
                timeline.rows_cuts(detail["scenes"],int(receipt["frames"])), _digest(output))
        elif cap in ("video.sound","video.audio-direct") and inputs[0].get("picture_timeline") is not None:
            from ..finishing import media as finishing_media
            source_clock = inputs[0]["picture_timeline"]
            if finishing_media.video_hash(folder / inputs[0]["file"]) != finishing_media.video_hash(output):
                raise ValueError("Audio-only operation changed picture packets; cannot carry its edit timeline")
            picture_clock = dict(source_clock,sha256=_digest(output))
        if picture_clock is not None:
            receipt["picture_timeline"] = timeline.verify(picture_clock,receipt,_digest(output))
    if report and report.is_file():
        receipt.update({k: detail[k] for k in ("workflow", "model", "backend", "hardware", "render_seconds", "continuity",
                        "events", "semantic", "sharpness", "native_mix_requested", "native_mix_applied", "native_unverified", "unresolved", "mix_review", "visual_continuity", "generation_profile", "upscaler", "interpolator", "audio_mode", "generated_frames", "held_frames", "faces", "metrics", "cuts", "cut_evidence", "cut_held_frames", "max_window_frames", "scaling", "source_sha256", "voice", "route", "limitations", "model_sha256", "renderer_sha256") if k in detail})
        receipt["report"] = report.relative_to(store.directory).as_posix()
        receipt["report_sha256"] = _digest(report)
        if detail.get("model"):
            selected = next((r for r in detail.get("recommendations", []) if r.get("model") == detail["model"]), None)
            if selected:
                receipt["model_revision"] = selected.get("revision")
        generation = output.parent / "generation.json"
        if generation.is_file():
            receipt["generation_receipt"] = generation.relative_to(store.directory).as_posix()
            receipt["generation_sha256"] = _digest(generation)
            generated = json.loads(generation.read_text(encoding="utf8"))
            if "model" in generated:
                receipt["model_identity"] = generated["model"]
    return {"kind": kind, "blob": store.save_blob(output), "extension": output.suffix, "receipt": receipt}
