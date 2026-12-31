"""Local Diffusers LTX-Video 0.9.x. No provider, network or implicit model installs."""

import gc
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from tools.director import rate

from tools.director import check, filled
from tools import local_cut, video_models, video_registry, native_mlx, video_catalog

COMPONENTS = {
    "scheduler": ["diffusers", "FlowMatchEulerDiscreteScheduler"],
    "text_encoder": ["transformers", "T5EncoderModel"],
    "tokenizer": ["transformers", "T5TokenizerFast"],
    "transformer": ["diffusers", "LTXVideoTransformer3DModel"],
    "vae": ["diffusers", "AutoencoderKLLTXVideo"],
}


def model_root():
    root = os.getenv("STUDIO_LTX_ROOT", "~/.studio/ltx")
    check(filled(root), "Set STUDIO_LTX_ROOT to a trusted directory of local LTX models.")
    path = Path(root).expanduser().resolve()
    check(path.is_dir(), "Missing STUDIO_LTX_ROOT directory.")
    return path


def metadata(name, digest=False):
    check(filled(name) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", name), "Select a local model name.")
    root = model_root()
    directory = video_models.locate(root, name)
    check(not video_registry.linked(directory) and directory.is_dir(), "Unknown local model.")
    if video_registry.kind(directory) == "mlx-native":
        return native_mlx.inspect_pack(directory, video_catalog.entry(name), digest)
    if video_registry.kind(directory) == "mlx":
        return video_models.mlx_info(directory, digest, name)
    info = inspect_directory(directory, name, digest)
    source = directory / "studio-source.json"
    if source.is_file():
        data = json.loads(source.read_text(encoding="utf8"))
        recipe = video_catalog.entry(name)
        if recipe:
            check(data["repo"] == recipe["repo"] and data["revisions"].get(recipe["repo"]) == recipe["revision"],
                  "Managed source changed. Assign the new revision a separate ID before installation.")
        info.update(repo=data["repo"], revisions=data["revisions"])
    return info


def inspect_directory(directory, name, digest):
    index = json.loads((directory / "model_index.json").read_text(encoding="utf8"))
    if isinstance(index, dict) and index.get("tokenizer") == ["transformers", "T5Tokenizer"]:
        index = dict(index, tokenizer=COMPONENTS["tokenizer"])
    wan = isinstance(index,dict) and index.get("_class_name") == "WanPipeline"
    av = isinstance(index, dict) and index.get("_class_name") == "LTX2Pipeline"
    expected = video_models.LTX2 if av else video_models.WAN if wan else COMPONENTS
    check(
        isinstance(index, dict) and all(index.get(k) == v for k, v in expected.items()),
        "Expected standard LTX Diffusers components.",
    )
    if wan:
        check(index.get("transformer_2") in (None, [None, None]) and
              not any(isinstance(v, (list, dict)) and k not in expected and k != "transformer_2"
                      for k,v in index.items()),
              "Wan adapter supports only a known single-transformer text-to-video layout.")
    if (directory / "studio-compact.json").exists():
        check((directory / "text_encoder/compact.safetensors").is_file(), "Incomplete compact text encoder.")
    license_file = directory / "LICENSE"
    check(license_file.is_file() and license_file.stat().st_size > 0, "Keep the model licence in LICENSE.")
    for name_in_bundle in (
        "scheduler/scheduler_config.json",
        "tokenizer/tokenizer_config.json",
        "vae/config.json",
        "text_encoder/config.json",
        "transformer/config.json",
    ):
        check((directory / name_in_bundle).is_file(), f"Missing {name_in_bundle}")
    for component in ("vae", "text_encoder", "transformer"):
        check(any((directory / component).glob("*.safetensors")), f"Missing {component} safetensors.")
    size = 0
    sha = hashlib.sha256()
    for p in sorted(directory.rglob("*")):
        check(not p.is_symlink(), "Use a self-contained model directory.")
        if not p.is_file():
            continue
        check(
            p.suffix.lower() not in {".bin", ".pt", ".pth", ".pkl", ".ckpt", ".py"}, "Use safetensors only."
        )
        stat = p.stat()
        size += stat.st_size
        if digest:
            sha.update(json.dumps([p.relative_to(directory).as_posix(), stat.st_size]).encode())
            with p.open("rb") as f:
                for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
                    sha.update(block)
    return dict(
        name=name, backend="ltx2" if av else "wan" if wan else "ltx", bytes=size, sha256=sha.hexdigest() if digest else None, license=str(license_file)
    )


def inventory():
    root = model_root()
    rows = []
    for name, path in video_registry.catalog(root).items():
        try:
            rows.append(metadata(name))
        except (ValueError, OSError, KeyError, TypeError) as e:
            rows.append(dict(name=name, backend=video_registry.kind(path), error=str(e)))
    return rows


def inputs(take):
    check(filled(take.get("prompt")), "Missing generation prompt.")
    check(take.get("bits", 0) in (0, 4, 8, 16), "Invalid weight precision.")
    check(take.get("role", video_catalog.DEFAULT_ROLE) in video_catalog.load()["roles"], "Unknown video role.")
    check("model" not in take or filled(take["model"]), "Choose an installed model.")
    for key, default, low, high in (
        ("seed", 0, 0, 2**31 - 1),
        ("steps", 30, 1, 200),
        ("chunk", 81, 9, 257),
    ):
        value = take.get(key, default)
        check(type(value) is int and low <= value <= high, f"Invalid {key}.")
    check(take.get("chunk", 81) % 8 == 1, "Chunk length must be 8k+1.")
    check(take.get("device", "auto") in ("auto", "cpu", "cuda", "mps"), "Unsupported device.")
    check(take.get("precision", "auto") in ("auto", "bf16"), "Unsupported LTX precision.")
    check(type(take.get("int8", False)) is bool, "Specify int8 as a boolean.")
    check(isinstance(take.get("negative", ""), str), "Invalid negative prompt.")
    check(take.get("generation_quality", "preview") in ("preview", "production"), "Invalid generation quality.")
    if "guidance_scale" in take:
        check(type(take["guidance_scale"]) in (int, float) and 1 <= take["guidance_scale"] <= 10,
              "Invalid guidance scale.")
    check(not ({"start", "src"} & take.keys()), "Use first, last or guide for LTX conditioning.")
    check("guide" not in take or not {"first", "last"} & take.keys(), "Use a guide or still keyframes.")
    paths = [take[k] for k in ("first", "last", "guide") if k in take]
    check(all(filled(p) for p in paths), "Missing condition path.")
    from tools import video_guidance
    return list(dict.fromkeys(paths + video_guidance.paths(take)))


def schedule(count, chunk):
    """Only the first chunk owns its first exposure. Trim padding from the final chunk."""
    check(type(count) is int and count >= 2, "Need at least two frames.")
    start = 0
    while start < count - 1:
        stop = min(start + chunk, count)
        yield start, stop, 8 * math.ceil((stop - start - 1) / 8) + 1
        start = stop - 1


def load_model(take, info, low_memory, small=False):
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TRANSFORMERS_OFFLINE="1")
    import torch
    from diffusers import LTXConditionPipeline

    device = take.get("device", "auto")
    if device == "auto":
        device = (
            "cpu"
            if take.get("int8")
            else (
                "cuda"
                if torch.cuda.is_available()
                else "mps" if torch.backends.mps.is_available() else "cpu"
            )
        )
    check(device != "cuda" or torch.cuda.is_available(), "CUDA unavailable.")
    check(device != "mps" or torch.backends.mps.is_available(), "MPS unavailable.")
    check(not take.get("int8") or device == "cpu", "Dynamic INT8 requires CPU.")
    from tools.ltx_resources import guard
    dtype = (
        torch.float32
        if device == "cpu"
        else torch.bfloat16 if device == "cuda" and torch.cuda.is_bf16_supported() else torch.float16
    )
    if take.get("precision") == "bf16":
        check(device == "mps", "Explicit BF16 retry requires MPS.")
        dtype = torch.bfloat16
    print(f"precision: {dtype}", file=sys.stderr, flush=True)
    directory = video_models.locate(model_root(), info["name"])
    compact = (directory / "studio-compact.json").is_file()
    options = {}
    guard(directory, device, small)
    if compact:
        from tools.ltx_compact import encode
        check(not take.get("int8"), "The compact encoder already uses FP8 storage.")
        print("stage: text encoding", file=sys.stderr, flush=True)
        prompts = encode(directory, take, dtype)
        for key in ("prompt_embeds", "negative_prompt_embeds"):
            check(torch.isfinite(prompts[key]).all().item(), "Non-finite LTX prompt embeddings.")
        guard(directory, device, small)
        options.update(text_encoder=None, tokenizer=None)
    print("stage: video model loading", file=sys.stderr, flush=True)
    nf4 = take.get("bits") == 4
    if nf4:
        check(device == "cuda" and compact, "NF4 requires CUDA and a streamed encoder.")
        from diffusers import BitsAndBytesConfig, LTXVideoTransformer3DModel
        quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                   bnb_4bit_compute_dtype=dtype, bnb_4bit_use_double_quant=True)
        options["transformer"] = LTXVideoTransformer3DModel.from_pretrained(
            str(directory / "transformer"), quantization_config=quant, device_map={"": 0},
            torch_dtype=dtype, local_files_only=True, use_safetensors=True)
        check(getattr(options["transformer"], "is_loaded_in_4bit", False), "NF4 loading was not confirmed.")
    pipe = LTXConditionPipeline.from_pretrained(
        str(directory), local_files_only=True, use_safetensors=True, torch_dtype=dtype, **options
    )
    if compact:
        pipe.studio_prompts = {k: v.to(device) for k, v in prompts.items()}
    pipe.vae.enable_tiling()
    if take.get("int8"):
        torch.ao.quantization.quantize_dynamic(
            pipe.text_encoder, {torch.nn.Linear}, dtype=torch.qint8, inplace=True
        )
        check(
            any(isinstance(m, torch.ao.nn.quantized.dynamic.Linear) for m in pipe.text_encoder.modules()),
            "INT8 conversion failed.",
        )
    if nf4:
        # Keep the quantized transformer resident. Offload the VAE independently.
        from accelerate import cpu_offload
        cpu_offload(pipe.vae, execution_device=torch.device("cuda:0"), offload_buffers=True)
    elif device == "cuda":
        if low_memory or compact:
            pipe.enable_sequential_cpu_offload()
        else:
            pipe.enable_model_cpu_offload()
    else:
        pipe.to(device)
    return pipe, device


