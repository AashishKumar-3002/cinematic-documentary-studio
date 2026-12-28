"""Run from the studio root. Only setup and install use the network."""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time

from tools.ltx_compact import blockers

BASE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("STUDIO_LTX_ROOT", "~/.studio/ltx")).expanduser().resolve()
ENV = BASE / f".venv-ltx-{sys.version_info.major}.{sys.version_info.minor}"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
MODEL = "compact-095"
VIDEO = "Lightricks/LTX-Video-0.9.5"
TEXT = "comfyanonymous/flux_text_encoders"
FP8 = "t5xxl_fp8_e4m3fn.safetensors"
LICENSE = "ltx-video-2b-v0.9.5.license.txt"


def isolated_env():
    env = os.environ.copy()
    for key in ("PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE", "PIP_TARGET", "PIP_PREFIX", "PIP_USER"):
        env.pop(key, None)
    env.update(PYTHONNOUSERSITE="1", VIRTUAL_ENV=str(ENV))
    return env


def bootstrap(action):
    if sys.version_info[:2] not in ((3, 11), (3, 12)):
        for name in ("python3.12", "python3.11"):
            executable = shutil.which(name)
            if executable and Path(executable).resolve() != Path(sys.executable).resolve():
                return subprocess.call([executable, "-Es", str(Path(__file__).resolve()), *sys.argv[1:]],
                                       env=isolated_env())
        raise SystemExit("Use Python 3.12 or 3.11. On macOS try brew install python@3.12 "
                         "then python3.12 ltx_ready.py setup. On Windows use py -3.12.")
    if action == "setup" and not PYTHON.exists():
        subprocess.run([sys.executable, "-I", "-m", "venv", str(ENV)], check=True, env=isolated_env())
    if not PYTHON.exists():
        raise SystemExit("Run ltx_ready.py setup first with this Python version.")
    if Path(sys.prefix).resolve() != ENV.resolve() or not (sys.flags.ignore_environment and sys.flags.no_user_site):
        return subprocess.call([str(PYTHON), "-Es", str(Path(__file__).resolve()), *sys.argv[1:]],
                               env=isolated_env())
    cfg = (ENV / "pyvenv.cfg").read_text().lower().replace(" ", "")
    if "include-system-site-packages=false" not in cfg.splitlines():
        raise SystemExit("Expected a private virtual environment without system packages.")
    return None


def setup():
    pip = [str(PYTHON), "-I", "-m", "pip", "--isolated", "install"]
    index = []
    if os.name == "nt" and shutil.which("nvidia-smi"):
        index = ["--index-url", "https://download.pytorch.org/whl/cu126"]
    elif sys.platform.startswith("linux") and not shutil.which("nvidia-smi"):
        index = ["--index-url", "https://download.pytorch.org/whl/cpu"]
    subprocess.run(pip + ["torch==2.8.0"] + index, check=True)
    subprocess.run(pip + ["diffusers==0.36.0", "transformers==4.57.3", "accelerate==1.16.0",
                          "sentencepiece", "protobuf", "pillow", "numpy<2", "psutil", "opencv-python-headless<4.12",
                          "safetensors>=0.5", "huggingface-hub>=0.34,<1"], check=True)
    subprocess.run([str(PYTHON), "-I", "-m", "pip", "check"], check=True)
    subprocess.run([str(PYTHON), "-Es", "smoke_ltx_compact.py"], check=True, env=isolated_env())


def probe(model=MODEL):
    import psutil
    import torch

    ram = psutil.virtual_memory()
    device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    gpu = torch.cuda.mem_get_info()[0] >> 20 if device == "cuda" else None
    disk = shutil.disk_usage(ROOT).free >> 20
    installed = (ROOT / model / "model_index.json").is_file()
    issues = blockers(device, ram.available >> 20, None if installed else disk, gpu)
    for name in ("ffmpeg", "ffprobe"):
        if not shutil.which(name):
            issues.append(f"Install {name} on PATH")
    return dict(os=platform.system(), arch=platform.machine(), python=platform.python_version(),
                torch=str(torch.__version__), device=device, ram_mib=ram.total >> 20,
                available_mib=ram.available >> 20, cuda_free_mib=gpu, disk_free_mib=disk,
                model=model, installed=installed, blockers=issues)


def wanted(name):
    if name in ("model_index.json", LICENSE, "text_encoder/config.json"):
        return True
    parts = name.split("/")
    return (len(parts) == 2 and parts[0] in ("scheduler", "transformer", "vae", "tokenizer")
            and name.endswith((".json", ".model", ".txt", ".safetensors")))


def install():
    from huggingface_hub import HfApi, hf_hub_download
    from tools.local_video_ai import inspect_directory
    from tools.ltx_compact import encode
    import torch

    target = ROOT / MODEL
    if target.exists():
        raise ValueError("Model directory already exists. Refusing to overwrite.")
    api = HfApi()
    revisions = {}
    files = []
    for repo in (VIDEO, TEXT):
        info = api.model_info(repo, files_metadata=True)
        revisions[repo] = info.sha
        for item in info.siblings:
            name = item.rfilename
            if (wanted(name) if repo == VIDEO else name == FP8):
                if not item.size or ".." in name or "\\" in name:
                    raise ValueError("Unexpected Hub metadata")
                files.append((repo, name, item.size))
    required = sum(size for _, _, size in files)
    if required + (3 << 30) > shutil.disk_usage(ROOT).free:
        raise ValueError("Insufficient space for selected files and staging")
    if not {LICENSE, FP8, "model_index.json"}.issubset({n for _, n, _ in files}):
        raise ValueError("Unexpected upstream bundle")
    print("Resolved commits and download bytes", revisions, required, flush=True)
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".ltx-") as temp:
        stage = Path(temp) / "model"
        for repo, name, size in sorted(files, key=lambda f: f[2]):
            path = Path(hf_hub_download(repo_id=repo, filename=name, revision=revisions[repo],
                                        local_dir=stage))
            if path.stat().st_size != size:
                raise ValueError("Incomplete download")
        (stage / FP8).rename(stage / "text_encoder/compact.safetensors")
        (stage / LICENSE).rename(stage / "LICENSE")
        shutil.rmtree(stage / ".cache", ignore_errors=True)
        (stage / "studio-compact.json").write_text(json.dumps(revisions))
        inspect_directory(stage, MODEL, False)
        encode(stage, {"prompt": "Warm light"}, torch.float32)
        stage.rename(target)
    return revisions


