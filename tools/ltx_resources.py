"""Local capacity estimates for the LTX adapter. No quotas or network activity."""
import platform
import subprocess
import math


def mac_value(name):
    try:
        return int(subprocess.check_output(
            ["/usr/sbin/sysctl", "-n", name], timeout=2, stderr=subprocess.DEVNULL))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def snapshot(device):
    import psutil
    import torch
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
    return dict(ram_mib=total, available_mib=raw, kernel_available_mib=kernel,
                pressure=pressure, swap_used_mib=psutil.swap_memory().used >> 20,
                cuda_free_mib=torch.cuda.mem_get_info()[0] >> 20 if device == "cuda" else None)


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


def plan(device, mem, weights, compact, small=True):
    raw = mem["available_mib"]
    kernel = mem["kernel_available_mib"]
    pressure = mem["pressure"]
    available = kernel if device == "mps" and pressure == "normal" and kernel is not None else raw
    limited = device == "mps" and compact and small and pressure == "normal" and available < 8200
    # Trial budgets include headroom for activations, framework and transient allocations.
    if limited:
        need = max(5120, weights + 1280)
    elif device == "mps":
        need = max(8200, weights + 2048)
    elif device == "cuda":
        need = max(4096, weights + 2504)
    else:
        need = max(3072, weights + 3328)
    issues = []
    if pressure in ("warning", "critical"):
        issues.append("macOS memory pressure is " + pressure + ". Wait until normal.")
    if available < need:
        issues.append(f"Estimated {need} MiB required ({need-available} MiB more)")
    if device == "cuda":
        gpu_need = 2400 if compact else weights + 1024
        if mem["cuda_free_mib"] < gpu_need:
            issues.append(f"Need {gpu_need} MiB free CUDA memory")
    return dict(profile="small-trial" if limited else "standard",
                preview_size=[256,160] if limited else [320,192], weight_estimate_mib=weights,
                budget_mib=available, required_mib=need, blockers=issues)


def assess(directory, device, mem, small=True):
    installed = (directory / "model_index.json").is_file()
    compact = not installed or (directory / "studio-compact.json").is_file()
    components = ["transformer", "vae"] + ([] if compact else ["text_encoder"])
    width = 4 if device == "cpu" else 2
    # The compact transformer + VAE measured ~6047 MiB at two bytes per element.
    # Only this estimate is used before provisioning. Recalculate on every local probe.
    weights = weight_mib(directory, components, width) if installed else 3024 * width
    return plan(device, mem, weights, compact, small)


def guard(directory, device, small):
    result = assess(directory, device, snapshot(device), small)
    if result["blockers"]:
        raise ValueError(", ".join(result["blockers"]))
