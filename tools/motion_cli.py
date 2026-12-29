"""Local motion experiments. These commands never record final-cut approval."""

import json
import math
import os
import sys
import shutil
import tempfile
from fractions import Fraction
from pathlib import Path

from tools import character_motion, local_cut, shot_engines
from tools.director import check, rate

DEMO = Path(__file__).resolve().parent / "character-demo"


def register(subs):
    parser = subs.add_parser("motion", help="Render character proofs or prepare motion inputs")
    actions = parser.add_subparsers(dest="task", required=True)
    for task in ("preview", "bake", "check"):
        command = actions.add_parser(task)
        if task == "preview":
            command.add_argument(
                "--inbetweens",
                type=int,
                choices=(2, 4, 8),
                help="Render every Nth pose and generate the intervening frames",
            )
        command.add_argument("--skins", type=Path)
        command.add_argument("--speaker")
        command.add_argument("--cues", type=Path)
        command.add_argument("--audio", type=Path)
        command.add_argument("--scene", type=Path, default=DEMO / "pass.json")
        command.add_argument("--cast", type=Path, default=DEMO / "cast.json")
        command.add_argument("--count", type=int, default=144)
        command.add_argument("--fps", default="24")
        if task != "check":
            command.add_argument("--output", type=Path, required=True)
    for task in ("prepare", "split", "track", "face", "sync", "bind"):
        command = actions.add_parser(task)
        command.add_argument("source", type=Path)
        command.add_argument("--output", type=Path, required=True)
        if task in ("prepare", "split", "track", "face"):
            command.add_argument("--model", type=Path, required=task in ("track", "face"))
            command.add_argument("--actor", default="Lead")
        if task == "track":
            command.add_argument("--world", action="store_true", help="Keep depth for Blender retargeting")
        if task == "prepare":
            command.add_argument("--classes", type=Path)
            command.add_argument("--repair", type=Path)
            command.add_argument("--joints", type=Path)
        if task == "bind":
            command.add_argument("--scene", type=Path)
            command.add_argument("--actor", default="Lead")
            command.add_argument("--count", type=int, default=144)
        if task in ("track", "face", "bind"):
            command.add_argument("--fps", default="24")
    install = actions.add_parser("install-ltx", help="Download an explicitly selected model revision")
    install.add_argument("name")
    install.add_argument("repo")
    install.add_argument("--revision", required=True)
    install.add_argument("--license-file", default="LICENSE")
    actions.add_parser("models", help="Inspect local LTX model bundles")
    generate = actions.add_parser("generate", help="Run an offline LTX job")
    generate.add_argument("job", type=Path)
    generate.add_argument("--output", type=Path, required=True, help="New output directory")
    visual = actions.add_parser("review", help="Inspect visual continuity and compare a local reference")
    visual.add_argument("source", type=Path)
    visual.add_argument("--output", type=Path, required=True, help="New folder for JSON and HTML evidence")
    visual.add_argument("--style", choices=("anime", "natural", "documentary", "commercial"), default="natural")
    visual.add_argument("--reference", type=Path)
    visual.add_argument("--aligned", action="store_true", help="Reference is the same edit and framing")
    visual.add_argument("--cut", action="append", type=int, default=[], help="First frame of a new shot")
    for region in ("face", "background"):
        visual.add_argument("--" + region, type=float, nargs=4, metavar=("X", "Y", "W", "H"))
    visual.add_argument("--pose-model", type=Path)
    visual.add_argument("--subjects", action="store_true", help="Run bundled MediaPipe Solutions detectors")
    visual.add_argument("--locked-camera", action="store_true", help="Enable foot slide hints with --subjects")
    visual.add_argument("--vision", action="store_true")
    visual.add_argument("--intent", default="")
    pair = actions.add_parser("compare", help="Make a silent left/right motion comparison")
    pair.add_argument("source", type=Path)
    pair.add_argument("candidate", type=Path)
    pair.add_argument("--output", type=Path, required=True)
    smooth = actions.add_parser("smooth", help="Preserve video duration and protect holds and cuts")
    smooth.add_argument("source", type=Path)
    smooth.add_argument("--output", type=Path, required=True)
    smooth.add_argument("--engine", choices=("auto", "flow", "cpu", "gpu"), default="auto")
    smooth.add_argument("--fps", default="auto")
    smooth.add_argument("--fresh", action="store_true")
    smooth.add_argument("--style", choices=("anime", "natural"), default="natural")
    bridge = actions.add_parser("bridge", help="Generate a video between two or more local keyframes")
    bridge.add_argument("keys", nargs="+", type=Path)
    bridge.add_argument("--factor", type=int, choices=(2, 4, 8, 16))
    bridge.add_argument("--fps", default=None)
    bridge.add_argument("--source-fps", help="Frame rate of uniformly spaced key exposures")
    bridge.add_argument("--style", choices=("anime", "natural"), default="natural")
    bridge.add_argument("--engine", choices=("auto", "cpu", "gpu", "flow"), default="auto")
    bridge.add_argument("--weights", choices=("rife-v4.6", "rife-anime", "rife"), default="rife-v4.6")
    bridge.add_argument("--fresh", action="store_true")
    bridge.add_argument("--output", type=Path, required=True)
    tween = actions.add_parser("inbetween", help="Generate one midpoint from two local drawings via RIFE")
    tween.add_argument("--cpu", action="store_true")
    tween.add_argument("first", type=Path)
    tween.add_argument("last", type=Path)
    tween.add_argument("--output", type=Path, required=True)
    for task in ("capture", "interpolate", "animate"):
        command = actions.add_parser(task)
        command.add_argument("source", type=Path)
        command.add_argument("--output", type=Path, required=True)
        if task == "capture":
            command.add_argument("--shoulder", required=True, nargs=2, type=float)
            command.add_argument("--scale", type=float, default=1)
            command.add_argument("--face", type=int, choices=[-1, 1], default=1)
            command.add_argument("--fps", default="24")
        elif task == "interpolate":
            command.add_argument("--fps", default="48")
        else:
            command.add_argument("--model", type=Path, required=True)
            command.add_argument("--seed", type=int, default=1)
            command.add_argument("--draft", action="store_true", help="Use 512x320 and 12 inference steps")
            command.add_argument(
                "--int8", action="store_true", help="Experimental CPU dynamic quantization of Linear layers"
            )