def decoded_frames(array, count, size):
    # Inspect floats before conversion to uint8 can turn NaNs into black frames.
    import numpy as np
    from PIL import Image
    frames = np.asarray(array)
    check(frames.shape == (count, size[1], size[0], 3), "Unexpected generated geometry.")
    check(np.isfinite(frames).all(), "Non-finite LTX decoded frames.")
    return [Image.fromarray(np.rint(np.clip(frame, 0, 1) * 255).astype(np.uint8))
            for frame in frames]


def infer(take, info, folder, temp, size, count, fps, low_memory):
    small = size[0] <= 256 and size[1] <= 160 and count <= 9 and not inputs(take)
    pipe, device = load_model(take, info, low_memory, small)
    import torch
    from PIL import Image, ImageOps
    from diffusers.pipelines.ltx.pipeline_ltx_condition import LTXVideoCondition

    def still(path):
        with Image.open(local_cut.inside(folder, path)) as source:
            return ImageOps.fit(source.convert("RGB"), tuple(size))

    entry = video_catalog.entry(info["name"])
    schedule_options = {}
    if entry and entry.get("distilled"):
        schedule_options = dict(guidance_scale=1.0, timesteps=[1000, 993, 987, 981, 975, 909, 725, 0.03],
                                decode_timestep=0.05, decode_noise_scale=0.025, image_cond_noise_scale=0.0)
    chunk = take.get("chunk", 81)
    if low_memory and "guide" not in take:
        chunk = max(9, ((chunk - 1) // 16) * 8 + 1)
    previous = None
    spans = []
    for start, stop, n in schedule(count, chunk):
        conditions = []
        if previous is not None or "first" in take:
            conditions.append(
                LTXVideoCondition(image=previous if previous is not None else still(take["first"]), frame_index=0)
            )
        hold = take.get("hold_frame")
        # Only the preceding chunk owns an overlap frame. The next chunk
        # already conditions on its decoded predecessor at index zero.
        if hold is not None and start < hold < stop:
            conditions.append(LTXVideoCondition(image=still(take["first"]), frame_index=hold-start))
        for key in take.get("keyframes", []):
            if start < key["frame"] < stop:
                conditions.append(LTXVideoCondition(image=still(key["image"]), frame_index=key["frame"]-start,
                                                     strength=key["strength"]))
        if stop == count and "last" in take:
            conditions.append(LTXVideoCondition(image=still(take["last"]), frame_index=n - 1))
        if "guide" in take:
            guide = local_cut.inside(folder, take["guide"])
            local_cut.verify(guide, fps, count)
            local_cut.run(
                "ffmpeg",
                "-protocol_whitelist",
                "file",
                "-i",
                guide,
                "-vf",
                f"scale={size[0]}:{size[1]}",
                "-start_number",
                "0",
                temp / "guide-%08d.png",
            )
            frames = []
            for i in range(count):
                with Image.open(temp / f"guide-{i:08}.png") as frame:
                    frames.append(frame.convert("RGB"))
            conditions.append(LTXVideoCondition(video=frames, frame_index=0, strength=0.55))
        seed = take.get("seed", 0) + start
        print("stage: video inference", file=sys.stderr, flush=True)
        with torch.inference_mode():
            result = pipe(
                **getattr(pipe, "studio_prompts", dict(
                    prompt=take["prompt"], negative_prompt=take.get("negative", "")
                )),
                conditions=conditions or None,
                width=size[0],
                height=size[1],
                num_frames=n,
                frame_rate=float(fps),
                num_inference_steps=take.get("steps", 30),
                generator=torch.Generator(device="cpu").manual_seed(seed),
                output_type="np", **schedule_options,
            ).frames[0]
        result = decoded_frames(result, n, size)
        for i in range(start + int(start > 0), stop):
            result[i - start].save(temp / f"{i:08}.png")
        previous = result[-1]
        del result
        spans.append(dict(start=start, stop=stop, generated=n, seed=seed))
    import diffusers, transformers

    return dict(
        device=device,
        chunks=spans,
        torch=str(torch.__version__),
        diffusers=diffusers.__version__,
        transformers=transformers.__version__,
        low_memory=low_memory,
    )


def resolved_model(take):
    from tools.ltx_pin import resolve
    resolved, expected = resolve(model_root(), take)
    info = metadata(resolved["model"], True)
    if expected is not None:
        check(expected in (info["sha256"], info.get("legacy_sha256")),
              "Pinned model or runtime fingerprint changed. Run video.py benchmark --pin again.")
        # Keep historical receipt and calibration identities stable for a
        # byte-verified legacy pin. New explicit benchmarks use the new digest.
        if expected != info["sha256"]:
            info = dict(info, sha256=expected)
    return resolved, info


def generate(folder, take, work, size, count, fps):
    inputs(take)
    check(type(count) is int and count >= 2, "Need at least two frames.")
    check(
        len(size) == 2 and all(type(x) is int and x >= 32 and x % 32 == 0 for x in size),
        "LTX dimensions must be multiples of 32.",
    )
    check("last" not in take or count % 8 == 1, "End conditioning needs 8k+1 frames.")
    check(
        "guide" not in take or count % 8 == 1 and count <= take.get("chunk", 81),
        "Guide requires a single 8k+1 chunk.",
    )
    take, info = resolved_model(take)
    started = time.monotonic()
    backend = info.get("backend","ltx")
    if "keyframes" in take:
        check(backend in ("ltx", "mlx-native") and count % 8 == 1 and take["keyframes"][-1]["frame"] < count-1,
              "Interior guidance requires MLX or LTX and frames strictly inside an 8k+1 shot.")
    if "hold_frame" in take:
        hold = take["hold_frame"]
        check(backend in ("ltx", "mlx-native") and "first" in take and "last" in take
              and type(hold) is int and 0 < hold < count-1 and hold % 8 == 0,
              "Use an interior frame divisible by eight between supported image anchors.")
    model = video_catalog.entry(info["name"])
    if take.get("generation_quality") == "production":
        from tools import neural_quality
        check(backend == "wan" and neural_quality.modern_wan(model)
              and list(size) == neural_quality.WAN_PRODUCTION_SIZE,
              "Direct production profile requires the admitted modern Wan geometry.")
        neural_quality.guard(model, take["device"], count)
    if "guidance_scale" in take:
        check(backend == "wan", "Guidance scale override is supported only by Wan.")
    role = take.get("role", video_catalog.DEFAULT_ROLE)
    spec = video_catalog.load()["roles"][role]
    if spec["task"] == "image-to-video":
        check("first" in take, "The image-to-video role requires a first image.")
    if spec.get("audio"):
        check(backend in ("mlx-native", "ltx2") and model and model.get("audio"), "Selected renderer lacks joint audio.")
    if take.get("bits"):
        check(model and backend == model["adapter"] and video_catalog.matches(model, role, take["bits"], take.get("device")),
              "Unsupported quantization, device or role.")
    if backend in ("mlx", "wan", "mlx-native", "ltx2"):
        directory = video_models.locate(model_root(), info["name"])
        try:
            if backend == "ltx2":
                path = video_models.render_av(directory, take, work, size, count, fps)
                device = "cuda"
                if spec.get("audio"):
                    native_mlx.check_audio(path, fps, count)
            elif backend == "mlx-native":
                path = native_mlx.render(directory, model, take, folder, work, size, count, fps)
                device = "mps"
                if spec.get("audio"):
                    native_mlx.check_audio(path, fps, count)
            elif backend == "mlx":
                path = video_models.render_mlx(directory,take,folder,work,size,count,fps)
                device = "mps"
            else:
                path = video_models.render_wan(directory,take,work,size,count,fps,folder)
                device = take.get("device","auto")
        except (RuntimeError, ImportError, subprocess.SubprocessError, TypeError) as e:
            raise ValueError(f"{backend} generation failed: {e}") from e
        return path, dict(backend=backend, device=device, model=info, resolved_take=take,
                          seconds=round(time.monotonic()-started,3))
    for retry in (False, True):
        try:
            with tempfile.TemporaryDirectory(dir=work) as tmp:
                temp = Path(tmp)
                metrics = infer(take, info, folder, temp, size, count, fps, retry)
                print("stage: video encoding and verification", file=sys.stderr, flush=True)
                path = work / "generated.mp4"
                local_cut.run(
                    "ffmpeg",
                    "-framerate",
                    str(fps),
                    "-i",
                    temp / "%08d.png",
                    "-c:v",
                    "libx264",
                    "-crf",
                    "14",
                    "-pix_fmt",
                    "yuv420p",
                    path,
                )
                local_cut.verify(path, fps, count, True)
                return path, dict(metrics, model=info, resolved_take=take, seconds=round(time.monotonic() - started, 3))
        except (ImportError, AttributeError, TypeError, KeyError, NotImplementedError) as exc:
            raise ValueError(f"Check LTX dependencies and model compatibility: {exc}") from exc
        except (RuntimeError, MemoryError) as exc:
            if retry or not (isinstance(exc, MemoryError) or "out of memory" in str(exc).lower()):
                raise ValueError(f"LTX inference failed: {exc}") from exc
        gc.collect()
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        if torch.backends.mps.is_available():
            torch.mps.empty_cache()


def standalone(job, output):
    job = job.resolve()
    data = json.loads(job.read_text(encoding="utf8"))
    check(isinstance(data, dict) and isinstance(data.get("take"), dict), "Provide a job with a take.")
    take = data["take"]
    check(take.get("route") == "ltx", "Choose the ltx route.")
    check(isinstance(data.get("size"), list), "Provide size [width,height].")
    fps = rate(data["fps"])
    check(0 < fps <= 240, "Invalid FPS.")
    check(type(data["frames"]) is int and data["frames"] >= 2, "Use an integer frame count.")
    names = inputs(take)
    for name in names:
        check(local_cut.inside(job.parent, name).is_file(), f"Missing condition {name}")
    before = local_cut.engine.fingerprint(job.parent, [job.name, *names])
    check(not output.exists(), "Choose a new output directory.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp) / "result"
        work.mkdir()
        try:
            path, receipt = generate(job.parent, take, work, data["size"], data["frames"], fps)
        except local_cut.NoVisibleMotion:
            rejected = work / "generated.mp4"
            if os.environ.get("STUDIO_BENCHMARK_EVIDENCE") == "1" and rejected.is_file():
                import shutil
                with rejected.open("rb") as source, (output.parent / "rejected.mp4").open("xb") as dest:
                    shutil.copyfileobj(source, dest)
            raise
        check(
            before == local_cut.engine.fingerprint(job.parent, before), "Inputs changed while generating."
        )
        receipt.update(job=data, inputs=before, output=local_cut.engine.fingerprint(work, [path.name]))
        local_cut.engine.save_manifest(work / "generation.json", receipt)
        work.rename(output)
    return dict(
        video=str(output / path.name), receipt=str(output / "generation.json"), seconds=receipt["seconds"]
    )


def install(name, repo, revision, license_name):
    """Explicit online provisioning only. Never called by the renderer."""
    check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name), "Use a simple local name.")
    check(re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", repo), "Use owner/repository.")
    check(re.fullmatch(r"[a-f0-9]{40}", revision), "Pin the full model commit SHA.")
    check(license_name in ("LICENSE", "LICENSE.md", "LICENSE.txt", "ltx-video-2b-v0.9.5.license.txt"), "Choose a supported licence filename.")
    root = model_root()
    target = root / name
    check(not target.exists(), "Model already installed. Use a new name.")
    try:
        from huggingface_hub import snapshot_download
    except ImportError as exc:
        raise ValueError("Install huggingface_hub for model provisioning.") from exc
    with tempfile.TemporaryDirectory(dir=root, prefix=".staging-") as temp:
        stage = Path(temp)
        patterns = ["model_index.json", license_name]
        for component in COMPONENTS:
            patterns.extend(f"{component}/*.{ext}" for ext in ("safetensors", "json", "model", "txt"))
        try:
            snapshot_download(repo_id=repo, revision=revision, allow_patterns=patterns, local_dir=stage)
        except Exception as exc:
            raise ValueError("Model download failed. Check access, revision and disk space.") from exc
        if license_name != "LICENSE":
            (stage / license_name).rename(stage / "LICENSE")
        import shutil

        shutil.rmtree(stage / ".cache", ignore_errors=True)
        (stage / "studio-origin.json").write_text(
            json.dumps(dict(repo=repo, revision=revision)), encoding="utf8"
        )
        inspect_directory(stage, name, False)
        stage.rename(target)
    return metadata(name, True)
