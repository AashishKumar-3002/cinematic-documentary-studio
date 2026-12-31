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
from tools.ltx_resources import MemoryDeferred, WAIT_DEADLINE, memory_deadline
from tools import video_models, video_registry, video_catalog as catalog, video_download, native_mlx

BASE = Path(__file__).resolve().parents[2]
LAUNCHER = BASE / "ltx_ready.py"
ROOT = Path(os.environ.get("STUDIO_LTX_ROOT", "~/.studio/ltx")).expanduser().resolve()
ENV = BASE / f".venv-ltx-{sys.version_info.major}.{sys.version_info.minor}"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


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
                return subprocess.call([executable, "-Es", str(LAUNCHER), *sys.argv[1:]],
                                       env=isolated_env())
        raise SystemExit("Use Python 3.12 or 3.11. On macOS try brew install python@3.12 "
                         "then python3.12 ltx_ready.py setup. On Windows use py -3.12.")
    if action == "setup" and not PYTHON.exists():
        subprocess.run([sys.executable, "-I", "-m", "venv", str(ENV)], check=True, env=isolated_env())
    if not PYTHON.exists():
        raise SystemExit("Run ltx_ready.py setup first with this Python version.")
    if Path(sys.prefix).resolve() != ENV.resolve() or not (sys.flags.ignore_environment and sys.flags.no_user_site):
        return subprocess.call([str(PYTHON), "-Es", str(LAUNCHER), *sys.argv[1:]],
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
    subprocess.run([str(PYTHON), "-Es", "-m", "tests.smoke.ltx_compact"],
                   cwd=BASE, check=True, env=isolated_env())


def probe(model, action="check", small=True):
    import torch
    from tools.ltx_resources import assess, snapshot
    device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    disk = shutil.disk_usage(ROOT).free >> 20
    mem = snapshot(device)
    recipe = catalog.entry(model)
    directory = video_models.locate(ROOT, model)
    if video_registry.linked(directory):
        raise ValueError("Use a self-contained model folder.")
    installed = (directory / "model_index.json").is_file()
    backend = "ltx"
    if video_registry.kind(directory) == "mlx-native" or (recipe and recipe["adapter"] == "mlx-native"):
        installed = video_registry.kind(directory) == "mlx-native"
        if installed:
            native_mlx.inspect_pack(directory, recipe, False)
        backend = "mlx-native"
        result = native_mlx.guard(recipe, mem)
    elif video_registry.kind(directory) == "mlx":
        video_models.mlx_info(directory)
        installed = True
        backend = "mlx"
        result = video_models.mlx_guard(mem)
    else:
        if installed:
            cls = json.loads((directory/"model_index.json").read_text()).get("_class_name")
            backend = {"WanPipeline":"wan", "LTX2Pipeline":"ltx2"}.get(cls, "ltx")
            result = assess(directory, device, mem, small)
            if backend == "ltx2":
                result.update(preview_size=[512, 320])
        elif recipe and device in recipe["devices"]:
            from tools.ltx_resources import capacity, readiness
            host, gpu = recipe["devices"][device]
            fit = capacity(mem, host, gpu or None)
            result = dict(profile="estimate", preview_size=recipe.get("preview_size", [320,192]), **readiness(device, mem, fit, host))
            backend = recipe["adapter"]
        else:
            raise ValueError("No installed or compatible recipe for " + model)
    issues = result.pop("blockers")
    runtime_issues = []
    if recipe and backend == "ltx2" and catalog.engine_issue(recipe, 16, device):
        runtime_issues.append("Run video.py setup --engine av")
    if backend == "ltx2" and (device != "cuda" or not torch.cuda.is_bf16_supported()):
        runtime_issues.append("Joint AV needs CUDA BF16")
    if backend == "mlx-native":
        if device != "mps" or platform.machine() != "arm64":
            runtime_issues.append("Native MLX requires Apple Silicon")
        elif not native_mlx.executable():
            runtime_issues.append("Run video.py setup --engine mlx")
    for name in ("ffmpeg", "ffprobe"):
        if not shutil.which(name):
            runtime_issues.append(f"Install {name} on PATH")
    if disk < 512:
        runtime_issues.append("Reserve 512 MiB for preview output")
    issues.extend(runtime_issues)
    setup_issues = list(result["hardware_blockers"])
    reserve = (recipe["disk_gib"] + 3) * 1024 if recipe else 512
    # Actual package provisioning uses exact Hub bytes after accounting for reuse.
    if not installed and disk < reserve and not (action == "install" and backend == "mlx-native"):
        setup_issues.append(f"Reserve approximately {reserve} MiB for installation")
    if mem["pressure"] == "critical":
        setup_issues.append("Wait for memory pressure to drop before installation")
    # A diagnostic check can succeed even if generation is currently unavailable.
    blocked = ([] if installed else setup_issues) if action == "install" else [] if action == "check" else issues
    if not installed:
        result["estimate_source"] = "pre-download estimate"
    elif backend not in ("mlx", "mlx-native"):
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


def check_pin(report, path, role, bits):
    """Default generation readiness, not just an installed benchmark candidate."""
    from tools import local_video_ai
    report["benchmark_ready"] = report["render_ready"]
    report["pin_valid"] = False
    report["pin_blockers"] = []
    try:
        if path.is_file():
            pin = json.loads(path.read_text(encoding="utf8"))
            report["saved_default"] = pin["model"]
            report["pinned_size"] = pin.get("size", [320, 192])
            report["pinned_frames"] = pin.get("frames", 9)
        resolved, _ = local_video_ai.resolved_model(dict(role=role, bits=bits))
        if resolved["model"] != report["model"]:
            raise ValueError("The saved role pin selects a different model. Benchmark the requested model with --pin.")
        report["pin_valid"] = True
    except (ValueError, KeyError, OSError, TypeError) as exc:
        report["pin_blockers"].append(str(exc))
    report["render_blockers"] = list(report["render_blockers"]) + report["pin_blockers"]
    report["render_ready"] = report["benchmark_ready"] and report["pin_valid"]
    # A pin error is not a transient memory condition.
    if not report["pin_valid"]:
        report["waiting_for_memory"] = False


def require_ready(row):
    if row.get("waiting_for_memory"):
        detail = "; ".join(row.get("memory_blockers", []))
        raise MemoryDeferred(f"{row['model']} fits this device but memory is busy. {detail} "
                             "Use --wait 3600 to retry automatically.")
    if row["blockers"]:
        raise ValueError("Preflight blocked: " + "; ".join(row["blockers"]))


def install(name, **options):
    data = catalog.load()
    model = catalog.entry(name, data)
    if not model:
        raise ValueError("Select a catalogued model")
    return video_download.install(ROOT, model, data, **options)


def local_supports(name, backend, spec):
    from tools.pipeline_contracts import installed
    if spec.get("audio"):
        return False
    if backend == "wan":
        return spec["task"] in installed(video_models.locate(ROOT, name), backend)
    return True


def configure(row, role, bits):
    data = catalog.load()
    recipe = catalog.entry(row["model"], data)
    row.update(role=role, bits=bits)
    if recipe:
        if not catalog.matches(recipe, role, bits, row["device"], data):
            raise ValueError("Unsupported task, device or quantization")
        if row.get("backend", recipe["adapter"]) != recipe["adapter"]:
            raise ValueError("Installed adapter and catalogue disagree")
        problem = catalog.engine_issue(recipe, bits, row["device"])
        if problem:
            raise ValueError(problem)
        row.update(bits=bits or recipe["bits"], priority=recipe["rank"][role])
    elif bits or not local_supports(row["model"], row.get("backend"), data["roles"][role]):
        raise ValueError("Local model does not advertise this capability")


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
    role = report.get("role", catalog.DEFAULT_ROLE)
    data = catalog.load()
    spec = data["roles"][role]
    model = catalog.entry(report.get("model"), data) or {}
    frames = 25 if backend in ("mlx-native", "ltx2") else 9
    steps = model.get("steps", {"mlx": 8, "wan": 30}.get(backend, 18))
    prompt = spec["prompt"]
    if retry:
        # Keep the small-trial memory guard and low-VRAM CUDA offload profile intact.
        if (report.get("profile") == "standard" and
                report.get("budget_mib", 0) >= report.get("required_mib", 0) + 1024 and
                (report["device"] != "cuda" or (report.get("cuda_free_mib") or 0) >= 5120)):
            frames = 25
        steps = steps if model.get("distilled") else 30
        prompt = ("Close-up of a large yellow ball bouncing rapidly up and down on a blue court. "
                  "The ball travels from the top of the frame to the floor. Locked camera, sunlight.")
    take = dict(route="ltx", model=report.get("model"), prompt=prompt, role=role, bits=report.get("bits", 0),
                seed=137 if retry else 42, steps=steps, chunk=frames, device=report["device"])
    if spec["task"] == "image-to-video":
        take.update(first="reference.png", prompt=spec["prompt"])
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
    if "first" in job["take"]:
        from PIL import Image, ImageDraw
        w, h = job["size"]
        image = Image.new("RGB", (w, h), "#8cc6df")
        pen = ImageDraw.Draw(image)
        pen.rectangle((0, h * 3 // 4, w, h), fill="#efd48d")
        pen.ellipse((w//6, h//4, w//6+h//2, h*3//4), fill="#e82624")
        image.save(folder / job["take"]["first"])
    spec.write_text(json.dumps(job, indent=2))
    start = time.monotonic()
    peak = parent_peak = 0
    env = dict(isolated_env(), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
               STUDIO_BENCHMARK_EVIDENCE="1")
    if os.environ.get(WAIT_DEADLINE):
        print(f"Benchmark worker can wait for memory; progress in {folder / 'local.log'}.",
              file=sys.stderr, flush=True)
    with (folder / "local.log").open("w") as log:
        process = subprocess.Popen([sys.executable, str(BASE / "studio.py"), "motion", "generate", str(spec),
                                    "--output", str(out)], stdout=log, stderr=log, env=env)
        while process.poll() is None:
            try:
                parent = psutil.Process(process.pid)
                parent_peak = max(parent_peak, parent.memory_info().rss)
                peak = max(peak, sum(p.memory_info().rss for p in [parent, *parent.children(recursive=True)]))
            except psutil.Error:
                pass
            time.sleep(.15)
    elapsed = round(time.monotonic()-start, 3)
    log = folder / "local.log"
    lines = log.read_text(encoding="utf8", errors="replace").splitlines()
    waited = 0.0
    for line in lines:
        if line.startswith("memory_wait_seconds: "):
            try:
                waited += max(0, float(line.split(": ", 1)[1]))
            except ValueError:
                pass
    report.update(seconds=round(max(0, elapsed-waited), 3), wall_seconds=elapsed,
                  worker_wait_seconds=round(waited, 3),
                  sampled_parent_peak_mib=parent_peak >> 20, sampled_tree_peak_mib=peak >> 20,
                  exit_code=process.returncode)
    if process.returncode or not (out / "generation.json").is_file():
        last = next((line for line in reversed(lines) if line.strip()), "No stderr captured")
        report["failure_stage"] = next((line[7:] for line in reversed(lines)
                                        if line.startswith("stage: ")), "launch")
        if "Memory deferred:" in last:
            report.update(waiting_for_memory=True, render_ready=False, defer_reason=last,
                          render_blockers=[last], memory_blockers=[last])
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
        raise ValueError(f"Generation failed: {last[:400]} (see local.log)")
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
    if catalog.load()["roles"][job["take"]["role"]].get("audio"):
        report["audio"] = native_mlx.check_audio(videos[0], Fraction(24), job["frames"])
    if "first" in job["take"]:
        from tools.video_reference import validate
        report["conditioning"] = validate(folder / job["take"]["first"], videos[0])
        if not report["conditioning"]["verified"]:
            report.update(failure_kind="conditioning", failure_stage="reference validation")
            raise ValueError("First frame differs from the benchmark reference")
    stats = report["visual"] = video_models.motion_stats(videos[0], job["frames"])
    if stats["rejection"]:
        rejected = folder / "rejected.mp4"
        videos[0].rename(rejected)
        (out / "generation.json").rename(folder / "rejected.json")
        report.update(failure_stage="visual screening", rejected=str(rejected.relative_to(base)),
                      failure_kind="instability" if stats["rejection"] == "unstable" else "motion")
        raise ValueError(f"Visual check failed ({stats['rejection']}). See {rejected}")


def auto(report, folder, reviewed, refresh, deadline=None, role=catalog.DEFAULT_ROLE, bits=0, requested=None):
    from tools import ltx_pin, local_video_ai
    data = catalog.load()
    pin = ltx_pin.pin_path(ROOT, role=role) if not refresh and not requested else None
    if pin and pin.is_file():
        try:
            selected, _ = local_video_ai.resolved_model(dict(model="auto", role=role, bits=bits))
        except (ValueError, KeyError, OSError) as exc:
            report["stale_pin"] = str(exc)
        else:
            size = json.loads(pin.read_text()).get("size", [320, 192])
            report.update(probe(selected["model"], "generate", size == [256,160]))
            report.update(reused=selected["model"], preview_size=size)
            if not report.get("waiting_for_memory"):
                require_ready(report)
            return
    inventory = local_video_ai.inventory()
    report["skipped"] = [item for item in inventory if "error" in item]
    if not any("bytes" in item for item in inventory) and any(
            item.get("backend") == "mlx" for item in inventory) and sys.platform == "darwin" and not requested:
        raise ValueError("MLX files detected but unavailable. See skipped. No replacement downloaded.")
    ranked = report.get("recommendations", [])
    priorities = {r["model"]: r for r in ranked}
    names = []
    for item in inventory:
        name = item["name"]
        if "bytes" not in item or name == "auto" or (requested and requested != name):
            continue
        recipe = catalog.entry(name, data)
        if recipe and "recommendations" in report and name not in priorities:
            report["skipped"].append(dict(name=name, reason="Outside task, precision or capacity profile"))
            continue
        if not recipe and (bits or not local_supports(name, item.get("backend"), data["roles"][role])):
            report["skipped"].append(dict(name=name, reason="Unverified capability"))
            continue
        names.append(name)
    if reviewed:
        # Provision at most one recommendation. Never replace a broken or existing bundle.
        choice = priorities.get(requested) if requested else next(
            (item for item in ranked if not item["runtime_setup"]), None)
        if choice and choice["model"] not in names:
            if choice["runtime_setup"]:
                raise ValueError(choice["runtime_setup"])
            name = choice["model"]
            if (ROOT/name).exists():
                raise ValueError("Existing download failed validation. No files replaced.")
            check = probe(name, "install")
            if check["blockers"] or check["runtime_blockers"]:
                raise ValueError("Installation blocked: " + str(check["blockers"] + check["runtime_blockers"]))
            report["revisions"] = install(name, report=report, reviewed=reviewed)
            names.append(name)
    if not names:
        if ranked and all(item["runtime_setup"] for item in ranked):
            raise ValueError(ranked[0]["runtime_setup"])
        if not ranked:
            raise ValueError("No supported model for this task, precision and device. Pin unchanged.")
        raise ValueError("No matching installed bundle. See recommendations, setup and --reviewed-licenses.")
    names.sort(key=lambda name: -priorities.get(name, {}).get("priority", 0))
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
            configure(row, role, priorities.get(name, {}).get("bits", bits))
            eligible.append(name)
            if row.get("waiting_for_memory"):
                deferred.append(name)
                continue
            if row["blockers"]:
                continue
            trial.mkdir()
            with memory_deadline(deadline):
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
    for row, trial, receipt in sorted(successes, key=lambda x: catalog.compare(x[0], role)):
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
    data = json.loads(ltx_pin.pin_path(ROOT, role=args.role).read_text())
    from tools import neural_quality
    recipe = catalog.entry(data["model"])
    profile = neural_quality.plan(data, recipe, args.frames, args.quality,
                                  args.negative_prompt, args.steps)
    size = profile["size"]
    report["generation_profile"] = profile
    spec = folder / "job.json"
    take = dict(route="ltx", prompt=args.prompt, role=args.role, bits=args.bits, seed=args.seed)
    if profile["profile"] == "production":
        take["generation_quality"] = "production"
    for key in ("steps", "negative", "guidance_scale"):
        if key in profile:
            take[key] = profile[key]
    if args.image:
        from tools.video_reference import still
        still(args.image, size).save(folder / "reference.png")
        take["first"] = "reference.png"
        if args.end_image:
            still(args.end_image, size).save(folder / "end.png")
            take["last"] = "end.png"
    spec.write_text(json.dumps(dict(size=size, fps="24", frames=profile["frames"], take=take)))
    result = standalone(spec, folder / "render")
    report["render_seconds"] = result["seconds"]
    if args.image or "direction" in report:
        from tools.video_continuity import examine, fitted_region
        region = report.get("character", {}).get("region")
        if region is not None:
            region = fitted_region(args.image, region, size)
        review = report["continuity"] = examine(result["video"],
            reference=folder / "reference.png" if args.image else None,
            end=folder / "end.png" if args.end_image else None,
            region=region, direction=report.get("direction"),
            expected=dict(size=size, frames=profile["frames"]))
        if "conditioning" in review:
            report["conditioning"] = review["conditioning"]
        if not review["passed"]:
            report["rejected_output"] = "render/generated.mp4"
            raise ValueError("Shot flagged for review: " + ", ".join(review["events"]))
    report["output"] = "render/generated.mp4"
    print(result["video"])


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("keyframe", "character", "review", "sequence"):
        status = bootstrap(sys.argv[1])
        if status is not None:
            return status
        from tools import video_sequence
        return video_sequence.main(sys.modules[__name__], sys.argv[1:])
    if sys.argv[1:2] in (["models"], ["cleanup"]):
        from tools.video_maintenance import run
        return run(sys.argv[1:], BASE, ROOT)
    parser = argparse.ArgumentParser(description=__doc__,
        epilog="See also video.py sequence --help, keyframe, character, review, models and cleanup")
    data = catalog.load(root=ROOT)
    parser.add_argument("action", choices=["setup", "check", "install", "benchmark", "generate", "auto", "catalog"])
    parser.add_argument("--role", choices=list(data["roles"]), default=catalog.DEFAULT_ROLE)
    parser.add_argument("--bits", type=int, choices=(4, 8, 16), default=0, help="Require this transformer weight format")
    parser.add_argument("--engine", choices=("mlx", "nf4", "av"), help="Install an optional renderer with setup")
    from tools import video_direction
    video_direction.flags(parser)
    parser.add_argument("--camera", choices=sorted(video_direction.CAMERAS))
    parser.add_argument("--motion", help="Describe the action over this shot")
    parser.add_argument("--pose", help="Starting pose")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--end-image", type=Path, help="Target the last frame of an image-guided shot")
    reference = parser.add_mutually_exclusive_group()
    reference.add_argument("--image", type=Path, help="First frame for image-to-video")
    reference.add_argument("--character", help="ID registered with video.py character add")
    parser.add_argument("--online", action="store_true", help="Refresh the public Hub index, save validated candidates locally (no weights)")
    parser.add_argument("--search", action="append", default=[], help="Additional Hub model search; repeat with catalog --online")
    parser.add_argument("--repo", action="append", default=[], help="Inspect an exact publisher/model; repeat with catalog --online")
    parser.add_argument("--package", choices=("distilled", "full"),
                        help="Native MLX installation only. Defaults to distilled. Full adds optional weights.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show install files and disk requirements without downloading weights")
    parser.add_argument("--reviewed-licenses", action="store_true")
    parser.add_argument("--refresh", action="store_true", help="Repeat auto benchmarks even with a valid pin")
    parser.add_argument("--wait", type=int, default=0, metavar="SECONDS",
                        help="Wait for memory before and during worker admission, up to this many seconds")
    parser.add_argument("--pin", action="store_true", help="Save a successful benchmark as the local default")
    parser.add_argument("--model", help="Installed LTX bundle to benchmark")
    parser.add_argument("--prompt", help="Generate using the saved default")
    parser.add_argument("--quality", choices=("preview", "production"), default="preview",
                        help="Direct generation profile; production is experimental and never changes the pin")
    parser.add_argument("--negative-prompt", help="Modern Wan negative prompt override")
    parser.add_argument("--steps", type=int, help="Modern Wan sampler step override (20–80)")
    parser.add_argument("--report-dir", type=Path, help="Write a new report directory at an explicit local path")
    parser.add_argument("--frames", type=int, help="Defaults to the pinned preview length, 8k+1 for LTX")
    args = parser.parse_args()
    import re
    if (args.quality != "preview" or args.negative_prompt is not None or args.steps is not None) and (not args.prompt or args.action != "generate"):
        parser.error("Generation quality or sampler overrides require generate --prompt (provision separately)")
    if args.prompt and args.action not in ("auto", "generate"):
        parser.error("Use --prompt with auto or generate")
    if (args.frames is not None and args.frames < 2) or (args.prompt is not None and not args.prompt.strip()):
        parser.error("Provide a nonempty prompt and at least two frames")
    if args.wait < 0 or (args.wait and args.action not in ("auto", "benchmark", "generate")):
        parser.error("--wait needs nonnegative seconds and auto, benchmark or generate")
    if args.refresh and args.action != "auto":
        parser.error("--refresh requires auto")
    if args.pin and args.action != "benchmark":
        parser.error("--pin requires benchmark")
    if args.model and args.action not in ("benchmark", "check", "auto", "install"):
        parser.error("--model requires benchmark, check, install or auto")
    if (args.dry_run or args.package) and args.action != "install":
        parser.error("--dry-run and --package are install options")
    if (args.search or args.repo) and not args.online:
        parser.error("--search and --repo require catalog --online")
    if args.online and args.action != "catalog":
        parser.error("--online requires catalog")
    if args.engine and args.action != "setup":
        parser.error("--engine requires setup")
    character = None
    if args.character:
        from tools import video_characters
        if not (args.prompt or "").strip():
            parser.error("--character requires a prompt")
        try:
            character, args.image = video_characters.load(ROOT, args.character)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
        if character["description"]:
            args.prompt = character["description"] + ". " + args.prompt
    if args.image:
        args.image = args.image.resolve()
        if not args.image.is_file() or not args.prompt or args.action not in ("generate", "auto"):
            parser.error("Use an existing --image with auto or generate and a prompt")
        args.role = "image-to-video"
    if args.prompt and args.role == "image-to-video" and not args.image:
        parser.error("Provide --image for image-to-video")
    directed = any(v is not None for v in (args.style, args.look, args.camera, args.motion, args.pose))
    if (directed or args.seed) and not args.prompt:
        parser.error("Direction options require --prompt")
    if not 0 <= args.seed < 2**31:
        parser.error("Seed must be between 0 and 2147483647")
    if args.end_image:
        args.end_image = args.end_image.resolve()
        if not args.image or not args.end_image.is_file() or (args.frames and args.frames % 8 != 1):
            parser.error("Use an existing --end-image with --image or --character and 8k+1 frames")
    if args.look:
        args.look = args.look.resolve()
    if args.model == "auto":
        parser.error("Run auto without --model")
    if args.model is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.model):
        parser.error("Use a local model name")
    if args.action == "generate" and not (args.prompt or "").strip():
        parser.error("generate requires --prompt")
    status = bootstrap(args.action)
    if status is not None:
        return status
    os.chdir(BASE)
    if args.action == "setup":
        import importlib.util
        if not args.engine or not importlib.util.find_spec("diffusers"):
            setup()
        if args.engine == "mlx":
            native_mlx.setup()
        elif args.engine == "av":
            subprocess.run([str(PYTHON), "-I", "-m", "pip", "--isolated", "install",
                            "diffusers==0.37.1", "av", "torchvision==0.23.0"], check=True)
            subprocess.run([str(PYTHON), "-I", "-c", "from diffusers.pipelines.ltx2 import LTX2Pipeline"], check=True)
        elif args.engine == "nf4":
            import torch
            if not torch.cuda.is_available():
                raise SystemExit("NF4 requires a CUDA-enabled torch installation.")
            subprocess.run([str(PYTHON), "-I", "-m", "pip", "--isolated", "install",
                            "bitsandbytes>=0.46,<0.50"], check=True)
            subprocess.run([str(PYTHON), "-I", "-c", "import bitsandbytes"], check=True)
        args.action = "check"

    ROOT.mkdir(parents=True, exist_ok=True)
    os.environ.update(STUDIO_LTX_ROOT=str(ROOT), HF_HUB_DISABLE_TELEMETRY="1")
    if args.report_dir is not None:
        folder = args.report_dir.expanduser().resolve()
        folder.mkdir(exist_ok=False)
    else:
        folder = Path(tempfile.mkdtemp(prefix="ltx-report-", dir=BASE))
    report = dict(action=args.action, role=args.role, requested_bits=args.bits)
    if character:
        report["character"] = character
    previous_deadline = os.environ.pop(WAIT_DEADLINE, None)
    try:
        from tools import ltx_pin, local_video_ai
        if directed:
            report["direction"] = video_direction.prepare(args.prompt, style=args.style, look=args.look,
                                                          camera=args.camera, motion=args.motion, pose=args.pose)
            args.prompt = report["direction"]["prompt"]
        system = report["hardware"] = ltx_pin.runtime()
        # Capture exact totals for admission without changing legacy pin identity.
        import psutil
        hardware = dict(system, ram_mib=psutil.virtual_memory().total >> 20)
        ranked = report["recommendations"] = catalog.rank(data, hardware, args.role, args.bits)
        if args.action == "catalog":
            report["by_role"] = {r: catalog.rank(data, hardware, r, args.bits) for r in data["roles"]}
            if args.online:
                from huggingface_hub import HfApi
                report["hub"], draft = catalog.sync(data, HfApi(token=False), searches=args.search, repos=args.repo)
                (folder / "models.proposed.json").write_text(json.dumps(draft, indent=2), encoding="utf8")
                if os.getenv("STUDIO_VIDEO_CATALOG"):
                    report["activation"] = "Explicit catalog override; proposal only"
                else:
                    report["index_path"] = str(catalog.persist(data, report["hub"], draft, ROOT))
                    data = catalog.load(root=ROOT)
                    report["activation"] = "Candidate index saved; no weights downloaded or pins changed"
                report["recommendations"] = catalog.rank(data, hardware, args.role, args.bits)
                report["by_role"] = {r:catalog.rank(data, hardware, r, args.bits) for r in data["roles"]}
                report["proposed_by_role"] = {r:catalog.rank(draft, hardware, r, args.bits) for r in data["roles"]}
            saved = catalog.snapshot(ROOT)
            if saved:
                report["index_summary"] = dict(refreshed_at=saved["refreshed_at"], indexed=len(saved["index"]),
                                                candidates=len(saved["models"]), path=str(catalog.index_path(ROOT)))
            report["status"] = "passed"
            return 0
        pin_path = ltx_pin.pin_path(ROOT, system, args.role)
        deadline = time.monotonic() + args.wait if args.wait else None
        if deadline is not None:
            os.environ[WAIT_DEADLINE] = str(deadline)
        if args.action == "auto":
            auto(report, folder, args.reviewed_licenses, args.refresh, deadline, args.role, args.bits, args.model)
            if args.prompt:
                pin = json.loads(pin_path.read_text())
                small = pin.get("size") == [256, 160] and (args.frames or pin.get("frames", 9)) <= 9
                row = execution_probe(pin["model"], "generate", small, deadline)
                report["prompt_preflight"] = row
                require_ready(row)
                render_prompt(args, report, folder)
            report["status"] = "passed"
            return 0
        model = args.model
        pinned_size = [320, 192]
        if args.action == "generate":
            selected, _ = ltx_pin.resolve(ROOT, dict(role=args.role, bits=args.bits))
            model = selected["model"]
            pinned_size = json.loads(pin_path.read_text()).get("size", pinned_size)
        elif args.action == "install":
            choices = [r for r in ranked if not model or model == r["model"]]
            if not choices:
                raise ValueError("No compatible recipe for this role and device")
            model = choices[0]["model"]
            if args.dry_run:
                report["model"] = model
                report["revisions"] = install(model, package=args.package, dry_run=True,
                                              reviewed=False, report=report)
                report["status"] = "passed"
                return 0
        else:
            inventory = local_video_ai.inventory()
            installed = {m["name"] for m in inventory if "bytes" in m}
            candidates = [r["model"] for r in ranked if r["model"] in installed]
            candidates.extend(sorted(n for n in installed if not catalog.entry(n, data)))
            if not model:
                if args.action == "check" and pin_path.is_file():
                    try:
                        saved = json.loads(pin_path.read_text(encoding="utf8"))["model"]
                        if saved in candidates:
                            model = saved
                    except (ValueError, OSError, TypeError, KeyError):
                        pass  # check_pin reports the invalid pin below.
                model = model or next(iter(candidates), ranked[0]["model"] if ranked else None)
            if not model:
                raise ValueError("No compatible model. See video.py catalog.")
        small = args.action != "generate" or (pinned_size == [256, 160] and (args.frames or 9) <= 9)
        report.update(execution_probe(model, args.action, small, deadline))
        if args.action == "generate":
            report["preview_size"] = pinned_size
        if args.action == "check":
            report["discovered"] = inventory
            report["candidates"] = []
            for name in candidates:
                try:
                    row = probe(name, "benchmark")
                    configure(row, args.role, args.bits)
                    candidate = {k:row[k] for k in
                        ("model", "backend", "preview_size", "hardware_compatible", "hardware_blockers",
                         "minimum_ram_mib", "minimum_vram_mib", "waiting_for_memory",
                         "render_blockers")}
                    candidate["benchmark_ready"] = row["render_ready"]
                    report["candidates"].append(candidate)
                except Exception as exc:
                    report["candidates"].append(dict(model=name, error=str(exc)))
            report["eligible_models"] = [r["model"] for r in report["candidates"] if r.get("hardware_compatible")]
            report["any_benchmark_ready"] = any(r.get("benchmark_ready") for r in report["candidates"])
            check_pin(report, pin_path, args.role, args.bits)
            if report["pin_valid"]:
                # Hashing tens of GB can change pressure. Do not reuse the
                # snapshot captured before verification.
                pinned_small = report["pinned_size"] == [256, 160] and report["pinned_frames"] <= 9
                fresh = probe(model, "check", pinned_small)
                report.update(fresh)
                report["preview_size"] = report["pinned_size"]
                report["benchmark_ready"] = fresh["render_ready"]
                report["render_ready"] = fresh["render_ready"] and report["pin_valid"]
            report["any_ready"] = report["render_ready"]
        if args.action in ("benchmark", "generate"):
            require_ready(report)
        elif report["blockers"]:
            raise ValueError("Preflight blocked")
        if args.action == "install":
            report["revisions"] = install(model, package=args.package, reviewed=args.reviewed_licenses,
                                          report=report)
            report.update(probe(model, "check"))
        elif args.action == "benchmark":
            choice = next((r for r in ranked if r["model"] == model), {})
            if catalog.entry(model) and not choice:
                raise ValueError("Model is outside this task or hardware profile")
            configure(report, args.role, choice.get("bits", args.bits))
            benchmark(report, folder)
            report["preview"] = str(Path(report["render_subdir"]) / "generated.mp4")
            if args.pin:
                receipt = json.loads((folder / report["render_subdir"] / "generation.json").read_text(encoding="utf8"))
                report["pinned"] = ltx_pin.save(ROOT, report, receipt, system)
        elif args.action == "generate":
            render_prompt(args, report, folder)
        report["status"] = "passed"
    except MemoryDeferred as exc:
        report.update(status="deferred", reason=str(exc), render_ready=False)
        print(exc, file=sys.stderr)
        return 75
    except Exception as exc:
        report.update(status="failed", error_type=type(exc).__name__, reason=str(exc), render_ready=False)
        print(str(exc), file=sys.stderr)
    finally:
        os.environ.pop(WAIT_DEADLINE, None)
        if previous_deadline is not None:
            os.environ[WAIT_DEADLINE] = previous_deadline
        data = json.dumps(report, indent=2)
        (folder / "report.json").write_text(data)
        print(data, folder)
    return int(report["status"] != "passed")


if __name__ == "__main__":
    sys.exit(main())
