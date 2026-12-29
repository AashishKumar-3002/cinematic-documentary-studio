"""Run from the studio root. Setup, install and explicitly authorized auto provisioning use the network."""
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
from tools.ltx_resources import MemoryDeferred
from tools import video_models, video_registry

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
                          "sentencepiece", "ftfy", "protobuf", "pillow", "numpy<2", "psutil", "opencv-python-headless<4.12",
                          "safetensors>=0.5", "huggingface-hub>=0.34,<1"], check=True)
    subprocess.run([str(PYTHON), "-I", "-m", "pip", "check"], check=True)
    subprocess.run([str(PYTHON), "-Es", "smoke_ltx_compact.py"], check=True, env=isolated_env())


def probe(model=MODEL, action="check", small=True):
    import torch
    from tools.ltx_resources import assess, snapshot
    device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    disk = shutil.disk_usage(ROOT).free >> 20
    directory = video_models.locate(ROOT, model)
    if video_registry.linked(directory):
        raise ValueError("Use a self-contained model folder.")
    installed = (directory / "model_index.json").is_file()
    mem = snapshot(device)
    backend = "ltx"
    if video_registry.kind(directory) == "mlx":
        video_models.mlx_info(directory)
        installed = True
        backend = "mlx"
        result = video_models.mlx_guard(mem)
    else:
        if installed and json.loads((directory/"model_index.json").read_text()).get("_class_name") == "WanPipeline":
            backend = "wan"
        result = assess(directory, device, mem, small)
    issues = result.pop("blockers")
    runtime_issues = []
    for name in ("ffmpeg", "ffprobe"):
        if not shutil.which(name):
            runtime_issues.append(f"Install {name} on PATH")
    if disk < 512:
        runtime_issues.append("Reserve 512 MiB for preview output")
    issues.extend(runtime_issues)
    setup_issues = list(result["hardware_blockers"])
    if disk < 18000:
        setup_issues.append("Reserve 18000 MiB for installation")
    if mem["pressure"] == "critical":
        setup_issues.append("Wait for memory pressure to drop before installation")
    # A diagnostic check can succeed even if generation is currently unavailable.
    blocked = ([] if installed else setup_issues) if action == "install" else [] if action == "check" else issues
    if not installed:
        result["estimate_source"] = "pre-download estimate"
    elif backend != "mlx":
        result["estimate_source"] = "local tensor headers"
    return dict(os=platform.system(), arch=platform.machine(), python=platform.python_version(),
                torch=str(torch.__version__), device=device, disk_free_mib=disk, **mem, **result,
                model=model, backend=backend, installed=installed, blockers=blocked, install_blockers=setup_issues,
                runtime_blockers=runtime_issues, render_blockers=issues, render_ready=installed and not issues,
                waiting_for_memory=installed and bool(result["memory_blockers"]) and not runtime_issues)


def execution_probe(model, action, small=True, deadline=None):
    row = probe(model, action, small)
    announced = False
    while row.get("waiting_for_memory") and deadline is not None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        if not announced:
            print(f"{model} fits this device. Waiting up to {remaining:.0f}s for memory. "
                  "Press Ctrl-C to cancel.", file=sys.stderr, flush=True)
            announced = True
        time.sleep(min(10, remaining))
        row = probe(model, action, small)
    if announced and row.get("render_ready"):
        print(f"Memory available. Starting {model}.", file=sys.stderr, flush=True)
    return row


def require_ready(row):
    if row.get("waiting_for_memory"):
        raise MemoryDeferred(f"{row['model']} fits this device. Waiting for memory. "
                             "Use --wait 3600 to retry automatically.")
    if row["blockers"]:
        raise ValueError("Preflight blocked: " + "; ".join(row["blockers"]))


def wanted(name):
    if name in ("model_index.json", LICENSE, "text_encoder/config.json"):
        return True
    parts = name.split("/")
    return (len(parts) == 2 and parts[0] in ("scheduler", "transformer", "vae", "tokenizer")
            and name.endswith((".json", ".model", ".txt", ".safetensors")))


