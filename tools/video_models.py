"""Local model discovery, independent of the desktop UI. Never import code from model folders."""
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess

MLX = "ltx-2.5-mlx-q4"
GEMMA = "gemma4-12b-ltx25-q4"
PACKS = {
    MLX: ("config.json", "phosphene_quant_manifest.json", "LICENSE-LTX-2.x-Community-License.md",
          "transformer-distilled.safetensors", "connector.safetensors", "vae_decoder.safetensors",
          "vae_encoder.safetensors", "audio_vae.safetensors", "vocoder.safetensors",
          "duration_head.safetensors", "spatial_upscaler_x2_v1_1.safetensors",
          "temporal_upscaler_x2_v1_0.safetensors"),
    GEMMA: ("config.json", "tokenizer.json", "tokenizer_config.json", "model.safetensors.index.json",
            "model-00001-of-00001.safetensors"),
}
WAN = {"scheduler": ["diffusers", "UniPCMultistepScheduler"],
       "text_encoder": ["transformers", "UMT5EncoderModel"],
       "tokenizer": ["transformers", "T5TokenizerFast"],
       "transformer": ["diffusers", "WanTransformer3DModel"],
       "vae": ["diffusers", "AutoencoderKLWan"]}


def roots(root):
    home = Path.home()
    extra = [Path(s).expanduser() for s in os.getenv("STUDIO_MODEL_DIRS", "").split(os.pathsep) if s]
    candidates = [root, *extra, home/"Phosphene-models"/"Phosphene Models",
                  home/"Library/Application Support/Phosphene/Phosphene Models",
                  home/"Documents/Phosphene Models", home/"Models"]
    return list(dict.fromkeys(p.resolve() for p in candidates if p.is_dir()))


def locate(root, name):
    if not name or Path(name).name != name or name in (".", ".."):
        raise ValueError("Use a registered model name")
    for base in roots(root):
        p = base / name
        if p.is_dir() and not p.is_symlink() and p.resolve().parent == base:
            return p
    return root / name


def worker():
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise ValueError("MLX Q4 requires Apple Silicon. Select a local Diffusers bundle.")
    app = Path.home() / "Library/Application Support/Phosphene"
    scripts = [p for p in (app/"app").glob("*/mlx_warm_helper.py") if p.is_file()]
    scripts.sort(key=lambda p: p.stat().st_mtime_ns, reverse=True)
    if os.getenv("LTX_HELPER_SCRIPT"):
        scripts = [Path(os.environ["LTX_HELPER_SCRIPT"]).expanduser().absolute()]
    for script in scripts:
        if not script.is_file():
            continue
        bases = [script.parent/"ltx-2-mlx", app/"ltx-2-mlx", app, script.parent]
        paths = [base/env/"bin"/exe for base in bases for env in ("env",".venv","venv")
                 for exe in ("python3.11","python3","python")]
        for marker in sorted(app.glob("*/**/pyvenv.cfg")) if not any(p.is_file() for p in paths) else ():
            venv = marker.parent
            if any((venv/"lib").glob("python*/site-packages/*ltx*mlx*")):
                paths.extend(venv/"bin"/exe for exe in ("python3.11","python3","python"))
        if os.getenv("LTX_HELPER_PYTHON"):
            paths = [Path(os.environ["LTX_HELPER_PYTHON"]).expanduser().absolute()]
        for python in paths:
            if python.is_file() and os.access(python,os.X_OK):
                return script, python
    raise ValueError("Weights found. Set LTX_HELPER_SCRIPT and LTX_HELPER_PYTHON to the trusted installed MLX worker and its venv.")


def mlx_info(directory, digest=False):
    files = []
    for pack, names in PACKS.items():
        base = directory.parent/pack
        for name in names:
            f = base/name
            if not f.is_file() or f.stat().st_size == 0:
                raise ValueError("Missing MLX component: " + pack + "/" + name)
        files.extend(sorted(f for f in base.iterdir() if f.suffix in {".json",".safetensors",".md",".jinja"} and f.is_file()))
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
    return dict(name=MLX, backend="mlx", bytes=sum(p.stat().st_size for p in files),
                sha256=sha.hexdigest() if digest else None,
                license=str(directory/"LICENSE-LTX-2.x-Community-License.md"))


