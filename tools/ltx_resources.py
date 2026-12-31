"""Local capacity estimates for the LTX adapter. No quotas or network activity."""
import platform
import subprocess
import math
import os
import sys
import time
from contextlib import contextmanager


def mac_value(name):
    try:
        return int(subprocess.check_output(
            ["/usr/sbin/sysctl", "-n", name], timeout=2, stderr=subprocess.DEVNULL))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def snapshot(device):
    import psutil
    ram = psutil.virtual_memory()
    total = ram.total >> 20
    raw = ram.available >> 20
    kernel = None
    pressure = "unknown"
    if platform.system() == "Darwin":
        pct = mac_value("kern.memorystatus_level")
        level = mac_value("kern.memorystatus_vm_pressure_level")
        pressure = {1: "normal", 2: "warning", 4: "critical"}.get(level, "unknown")
        if pct is not None and 0 <= pct <= 100:
            kernel = total * pct // 100
    gpu_free = gpu_total = 0
    if device == "cuda":
        import torch
        gpu_free, gpu_total = torch.cuda.mem_get_info()
    return dict(ram_mib=total, available_mib=raw, kernel_available_mib=kernel,
                pressure=pressure, swap_used_mib=psutil.swap_memory().used >> 20,
                cuda_free_mib=gpu_free >> 20 if device == "cuda" else None,
                cuda_total_mib=gpu_total >> 20 if device == "cuda" else None)


def weight_mib(directory, components, width):
    """Count parameter elements from headers, without loading any tensors."""
    from safetensors import safe_open
    count = 0
    for component in components:
        files = list((directory / component).glob("*.safetensors"))
        if not files:
            raise ValueError("No weights for " + component)
        for path in files:
            with safe_open(str(path), framework="pt", device="cpu") as f:
                count += sum(math.prod(f.get_slice(key).get_shape()) for key in f.keys())
    return math.ceil(count * width / 1048576)


def capacity(mem, minimum_ram, minimum_vram=None):
    """Stable eligibility only. Unified memory is counted once."""
    reasons = []
    total = mem.get("ram_mib")
    vram = mem.get("cuda_total_mib")
    if total is not None and total < minimum_ram:
        reasons.append(f"Need {minimum_ram} MiB total RAM, device has {total} MiB")
    if minimum_vram is not None and vram is not None and vram < minimum_vram:
        reasons.append(f"Need {minimum_vram} MiB total VRAM, device has {vram} MiB")
    known = total is not None and (minimum_vram is None or vram is not None)
    compatible = False if reasons else (True if known else None)
    return dict(hardware_compatible=compatible,
                hardware_blockers=reasons, minimum_ram_mib=minimum_ram,
                minimum_vram_mib=minimum_vram)


def readiness(device, mem, fit, need):
    """Check live pressure separately, immediately before a worker can run."""
    pressure = mem["pressure"]
    kernel = mem.get("kernel_available_mib")
    available = kernel if device == "mps" and pressure == "normal" and kernel is not None else mem["available_mib"]
    pending = []
    if not fit["hardware_blockers"]:
        if pressure in ("warning", "critical"):
            pending.append("macOS memory pressure is " + pressure + ". Wait until normal.")
        if available < need:
            pending.append(f"Estimated {need} MiB required ({need-available} MiB more)")
        gpu_need = fit["minimum_vram_mib"]
        if gpu_need is not None and mem["cuda_free_mib"] < gpu_need:
            pending.append(f"Need {gpu_need} MiB free CUDA memory")
    return dict(**fit, budget_mib=available, required_mib=need, memory_blockers=pending,
                blockers=fit["hardware_blockers"] + pending)