def install():
    from tools.local_video_ai import inspect_directory

    target = ROOT / MODEL
    if target.exists() or video_registry.linked(target):
        if video_registry.linked(target):
            raise ValueError("Managed model directory must not be a link.")
        inspect_directory(target, MODEL, False)
        return json.loads((target / "studio-compact.json").read_text(encoding="utf8"))
    from huggingface_hub import HfApi, hf_hub_download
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
        from tools.ltx_resources import weight_mib
        weight_mib(stage, ["transformer", "vae", "text_encoder"], 2)
        stage.rename(target)
    return revisions


def mps_bf16_available():
    """Probe the actual runtime, without relying on a chip or OS name."""
    try:
        import torch
        x = torch.ones((2, 2), device="mps", dtype=torch.bfloat16)
        kernel = torch.ones((1, 1, 1, 1, 1), device="mps", dtype=torch.bfloat16)
        decoded = torch.nn.functional.conv3d(x.reshape(1, 1, 1, 2, 2), kernel)
        return (x @ x)[0, 0].item() == 2 and decoded.sum().item() == 4
    except (ImportError, AttributeError, TypeError, RuntimeError):
        return False


def benchmark_job(report, retry=False):
    backend = report.get("backend", "ltx")
    frames = 9
    steps = {"mlx": 8, "wan": 30}.get(backend, 18)
    prompt = ("A bright red tram fills half the frame. It travels quickly from left to right "
              "past stationary white buildings. Fixed camera, continuous side view in daylight.")
    if retry:
        # Keep the small-trial memory guard and low-VRAM CUDA offload profile intact.
        if (report.get("profile") == "standard" and
                report.get("budget_mib", 0) >= report.get("required_mib", 0) + 1024 and
                (report["device"] != "cuda" or (report.get("cuda_free_mib") or 0) >= 5120)):
            frames = 25
        steps = 30
        prompt = ("Close-up of a large yellow ball bouncing rapidly up and down on a blue court. "
                  "The ball travels from the top of the frame to the floor. Locked camera, sunlight.")
    take = dict(route="ltx", model=report.get("model", MODEL), prompt=prompt,
                seed=137 if retry else 42, steps=steps, chunk=frames, device=report["device"])
    if retry and report["device"] == "mps" and mps_bf16_available():
        take["precision"] = "bf16"
    return dict(size=report.get("preview_size", [320, 192]), fps="24", frames=frames, take=take)


def benchmark(report, folder):
    if not report["installed"]:
        raise ValueError("Run install before benchmark")
    for retry in (False, True):
        attempt = folder / "retry" if retry else folder
        if retry:
            attempt.mkdir()
        job = benchmark_job(report, retry)
        result = dict(benchmark_frames=job["frames"], steps=job["take"]["steps"],
                      precision=job["take"].get("precision", "auto"),
                      render_subdir=str((attempt / "render").relative_to(folder)))
        try:
            base = folder.parent if folder.name.startswith("trial-") else folder
            run_trial(result, attempt, job, base)
        except ValueError as exc:
            if (not retry and report.get("backend") == "ltx" and
                    result.get("failure_kind") in ("motion", "nonfinite")):
                report["first_attempt"] = dict(result, failure=str(exc))
                print(f"{exc} Retrying LTX once with another motion prompt.", file=sys.stderr)
                continue
            report.update(result)
            raise
        except Exception:
            report.update(result)
            raise
        report.update(result)
        return