def mlx_guard(mem):
    budget = mem["kernel_available_mib"] if mem["pressure"] == "normal" else None
    budget = mem["available_mib"] if budget is None else budget
    issues = []
    if mem["ram_mib"] < 15360 or budget < 7168 or mem["pressure"] in ("warning","critical"):
        issues.append("MLX trial needs a 16 GiB class Mac, ~7 GiB headroom and no memory warning")
    return dict(profile="mlx-stream", preview_size=[512,320], budget_mib=budget,
                required_mib=7168, blockers=issues)


def render_mlx(directory, take, folder, work, size, count, fps):
    from tools import local_cut, ltx_resources
    if take.get("device","auto") not in ("auto","mps") or take.get("int8") or "last" in take or "guide" in take:
        raise ValueError("MLX supports MPS text or first-image jobs only")
    if count % 8 != 1 or take.get("steps",8) > 8:
        raise ValueError("Distilled MLX needs 8k+1 frames and at most eight steps")
    script, python = worker()
    resources = ltx_resources.snapshot("mps")
    issues = mlx_guard(resources)["blockers"]
    if issues:
        raise ValueError("; ".join(issues))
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
               LTX_GEMMA=str(directory.parent/GEMMA), LTX_LOW_MEMORY="true", LTX_LOW_RAM_STREAM="1",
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


def render_wan(directory, take, work, size, count, fps):
    from tools import ltx_resources, local_cut
    if any(k in take for k in ("first","last","guide")) or take.get("int8") or count % 4 != 1:
        raise ValueError("Wan 2.1 T2V requires text only, 4k+1 frames, no dynamic INT8")
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    import torch
    from diffusers import WanPipeline
    import ftfy  # required by the Wan prompt cleaner
    device = take.get("device","auto")
    if device=="auto":
        device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    ltx_resources.guard(directory, device, False)
    dtype = torch.float32 if device=="cpu" else torch.bfloat16 if device=="cuda" and torch.cuda.is_bf16_supported() else torch.float16
    pipe = WanPipeline.from_pretrained(str(directory), local_files_only=True, use_safetensors=True,
                                       torch_dtype=dtype, low_cpu_mem_usage=True)
    pipe.vae.to(dtype=torch.float32)
    pipe.vae.enable_tiling()
    if device=="cuda":
        pipe.enable_sequential_cpu_offload()
    else:
        pipe.to(device)
    with torch.inference_mode():
        frames = pipe(prompt=take["prompt"], negative_prompt=take.get("negative",""),
                      width=size[0],height=size[1],num_frames=count,num_inference_steps=take.get("steps",30),
                      generator=torch.Generator(device="cpu").manual_seed(take.get("seed",0)),
                      output_type="pil").frames[0]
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


def screen(path):
    """Basic rejection for the moving benchmark prompt. No semantic scoring."""
    import numpy as np
    raw = subprocess.check_output(["ffmpeg","-v","error","-i",str(path),"-frames:v","9",
                                   "-vf","scale=96:54,format=gray","-f","rawvideo","-"])
    frames = np.frombuffer(raw, dtype=np.uint8).reshape(9,54,96).astype("float32")
    delta = np.abs(np.diff(frames,axis=0)).mean(axis=(1,2))
    contrast = frames.std(axis=(1,2))
    changes = np.abs(np.diff(frames.mean(axis=(1,2))))
    if np.median(contrast)<3 or delta.max()<0.5:
        raise ValueError("Rejected blank or frozen benchmark")
    if np.median(delta)>35:
        raise ValueError("Rejected severe frame-to-frame instability")
    return dict(warnings=int((changes>25).sum()+(delta<0.3).sum()+(contrast<4).sum()),
                median_luma_change=round(float(np.median(delta)),3))
