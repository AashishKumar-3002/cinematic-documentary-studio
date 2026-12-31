"""Local model discovery, independent of the desktop UI. Never import code from model folders."""
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess

from tools import video_registry as registry
from tools.video_registry import locate

VIDEO_FILES = ("config.json", "phosphene_quant_manifest.json", "LICENSE-LTX-2.x-Community-License.md",
          "transformer-distilled.safetensors", "connector.safetensors", "vae_decoder.safetensors",
          "vae_encoder.safetensors", "audio_vae.safetensors", "vocoder.safetensors",
          "duration_head.safetensors", "spatial_upscaler_x2_v1_1.safetensors",
          "temporal_upscaler_x2_v1_0.safetensors")
WAN = {"scheduler": ["diffusers", "UniPCMultistepScheduler"],
       "text_encoder": ["transformers", "UMT5EncoderModel"],
       "tokenizer": ["transformers", "T5TokenizerFast"],
       "transformer": ["diffusers", "WanTransformer3DModel"],
       "vae": ["diffusers", "AutoencoderKLWan"]}


LTX2 = {
    "audio_vae": ["diffusers", "AutoencoderKLLTX2Audio"],
    "connectors": ["ltx2", "LTX2TextConnectors"],
    "scheduler": ["diffusers", "FlowMatchEulerDiscreteScheduler"],
    "text_encoder": ["transformers", "Gemma3ForConditionalGeneration"],
    "tokenizer": ["transformers", "GemmaTokenizerFast"],
    "transformer": ["diffusers", "LTX2VideoTransformer3DModel"],
    "vae": ["diffusers", "AutoencoderKLLTX2Video"],
    "vocoder": ["ltx2", "LTX2Vocoder"],
}


def render_av(directory, take, work, size, count, fps):
    from tools import ltx_resources, local_cut
    if (take.get("device", "auto") not in ("auto", "cuda") or take.get("int8")
            or any(k in take for k in ("first", "last", "guide")) or count % 8 != 1):
        raise ValueError("Joint AV requires a CUDA text prompt and 8k+1 frames")
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    import torch
    from diffusers.pipelines.ltx2 import LTX2Pipeline
    from diffusers.pipelines.ltx2.export_utils import encode_video
    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise ValueError("Joint AV requires CUDA BF16")
    ltx_resources.guard(directory, "cuda", False)
    pipe = LTX2Pipeline.from_pretrained(str(directory), torch_dtype=torch.bfloat16,
                                        local_files_only=True, use_safetensors=True)
    pipe.enable_sequential_cpu_offload(device="cuda")
    path = work / "generated.mp4"
    with torch.inference_mode():
        video, audio = pipe(prompt=take["prompt"], negative_prompt=take.get("negative", ""),
            width=size[0], height=size[1], num_frames=count, frame_rate=float(fps),
            num_inference_steps=take.get("steps", 30), guidance_scale=3.0,
            generator=torch.Generator(device="cpu").manual_seed(take.get("seed",0)),
            output_type="np", return_dict=False)
    encode_video(video[0], fps=float(fps), audio=audio[0].float().cpu(),
                 audio_sample_rate=pipe.vocoder.config.output_sampling_rate, output_path=str(path))
    local_cut.verify(path, fps, count, moving=True)
    return path


def worker():
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise ValueError("MLX Q4 requires Apple Silicon. Select a local Diffusers bundle.")
    if os.getenv("LTX_HELPER_SCRIPT") and os.getenv("LTX_HELPER_PYTHON"):
        script = Path(os.environ["LTX_HELPER_SCRIPT"]).expanduser().absolute()
        python = Path(os.environ["LTX_HELPER_PYTHON"]).expanduser().absolute()
        if script.is_file() and python.is_file() and os.access(python, os.X_OK):
            return script, python
    raise ValueError("Weights found. Set LTX_HELPER_SCRIPT and LTX_HELPER_PYTHON to the trusted installed MLX worker and its venv.")