def plan(device, mem, weights, compact, small=True):
    # Total capacity determines eligibility. A compact Mac can also run a
    # nine-frame small trial. Live headroom only controls execution.
    gpu_need = None
    if device == "mps":
        standard = max(8200, weights + 2048)
    elif device == "cuda":
        standard = max(4096, weights + 2504)
        gpu_need = 2400 if compact else weights + 1024
    else:
        standard = max(3072, weights + 3328)
    can_shrink = device == "mps" and compact and small
    minimum = max(5120, weights + 1280) if can_shrink else standard
    fit = capacity(mem, minimum, gpu_need)
    live = readiness(device, mem, fit, standard)
    limited = can_shrink and mem["pressure"] == "normal" and live["budget_mib"] < standard
    if limited:
        live = readiness(device, mem, fit, minimum)
    return dict(profile="small-trial" if limited else "standard",
                preview_size=[256,160] if limited else [320,192],
                weight_estimate_mib=weights, **live)


def assess(directory, device, mem, small=True):
    installed = (directory / "model_index.json").is_file()
    compact = not installed or (directory / "studio-compact.json").is_file()
    components = ["transformer", "vae"] + ([] if compact else ["text_encoder"])
    if (directory / "audio_vae").is_dir():
        components += ["audio_vae", "connectors", "vocoder"]
    width = 4 if device == "cpu" else 2
    # The compact transformer + VAE measured ~6047 MiB at two bytes per element.
    # Only this estimate is used before provisioning. Recalculate on every local probe.
    weights = weight_mib(directory, components, width) if installed else 3024 * width
    if installed and device == "cuda" and not compact and (directory / "studio-source.json").is_file():
        # These adapters explicitly offload the full pipeline layer by layer.
        # Keep the host test; do not also demand that every weight fit in VRAM.
        from tools.video_catalog import entry
        model = entry(directory.name)
        if model and model["adapter"] in ("wan", "ltx2"):
            host, gpu = model["devices"]["cuda"]
            need = max(host, weights + 2504)
            return dict(profile="cuda-stream", preview_size=model.get("preview_size", [320,192]), weight_estimate_mib=weights,
                        **readiness(device, mem, capacity(mem, need, gpu), need))
    return plan(device, mem, weights, compact, small)


class MemoryDeferred(ValueError):
    """Host or GPU memory is temporarily busy."""


def enforce(result):
    if result["hardware_blockers"]:
        raise ValueError(", ".join(result["hardware_blockers"]))
    if result["memory_blockers"]:
        raise MemoryDeferred("Memory deferred: " + ", ".join(result["memory_blockers"]))


# The CLI passes one monotonic deadline to its subprocesses. It is an execution
# setting, not a model or take property, and does not alter admission thresholds.
WAIT_DEADLINE = "STUDIO_VIDEO_MEMORY_DEADLINE"


@contextmanager
def memory_deadline(deadline):
    previous = os.environ.pop(WAIT_DEADLINE, None)
    if deadline is not None:
        os.environ[WAIT_DEADLINE] = str(deadline)
    try:
        yield
    finally:
        os.environ.pop(WAIT_DEADLINE, None)
        if previous is not None:
            os.environ[WAIT_DEADLINE] = previous


def wait_for_memory(probe):
    try:
        deadline = float(os.environ.get(WAIT_DEADLINE, "0"))
    except ValueError:
        deadline = 0
    if not math.isfinite(deadline):
        deadline = 0
    started = None
    while True:
        result = probe()
        try:
            enforce(result)
        except MemoryDeferred as exc:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise
            if started is None:
                started = time.monotonic()
                print(f"{exc} Waiting up to {remaining:.0f}s at worker admission.",
                      file=sys.stderr, flush=True)
            time.sleep(min(10, remaining))
            continue
        if started is not None:
            print("Memory available at worker admission.", file=sys.stderr, flush=True)
            print(f"memory_wait_seconds: {time.monotonic()-started:.3f}", file=sys.stderr, flush=True)
        return result


def guard(directory, device, small):
    wait_for_memory(lambda: assess(directory, device, snapshot(device), small))