def run_trial(report, folder, job, base):
    import psutil
    out = folder / "render"
    report["log"] = str((folder / "local.log").relative_to(base))
    spec = folder / "job.json"
    spec.write_text(json.dumps(job, indent=2))
    start = time.monotonic()
    peak = parent_peak = 0
    env = dict(isolated_env(), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
               STUDIO_BENCHMARK_EVIDENCE="1")
    with (folder / "local.log").open("w") as log:
        process = subprocess.Popen([sys.executable, "studio.py", "motion", "generate", str(spec),
                                    "--output", str(out)], stdout=log, stderr=log, env=env)
        while process.poll() is None:
            try:
                parent = psutil.Process(process.pid)
                parent_peak = max(parent_peak, parent.memory_info().rss)
                peak = max(peak, sum(p.memory_info().rss for p in [parent, *parent.children(recursive=True)]))
            except psutil.Error:
                pass
            time.sleep(.15)
    report.update(seconds=round(time.monotonic()-start, 3), sampled_parent_peak_mib=parent_peak >> 20, sampled_tree_peak_mib=peak >> 20,
                  exit_code=process.returncode)
    if process.returncode or not (out / "generation.json").is_file():
        log = folder / "local.log"
        lines = log.read_text(encoding="utf8", errors="replace").splitlines()
        last = next((line for line in reversed(lines) if line.strip()), "No stderr captured")
        report["failure_stage"] = next((line[7:] for line in reversed(lines)
                                        if line.startswith("stage: ")), "launch")
        if "Memory deferred:" in last:
            report.update(waiting_for_memory=True, render_ready=False, defer_reason=last)
            raise MemoryDeferred(last)
        report["failure_kind"] = "memory" if "out of memory" in last.lower() else "runtime"
        rejected = folder / "rejected.mp4"
        if rejected.is_file():
            report.update(failure_kind="motion", rejected=str(rejected.relative_to(base)))
            stats = video_models.motion_stats(rejected, job["frames"])
            stats["rejection"] = stats["rejection"] or "low_motion"
            report["visual"] = stats
            raise ValueError(f"Motion check failed ({stats['rejection']}). See {rejected}")
        if "Non-finite LTX" in last:
            report["failure_kind"] = "nonfinite"
            raise ValueError(f"{last[:200]} See {log}")
        print(f"Generation failed in {log}: {last[:400]}", file=sys.stderr)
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
        Fraction(stream["avg_frame_rate"])) != (*job["size"], job["frames"], 24):
        raise ValueError("Unexpected benchmark geometry or timing")
    stats = report["visual"] = video_models.motion_stats(videos[0], job["frames"])
    if stats["rejection"]:
        rejected = folder / "rejected.mp4"
        videos[0].rename(rejected)
        (out / "generation.json").rename(folder / "rejected.json")
        report.update(failure_stage="visual screening", rejected=str(rejected.relative_to(base)),
                      failure_kind="instability" if stats["rejection"] == "unstable" else "motion")
        raise ValueError(f"Visual check failed ({stats['rejection']}). See {rejected}")