def mlx_info(directory, digest=False, model_id=None):
    files = []
    encoder = registry.encoder_for(directory)
    for base, names in ((directory, VIDEO_FILES),
                        (encoder, ["config.json", "tokenizer.json", "tokenizer_config.json",
                                   "model.safetensors.index.json", *registry.encoder_files(encoder)])):
        for name in names:
            f = base/name
            if registry.linked(f) or not f.is_file() or f.stat().st_size == 0:
                raise ValueError("Missing MLX component: " + str(base/name))
        files.extend(sorted(f for f in base.iterdir() if f.suffix in {".json",".safetensors",".md",".jinja"} and f.is_file()))
    manifest = json.loads((directory / "phosphene_quant_manifest.json").read_text(encoding="utf8"))
    if not isinstance(manifest, dict) or str(manifest.get("bits", 4)) != "4":
        raise ValueError("Expected MLX Q4 video weights")
    if any(registry.linked(f) for f in files):
        raise ValueError("Use a self-contained MLX pack")
    script, python = worker()
    sha = hashlib.sha256()
    if digest:
        # Three dozen GB: include worker and stat identity, and hash all model bytes.
        sha.update(str(python).encode())
        for f in [script, *files]:
            sha.update(str(f).encode())
            with f.open("rb") as stream:
                for block in iter(lambda: stream.read(4<<20), b""):
                    sha.update(block)
    return dict(name=model_id or directory.name, backend="mlx", bytes=sum(p.stat().st_size for p in files),
                sha256=sha.hexdigest() if digest else None,
                license=str(directory/"LICENSE-LTX-2.x-Community-License.md"))


def mlx_guard(mem):
    from tools.ltx_resources import capacity, readiness
    fit = capacity(mem, 15360)
    return dict(profile="mlx-stream", preview_size=[512,320],
                **readiness("mps", mem, fit, 7168))


def render_mlx(directory, take, folder, work, size, count, fps):
    from tools import local_cut, ltx_resources
    if take.get("device","auto") not in ("auto","mps") or take.get("int8") or "last" in take or "guide" in take:
        raise ValueError("MLX supports MPS text or first-image jobs only")
    if count % 8 != 1 or take.get("steps",8) > 8:
        raise ValueError("Distilled MLX needs 8k+1 frames and at most eight steps")
    script, python = worker()
    ltx_resources.wait_for_memory(lambda: mlx_guard(ltx_resources.snapshot("mps")))
    dest = (work/"generated.mp4").absolute()
    params = dict(mode="t2v", prompt=take["prompt"], negative_prompt=take.get("negative",""),
                  seed=take.get("seed",0), width=size[0], height=size[1], frames=count,
                  frame_rate=float(fps), steps=take.get("steps",8), model_dir=str(directory),
                  output_path=str(dest), upscale="off", low_ram_chunked=True)
    if "first" in take:
        params.update(mode="i2v", image=str(local_cut.inside(folder,take["first"]).absolute()))
    env = {k:v for k,v in os.environ.items() if k not in ("PYTHONHOME","PYTHONPATH","VIRTUAL_ENV")}
    env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
               LTX_MODEL_VERSION="ltx25", LTX_MODEL=str(directory), LTX_MODELS_DIR=str(directory.parent),
               LTX_GEMMA=str(registry.encoder_for(directory)), LTX_LOW_MEMORY="true", LTX_LOW_RAM_STREAM="1",
               LTX_OUTPUT_PIX_FMT="yuv420p", LTX_ENABLE_MODEL_UPSCALE="0")
    job = json.dumps(dict(action="generate", id="studio", params=params)) + '\n{"action":"exit"}\n'
    cwd = script.parent/"ltx-2-mlx"
    result = subprocess.run([str(python), str(script)], input=job, cwd=cwd if cwd.is_dir() else script.parent,
                            capture_output=True, text=True, errors="replace", env=env, timeout=7200)
    done = False
    for line in result.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event,dict):
            continue
        if event.get("event") == "error":
            raise ValueError("MLX worker: " + str(event.get("error"))[:500])
        if event.get("event") == "done" and event.get("id") == "studio":
            done = True
    if result.returncode or not done or not dest.is_file():
        raise ValueError("MLX worker did not finish: " + result.stderr[-500:])
    local_cut.verify(dest, fps, count, True)
    return dest