def benchmark(report, folder):
    import psutil
    if not report["installed"]:
        raise ValueError("Run install before benchmark")
    out = folder / "render"
    job = dict(size=[320, 192], fps="24", frames=9, take=dict(route="ltx", model=report.get("model", MODEL),
               prompt="A red paper kite lifts in the wind above sunlit green hills, fixed camera.",
               seed=42, steps=12, chunk=9, device=report["device"]))
    spec = folder / "job.json"
    spec.write_text(json.dumps(job, indent=2))
    start = time.monotonic()
    peak = 0
    env = dict(isolated_env(), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    with (folder / "local.log").open("w") as log:
        process = subprocess.Popen([sys.executable, "studio.py", "motion", "generate", str(spec),
                                    "--output", str(out)], stdout=log, stderr=log, env=env)
        while process.poll() is None:
            try:
                peak = max(peak, psutil.Process(process.pid).memory_info().rss)
            except psutil.Error:
                pass
            time.sleep(.15)
    report.update(seconds=round(time.monotonic()-start, 3), sampled_parent_peak_mib=peak >> 20,
                  exit_code=process.returncode)
    if process.returncode or not (out / "generation.json").is_file():
        raise ValueError("Generation failed. Inspect local.log locally.")
    videos = list(out.glob("*.mp4"))
    if len(videos) != 1:
        raise ValueError("Expected one MP4")
    stream = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-count_frames",
        "-select_streams", "v:0", "-show_entries", "stream=width,height,nb_read_frames,avg_frame_rate",
        "-of", "json", str(videos[0])]))["streams"][0]
    report["stream"] = stream
    from fractions import Fraction
    if (stream["width"], stream["height"], int(stream["nb_read_frames"]),
        Fraction(stream["avg_frame_rate"])) != (320, 192, 9, 24):
        raise ValueError("Unexpected benchmark geometry or timing")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["setup", "check", "install", "benchmark", "generate"])
    parser.add_argument("--reviewed-licenses", action="store_true")
    parser.add_argument("--pin", action="store_true", help="Save a successful benchmark as the local default")
    parser.add_argument("--model", help="Installed LTX bundle to benchmark")
    parser.add_argument("--prompt", help="Generate a preview using the saved default")
    args = parser.parse_args()
    import re
    if (args.pin or args.model is not None) and args.action != "benchmark":
        parser.error("--model and --pin require benchmark")
    if args.model is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.model):
        parser.error("Use a local model name")
    if args.action == "generate" and not (args.prompt or "").strip():
        parser.error("generate requires --prompt")
    os.chdir(BASE)
    status = bootstrap(args.action)
    if status is not None:
        return status
    if args.action == "setup":
        setup()
        args.action = "check"

    ROOT.mkdir(parents=True, exist_ok=True)
    os.environ.update(STUDIO_LTX_ROOT=str(ROOT), HF_HUB_DISABLE_TELEMETRY="1")
    folder = Path(tempfile.mkdtemp(prefix="ltx-report-", dir=BASE))
    report = {"action": args.action}
    try:
        from tools import ltx_pin
        model = args.model or MODEL
        if args.action == "generate":
            selected, _ = ltx_pin.resolve(ROOT, {})
            model = selected["model"]
        report.update(probe(model))
        if args.action == "check" and (ROOT / ".ltx-pin.json").is_file():
            report["saved_default"] = json.loads((ROOT / ".ltx-pin.json").read_text())["model"]
        if report["blockers"]:
            raise ValueError("Preflight blocked")
        if args.action == "install":
            if not args.reviewed_licenses:
                raise ValueError("Review both model licenses before --reviewed-licenses")
            report["revisions"] = install()
            report["installed"] = True
        elif args.action == "benchmark":
            benchmark(report, folder)
            if args.pin:
                receipt = json.loads((folder / "render/generation.json").read_text(encoding="utf8"))
                report["pinned"] = ltx_pin.save(ROOT, report, receipt, ltx_pin.runtime())
        elif args.action == "generate":
            from tools.local_video_ai import standalone
            spec = folder / "job.json"
            spec.write_text(json.dumps(dict(size=[320, 192], fps="24", frames=9,
                take=dict(route="ltx", prompt=args.prompt))))
            result = standalone(spec, folder / "render")
            report["seconds"] = result["seconds"]
            print(result["video"])
        report["status"] = "passed"
    except Exception as exc:
        report.update(status="failed", error_type=type(exc).__name__)
        print(str(exc), file=sys.stderr)
    finally:
        data = json.dumps(report, indent=2)
        (folder / "report.json").write_text(data)
        print(data, folder)
    return int(report["status"] != "passed")


if __name__ == "__main__":
    sys.exit(main())