def auto(report, folder, reviewed, refresh, deadline=None):
    from tools import ltx_pin, local_video_ai
    if not refresh and ltx_pin.pin_path(ROOT).is_file():
        try:
            selected, _ = local_video_ai.resolved_model({"model": "auto"})
        except (ValueError, KeyError, OSError) as exc:
            report["stale_pin"] = str(exc)
        else:
            size = json.loads(ltx_pin.pin_path(ROOT).read_text()).get("size", [320, 192])
            report.update(probe(selected["model"], "generate", size == [256,160]))
            report.update(reused=selected["model"], preview_size=size)
            # Reading a valid pin does not start a worker. A prompt rechecks before rendering.
            if not report.get("waiting_for_memory"):
                require_ready(report)
            return
    inventory = local_video_ai.inventory()
    names = [item["name"] for item in inventory if "bytes" in item and item["name"] != "auto"]
    report["skipped"] = [item for item in inventory if "error" in item]
    if not names:
        if any(item.get("backend") == "mlx" for item in inventory) and sys.platform=="darwin":
            raise ValueError("MLX files detected but unavailable. See skipped. No replacement downloaded.")
        report.update(probe(MODEL, "install"))
        if report["blockers"]:
            raise ValueError("Installation blocked")
        if (ROOT / MODEL).exists():
            raise ValueError("Managed download exists but validation failed. See skipped. No files replaced.")
        if not reviewed:
            raise ValueError("No installed bundle. Read LTX-COMPACT.md before using --reviewed-licenses.")
        if report["runtime_blockers"]:
            raise ValueError("Missing runtime prerequisites. No weights downloaded.")
        report["revisions"] = install()
        names = [MODEL]
        report.update(probe(MODEL, "check"))
    trials = report["trials"] = []
    eligible = report["eligible_models"] = []
    deferred = report["deferred_models"] = []
    successes = []
    for i, name in enumerate(names):
        row = {"model": name}
        trials.append(row)
        trial = folder / f"trial-{i}"
        try:
            row.update(execution_probe(name, "benchmark", deadline=deadline))
            if row.get("hardware_compatible") is False:
                continue
            eligible.append(name)
            if row.get("waiting_for_memory"):
                deferred.append(name)
                continue
            if row["blockers"]:
                continue
            trial.mkdir()
            benchmark(row, trial)
            receipt = json.loads((trial / row.get("render_subdir", "render") / "generation.json").read_text(encoding="utf8"))
            if receipt["model"]["name"] != name or receipt["job"]["size"] != row["preview_size"]:
                raise ValueError("Benchmark receipt mismatch")
            successes.append((row, trial, receipt))
        except MemoryDeferred:
            deferred.append(name)
        except Exception as exc:
            row["failure"] = str(exc)
    # A busy machine must not make a smaller model the permanent winner.
    if deferred:
        raise MemoryDeferred("Compatible models awaiting memory: " + ", ".join(deferred) +
                             ". Comparison deferred. Pin unchanged. Use --wait 3600 to wait automatically.")
    if not successes and all(row.get("blockers") for row in trials):
        raise ValueError("No runnable candidates. Check hardware_blockers and runtime_blockers.")
    if not successes:
        raise ValueError("No successful benchmark. See trials and the listed local logs. Pin unchanged.")
    # Penalize visible defects before considering resolution, time and RSS.
    for row, trial, receipt in sorted(successes, key=lambda x: (
            x[0].get("visual",{}).get("warnings",0), -x[0]["preview_size"][0], x[0]["seconds"], x[0].get("sampled_tree_peak_mib", x[0]["sampled_parent_peak_mib"]))):
        try:
            winner = ltx_pin.save(ROOT, row, receipt, ltx_pin.runtime())
        except (KeyError, ValueError) as exc:
            row["failure"] = str(exc)
            continue
        report.update(pinned=winner, preview=str(Path(trial.name) / row.get("render_subdir", "render") / "generated.mp4"))
        return
    raise ValueError("Invalid benchmark evidence. Pin unchanged.")


def render_prompt(args, report, folder):
    from tools import ltx_pin
    from tools.local_video_ai import standalone
    data = json.loads(ltx_pin.pin_path(ROOT).read_text())
    size = data.get("size",[320,192])
    spec = folder / "job.json"
    spec.write_text(json.dumps(dict(size=size, fps="24", frames=args.frames or data.get("frames", 9),
                                    take=dict(route="ltx", prompt=args.prompt))))
    result = standalone(spec, folder / "render")
    report["render_seconds"] = result["seconds"]
    report["output"] = "render/generated.mp4"
    print(result["video"])