def render_wan(directory, take, work, size, count, fps, folder=None):
    from tools import ltx_resources, local_cut
    from tools import pipeline_contracts as contracts
    modes = contracts.installed(directory, "wan")
    task = contracts.IMAGE if "first" in take else contracts.TEXT
    if task not in modes:
        raise ValueError("Unsupported Wan layout or conditioning (legacy Wan supports text only)")
    if any(k in take for k in ("last", "guide", "keyframes")) or take.get("int8") or count % 4 != 1:
        raise ValueError("Wan supports an optional opening frame, 4k+1 frames and no dynamic INT8")
    inputs = {}
    if task == contracts.IMAGE:
        from PIL import Image, ImageOps
        with Image.open(local_cut.inside(folder, take["first"])) as source:
            inputs["image"] = ImageOps.fit(source.convert("RGB"), tuple(size))

    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    import torch
    import diffusers
    import ftfy  # required by the Wan prompt cleaner
    device = take.get("device","auto")
    if device=="auto":
        device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    ltx_resources.guard(directory, device, False)
    dtype = torch.float32 if device=="cpu" else torch.bfloat16 if device=="cuda" and torch.cuda.is_bf16_supported() else torch.float16
    pipe = getattr(diffusers, modes[task]).from_pretrained(str(directory), local_files_only=True, use_safetensors=True,
                                       torch_dtype=dtype, low_cpu_mem_usage=True)
    pipe.vae.to(dtype=torch.float32)
    pipe.vae.enable_tiling()
    if device=="cuda":
        pipe.enable_sequential_cpu_offload()
    else:
        pipe.to(device)
    sampler = {"guidance_scale": take["guidance_scale"]} if "guidance_scale" in take else {}
    with torch.inference_mode():
        frames = pipe(prompt=take["prompt"], negative_prompt=take.get("negative",""),
                      width=size[0],height=size[1],num_frames=count,num_inference_steps=take.get("steps",30),
                      generator=torch.Generator(device="cpu").manual_seed(take.get("seed",0)),
                      output_type="pil", **inputs, **sampler).frames[0]
    if len(frames)!=count or any(list(im.size)!=list(size) for im in frames):
        raise ValueError("Wan output geometry mismatch")
    import tempfile
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        for i, frame in enumerate(frames):
            frame.save(Path(tmp)/f"{i:08}.png")
        path = work/"generated.mp4"
        local_cut.run("ffmpeg","-framerate",str(fps),"-i",Path(tmp)/"%08d.png","-c:v","libx264",
                      "-crf","14","-pix_fmt","yuv420p",path)
        local_cut.verify(path,fps,count,True)
        return path


def motion_stats(path, count=9):
    """Measure all frames, including the tail of a longer benchmark."""
    import numpy as np
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path), "-frames:v", str(count),
                                   "-vf", "scale=96:54,format=gray", "-f", "rawvideo", "-"])
    frames = np.frombuffer(raw, dtype=np.uint8).reshape(count, 54, 96).astype("float32")
    delta = np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))
    contrast = frames.std(axis=(1, 2))
    changes = np.abs(np.diff(frames.mean(axis=(1, 2))))
    reason = None
    if np.median(contrast) < 3:
        reason = "blank_or_low_contrast"
    elif delta.max() == 0:
        reason = "frozen"
    elif delta.max() < 0.5:
        reason = "low_motion"
    elif np.median(delta) > 35:
        reason = "unstable"
    return dict(rejection=reason, warnings=int((changes > 25).sum() + (delta < 0.3).sum() + (contrast < 4).sum()),
                median_contrast=round(float(np.median(contrast)), 3),
                max_luma_step=round(float(delta.max()), 4),
                median_luma_change=round(float(np.median(delta)), 3))


def screen(path, count=9):
    stats = motion_stats(path, count)
    if stats["rejection"] == "unstable":
        raise ValueError("Rejected severe frame-to-frame instability")
    if stats["rejection"]:
        raise ValueError("Rejected blank or frozen benchmark")
    return stats