def capture(args, temp):
    """Retarget one bright green marker relative to a fixed shoulder in source pixels."""
    from PIL import Image

    check(math.isfinite(args.scale) and args.scale > 0, "Scale must be positive.")
    local_cut.run(
        "ffmpeg",
        "-protocol_whitelist",
        "file",
        "-i",
        args.source,
        "-vf",
        f"fps={rate(args.fps)}",
        "-start_number",
        "0",
        temp / "%08d.png",
    )
    keys = []
    for i, path in enumerate(sorted(temp.glob("*.png"))):
        with Image.open(path) as im:
            small = im.convert("RGB")
            small.thumbnail((480, 480))
            sx, sy = im.width / small.width, im.height / small.height
            rgb = small.tobytes()
            x = y = count = 0
            for k in range(0, len(rgb), 3):
                if rgb[k + 1] > 150 and rgb[k + 1] > max(rgb[k], rgb[k + 2]) + 65:
                    x += (k // 3) % small.width + 0.5
                    y += (k // 3) // small.width + 0.5
                    count += 1
            check(count >= 3, f"Marker lost at frame {i}.")
            dx = args.face * (x * sx / count - args.shoulder[0]) / args.scale
            dy = (y * sy / count - args.shoulder[1]) / args.scale
            check(
                3 <= math.hypot(dx, dy) <= 163, f"Outside arm reach at frame {i}. Check shoulder and scale."
            )
            keys.append([i, round(dx, 3), round(dy, 3)])
    check(keys, "No frames decoded.")
    return {"hand": keys}


def animate(args, temp, target):
    """Optional image-to-video inference from local safetensors only."""
    check(args.model.is_dir(), "Supply a local Stable Video Diffusion model directory.")
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TRANSFORMERS_OFFLINE="1")
    try:
        import torch
        from diffusers import StableVideoDiffusionPipeline
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise ValueError(
            "Optional inference requires torch, diffusers, transformers, accelerate and Pillow."
        ) from exc
    device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    if args.int8:
        device = "cpu"
    pipe = StableVideoDiffusionPipeline.from_pretrained(
        str(args.model.resolve()),
        local_files_only=True,
        use_safetensors=True,
        torch_dtype=torch.float16 if device == "cuda" else torch.float32,
    )
    if args.int8:
        try:
            torch.ao.quantization.quantize_dynamic(
                pipe.unet, {torch.nn.Linear}, dtype=torch.qint8, inplace=True
            )
        except (AttributeError, RuntimeError) as exc:
            raise ValueError("This PyTorch build cannot quantize the U-Net. Retry without --int8.") from exc
    if device == "cuda":
        pipe.enable_model_cpu_offload()
    else:
        pipe.to(device)
    pipe.unet.enable_forward_chunking()
    width, height = (512, 320) if args.draft else (1024, 576)
    with Image.open(args.source) as src:
        image = ImageOps.fit(src.convert("RGB"), (width, height))
    frames = pipe(
        image,
        width=width,
        height=height,
        num_inference_steps=12 if args.draft else 25,
        num_frames=14,
        fps=7,
        decode_chunk_size=1,
        generator=torch.Generator(device="cpu").manual_seed(args.seed),
    ).frames[0]
    for i, frame in enumerate(frames):
        frame.save(temp / f"{i:08}.png")
    local_cut.run(
        "ffmpeg", "-framerate", "7", "-i", temp / "%08d.png", "-pix_fmt", "yuv420p", "-c:v", "libx264", target
    )
    local_cut.verify(target, Fraction(7), 14, True)


def execute(root, args):
    if args.task == "install-ltx":
        from tools.local_video_ai import install
        return install(args.name, args.repo, args.revision, args.license_file)
    if args.task in ("models", "generate"):
        from tools import local_video_ai

        return local_video_ai.inventory() if args.task == "models" else local_video_ai.standalone(args.job, args.output)
    if args.task == "review":
        from tools.visual_review import review

        return review(args)
    if args.task in ("check", "preview", "bake"):
        folder = args.scene.resolve().parent
        check(args.cast.resolve().is_relative_to(folder), "Keep cast and scene in the same project folder.")
        take = dict(
            route="puppet",
            need="performance",
            src=args.scene.name,
            cast=args.cast.resolve().relative_to(folder).as_posix(),
        )
        if args.skins:
            check(args.task != "bake", "Skins are for 2D renders.")
            parent = args.skins.resolve().parent
            check(parent.is_relative_to(folder), "Keep skins in the scene folder.")
            manifest = json.loads(args.skins.read_text(encoding="utf8"))
            check(
                isinstance(manifest, dict)
                and all(
                    isinstance(parts, dict) and all(isinstance(v, str) for v in parts.values())
                    for parts in manifest.values()
                ),
                "Invalid skin manifest.",
            )
            take["skins"] = {
                name: {
                    part: local_cut.inside(parent, path).relative_to(folder).as_posix()
                    for part, path in parts.items()
                }
                for name, parts in manifest.items()
            }
            local_cut.sources({"id": "preview", "take": take})
        check(bool(args.speaker) == bool(args.cues), "Pair --speaker with --cues.")
        if args.cues:
            check(
                args.speaker and args.cues.resolve().is_relative_to(folder),
                "Provide --speaker and keep cues beside the scene.",
            )
            take["speech"] = {args.speaker: args.cues.resolve().relative_to(folder).as_posix()}
        check(not args.audio or args.task == "preview", "Audio mixing is available in preview.")
        check(not args.cues or args.task != "bake", "Speech shapes are supported by 2D rendering.")
        fps = rate(args.fps)
        check(args.count > 0, "Choose a positive frame count.")
        if args.task == "check":
            frames, cast = character_motion.load_take(folder, take, args.count, fps)
            return dict(frames=len(frames), actors=list(frames[0]["actors"]), props=list(frames[0]["props"]))
    report = {}
    output = args.output.resolve()
    ext = {"capture": ".json", "bake": ".blend", "inbetween": ".png"}.get(args.task, ".mp4")
    ext = {
        "prepare": "",
        "split": "",
        "track": ".json",
        "face": ".json",
        "sync": ".json",
        "bind": ".blend",
    }.get(args.task, ext)
    check(output.suffix.lower() == ext and not output.exists(), f"Choose a fresh {ext} output.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        temp = Path(tmp)
        target = temp / ("result" + ext)
        if args.task in ("prepare", "split", "track", "face", "sync", "bind"):
            from tools import pose_capture

            check(args.source.is_file(), "Input file missing.")
            if args.task == "prepare":
                from tools.prepare_actor import prepare

                target.mkdir()
                prepare(args, target)
            elif args.task == "split":
                target.mkdir()
                pose_capture.split(args.source, args.model, target, args.actor)
            elif args.task in ("track", "face"):
                capture_fn = pose_capture.track if args.task == "track" else pose_capture.face_track
                options = {"world": True} if getattr(args, "world", False) else {}
                scene = capture_fn(args.source, args.model, rate(args.fps), args.actor, **options)
                count = scene["actors"][args.actor]["pelvis" if args.task == "track" else "mouth"][-1][0] + 1
                print(f"Use --count {count} for this scene.", file=sys.stderr)
                character_motion.solve(scene, {args.actor: {}}, count)
                target.write_text(json.dumps(scene, indent=2), encoding="utf8")
            elif args.task == "sync":
                from tools.performance import visemes

                binary = shutil.which("rhubarb")
                check(binary, "Install Rhubarb Lip Sync on PATH.")
                shot_engines.invoke(
                    [binary, "-r", "phonetic", "-f", "json", "-o", target, args.source.resolve()], temp
                )
                data = json.loads(target.read_text(encoding="utf8"))
                visemes(data, 1, 24)
                target.write_text(json.dumps({"mouthCues": data["mouthCues"]}, indent=2), encoding="utf8")
            else:
                check(args.source.suffix.lower() == ".glb", "Use a static GLB.")
                blender = shot_engines.registry(root)["tools"]["blender"]
                check(blender, "Install Blender.")
                extra = []
                if args.scene:
                    from tools.director import read

                    scene = read(args.scene)
                    check(args.count > 0 and args.actor in scene["actors"], "Check actor and frame count.")
                    poses = character_motion.solve(scene, {name: {} for name in scene["actors"]}, args.count)
                    world = scene["actors"][args.actor].get("worldPose")
                    directions = None
                    if world is not None:
                        from tools.body_space import directions as retarget
                        directions = retarget(world, args.count, rate(args.fps))
                        report["retarget"] = "world"
                    keys = temp / "keys.json"
                    keys.write_text(
                        json.dumps(
                            dict(
                                fps=float(rate(args.fps)),
                                frames=[f["actors"][args.actor]["joints"] for f in poses],
                                directions=directions,
                            )
                        ),
                        encoding="utf8",
                    )
                    extra.append(keys)
                shot_engines.invoke(
                    [
                        blender,
                        "-b",
                        "--factory-startup",
                        "--python-exit-code",
                        "1",
                        "-P",
                        Path(__file__).with_name("bind_humanoid.py"),
                        "--",
                        args.source.resolve(),
                        target,
                        *extra,
                    ],
                    temp,
                )
        elif args.task == "compare":
            from tools.motion_quality import compare

            report = compare(args, target)
        elif args.task == "smooth":
            from tools.motion_quality import smooth

            report = smooth(root, args, temp, target)
        elif args.task == "bridge":
            if args.source_fps:
                from tools.motion_quality import cadence

                check(not (args.factor and args.fps), "Choose --fps or --factor with --source-fps.")
                requested = rate(args.source_fps) * args.factor if args.factor else (args.fps or "auto")
                args.fps, args.factor = cadence(args.source_fps, requested)
            else:
                args.factor = args.factor or 4
                args.fps = args.fps or "24"
            from tools.keyframes import generate

            report = generate(root, args, temp, target)
        elif args.task == "inbetween":
            from PIL import Image

            binary = shutil.which("rife-ncnn-vulkan")
            check(binary, "Install rife-ncnn-vulkan with its local weights on PATH.")
            with Image.open(args.first) as left, Image.open(args.last) as right:
                size = left.size
                check(size == right.size, "Use matching drawing sizes.")
            shot_engines.invoke(
                [
                    binary,
                    *(["-g", "-1"] if args.cpu else []),
                    "-0",
                    args.first.resolve(),
                    "-1",
                    args.last.resolve(),
                    "-o",
                    target,
                ],
                Path(binary).resolve().parent,
            )
            with Image.open(target) as frame:
                frame.load()
                check(frame.size == size, "Unexpected RIFE output size.")
        elif args.task == "capture":
            target.write_text(json.dumps(capture(args, temp), indent=2), encoding="utf8")
        elif args.task == "animate":
            animate(args, temp, target)
        elif args.task == "interpolate":
            fps = rate(args.fps)
            local_cut.run(
                "ffmpeg",
                "-protocol_whitelist",
                "file",
                "-i",
                args.source,
                "-vf",
                f"tpad=stop_mode=clone:stop=2,minterpolate=fps={fps}:mi_mode=mci",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                target,
            )
            duration = lambda path: float(
                local_cut.run(
                    "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path
                )
            )
            check(
                abs(duration(target) - duration(args.source)) <= max(0.1, 2 / float(fps)),
                "Duration changed during interpolation.",
            )
        elif args.task == "preview":
            if args.inbetweens:
                from tools import character_draw, keyframes
                from types import SimpleNamespace

                step = args.inbetweens
                check(
                    args.count > step and (args.count - 1) % step == 0,
                    "Use count = 1 + a multiple of the interval.",
                )
                frames, cast = character_motion.load_take(folder, take, args.count, fps)
                directory = temp / "anchors"
                directory.mkdir()
                character_draw.render_sequence(frames[::step], cast, directory, (1280, 720), folder, take)
                request = SimpleNamespace(
                    keys=sorted(directory.glob("*.png")),
                    factor=step,
                    fps=args.fps,
                    engine="auto",
                    weights="rife-v4.6",
                    fresh=False,
                )
                report = keyframes.generate(root, request, temp, target)
            else:
                target, _ = local_cut.render(
                    folder, {"in": 0, "out": args.count, "take": take}, {"size": [1280, 720]}, fps, temp
                )
            if args.audio:
                local_cut.run(
                    "ffmpeg",
                    "-i",
                    target,
                    "-protocol_whitelist",
                    "file",
                    "-i",
                    args.audio.resolve(),
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-c:v",
                    "copy",
                    "-c:a",
                    "aac",
                    "-af",
                    "apad",
                    "-t",
                    str(float(args.count / fps)),
                    temp / "speech.mp4",
                )
                target = temp / "speech.mp4"
                local_cut.verify(target, fps, args.count, True, True)
        else:
            blender = shot_engines.registry(root)["tools"]["blender"]
            check(blender, "Blender unavailable.")
            target = character_motion.bake(folder, take, args.count, fps, [1280, 720], blender, temp)
        check(not output.exists(), "Destination changed during render.")
        target.rename(output)
    return {"output": str(output), **report}