def main():
    if sys.argv[1:2] in (["models"], ["cleanup"]):
        from tools.video_maintenance import run
        return run(sys.argv[1:], BASE, ROOT)
    parser = argparse.ArgumentParser(description=__doc__,
        epilog="Local maintenance: video.py models or video.py cleanup --help")
    parser.add_argument("action", choices=["setup", "check", "install", "benchmark", "generate", "auto"])
    parser.add_argument("--reviewed-licenses", action="store_true")
    parser.add_argument("--refresh", action="store_true", help="Repeat auto benchmarks even with a valid pin")
    parser.add_argument("--wait", type=int, default=0, metavar="SECONDS",
                        help="Poll for memory before rendering, up to this many seconds")
    parser.add_argument("--pin", action="store_true", help="Save a successful benchmark as the local default")
    parser.add_argument("--model", help="Installed LTX bundle to benchmark")
    parser.add_argument("--prompt", help="Generate a preview using the saved default")
    parser.add_argument("--frames", type=int, help="Defaults to the pinned preview length, 8k+1 for LTX")
    args = parser.parse_args()
    import re
    if (args.frames is not None and args.frames < 2) or (args.prompt is not None and not args.prompt.strip()):
        parser.error("Provide a nonempty prompt and at least two frames")
    if args.wait < 0 or (args.wait and args.action not in ("auto", "benchmark", "generate")):
        parser.error("--wait needs nonnegative seconds and auto, benchmark or generate")
    if args.refresh and args.action != "auto":
        parser.error("--refresh requires auto")
    if (args.pin or args.model is not None) and args.action != "benchmark":
        parser.error("--model and --pin require benchmark")
    if args.model == "auto":
        parser.error("Run auto without --model")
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
        deadline = time.monotonic() + args.wait if args.wait else None
        if args.action == "auto":
            report["hardware"] = ltx_pin.runtime()
            auto(report, folder, args.reviewed_licenses, args.refresh, deadline)
            if args.prompt:
                pin = json.loads(ltx_pin.pin_path(ROOT).read_text())
                small = pin.get("size") == [256, 160] and (args.frames or pin.get("frames", 9)) <= 9
                row = execution_probe(pin["model"], "generate", small, deadline)
                report["prompt_preflight"] = row
                require_ready(row)
                render_prompt(args, report, folder)
            report["status"] = "passed"
            return 0
        model = args.model or MODEL
        if args.action == "generate":
            selected, _ = ltx_pin.resolve(ROOT, {})
            model = selected["model"]
        pinned_size = [320, 192]
        if args.action == "generate":
            pinned_size = json.loads(ltx_pin.pin_path(ROOT).read_text()).get("size", pinned_size)
        report["hardware"] = ltx_pin.runtime()
        small = args.action != "generate" or (pinned_size == [256, 160] and (args.frames or 9) <= 9)
        report.update(execution_probe(model, args.action, small, deadline))
        if args.action == "generate":
            report["preview_size"] = pinned_size
        if args.action == "check":
            from tools.local_video_ai import inventory
            report["discovered"] = inventory()
            report["candidates"] = []
            for item in report["discovered"]:
                if "error" in item:
                    continue
                try:
                    row = probe(item["name"],"benchmark")
                    report["candidates"].append({k:row[k] for k in
                        ("model", "backend", "preview_size", "hardware_compatible", "hardware_blockers",
                         "minimum_ram_mib", "minimum_vram_mib", "waiting_for_memory",
                         "render_ready", "render_blockers")})
                except Exception as exc:
                    report["candidates"].append(dict(model=item["name"], error=str(exc)))
            report["eligible_models"] = [r["model"] for r in report["candidates"] if r.get("hardware_compatible")]
            report["any_ready"] = any(r.get("render_ready") for r in report["candidates"])
        if args.action == "check" and ltx_pin.pin_path(ROOT).is_file():
            report["saved_default"] = json.loads(ltx_pin.pin_path(ROOT).read_text())["model"]
        if args.action in ("benchmark", "generate"):
            require_ready(report)
        elif report["blockers"]:
            raise ValueError("Preflight blocked")
        if args.action == "install":
            if not args.reviewed_licenses and not (ROOT/MODEL).is_dir():
                raise ValueError("Review both model licenses before --reviewed-licenses")
            report["revisions"] = install()
            report.update(probe(MODEL, "check"))
        elif args.action == "benchmark":
            benchmark(report, folder)
            report["preview"] = str(Path(report["render_subdir"]) / "generated.mp4")
            if args.pin:
                receipt = json.loads((folder / report["render_subdir"] / "generation.json").read_text(encoding="utf8"))
                report["pinned"] = ltx_pin.save(ROOT, report, receipt, ltx_pin.runtime())
        elif args.action == "generate":
            render_prompt(args, report, folder)
        report["status"] = "passed"
    except MemoryDeferred as exc:
        report.update(status="deferred", reason=str(exc), render_ready=False)
        print(exc, file=sys.stderr)
        return 75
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
