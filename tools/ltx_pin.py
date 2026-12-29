"""Local LTX defaults. A pin records a measured configuration, never free RAM."""
import json
import hashlib
import subprocess
import os
import platform
import tempfile
from importlib.metadata import version
from pathlib import Path
from tools import video_catalog as catalog


def runtime():
    import torch
    device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    import psutil
    gpu = torch.cuda.get_device_name() if device == "cuda" else platform.processor()
    if device == "mps":
        try:
            gpu = subprocess.check_output(["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"],
                                          text=True, timeout=2, stderr=subprocess.DEVNULL).strip() or gpu
        except (OSError, subprocess.SubprocessError):
            pass
    return dict(os=platform.system(), arch=platform.machine(), device=device,
                gpu=gpu, memory_gib=round(psutil.virtual_memory().total / 2**30),
                vram_mib=torch.cuda.get_device_properties(0).total_memory >> 20 if device=="cuda" else None,
                torch=str(torch.__version__), diffusers=version("diffusers"), transformers=version("transformers"))


def pin_path(root, system=None, role=catalog.DEFAULT_ROLE):
    system = runtime() if system is None else system
    identity = json.dumps(system if role == catalog.DEFAULT_ROLE else [system, role], sort_keys=True).encode()
    return root / (".ltx-pin-" + hashlib.sha256(identity).hexdigest()[:20] + ".json")


def save(root, report, receipt, system):
    job = receipt["job"]
    take = job["take"]
    model = receipt["model"]
    role = report.get("role", catalog.DEFAULT_ROLE)
    spec = catalog.load()["roles"][role]
    if (take.get("role", catalog.DEFAULT_ROLE) != role
            or (spec.get("audio") and not report.get("audio", {}).get("verified"))
            or (spec["task"] == "image-to-video" and
                (not take.get("first") or not report.get("conditioning", {}).get("verified")))
            or report.get("bits", 0) != take.get("bits", 0)):
        raise ValueError("Benchmark task or precision mismatch")
    if (report.get("exit_code") != 0 or report.get("blockers") or
            receipt["device"] != system["device"] or take["device"] != system["device"] or
            take["model"] != model["name"] or not model.get("sha256") or
            report.get("failure_kind") or report.get("visual", {}).get("rejection") or
            job["frames"] not in (9, 25) or job["frames"] != report.get("benchmark_frames", 9) or
            str(job["frames"]) != str((report.get("stream") or {}).get("nb_read_frames")) or
            take["chunk"] != job["frames"] or take["steps"] != report.get("steps", take["steps"]) or
            take.get("precision", "auto") != report.get("precision", "auto") or
            job["size"] != report.get("preview_size", [320, 192]) or not report.get("stream")):
        raise ValueError("Benchmark evidence mismatch. Existing pin preserved.")
    data = dict(system=system, role=role, bits=take.get("bits", 0), backend=model.get("backend"),
                revisions=model.get("revisions"), model=model["name"], sha256=model["sha256"],
                size=job["size"], peak_mib=report.get("sampled_tree_peak_mib", report.get("sampled_parent_peak_mib")),
                frames=job["frames"], precision=take.get("precision", "auto"),
                chunk=take["chunk"], steps=take["steps"], seconds=report["seconds"])
    if spec["task"] == "image-to-video":
        data["conditioning"] = report["conditioning"]
    with tempfile.NamedTemporaryFile(mode="w", dir=root, delete=False) as temp:
        json.dump(data, temp, indent=2)
    try:
        os.replace(temp.name, pin_path(root, system, role))
    finally:
        Path(temp.name).unlink(missing_ok=True)
    return data["model"]


def resolve(root, take):
    if take.get("model") not in (None, "auto"):
        return take, None
    system = runtime()
    role = take.get("role", catalog.DEFAULT_ROLE)
    path = pin_path(root, system, role)
    if not path.is_file():
        raise ValueError("No local LTX default. Run benchmark --pin or specify a model.")
    pin = json.loads(path.read_text(encoding="utf8"))
    if pin.get("role", catalog.DEFAULT_ROLE) != role or (take.get("bits") and pin.get("bits") != take["bits"]):
        raise ValueError("Requested role or quantization has no matching pin. Run auto --refresh.")
    if (catalog.load()["roles"][role]["task"] == "image-to-video"
            and not pin.get("conditioning", {}).get("verified")):
        raise ValueError("Image pin predates reference validation. Run auto again.")
    if pin["system"] != system:
        raise ValueError("Runtime or hardware changed. Run benchmark --pin again.")
    device = pin["system"]["device"]
    if take.get("device", "auto") not in ("auto", device) or take.get("int8"):
        raise ValueError("Pinned settings conflict. Specify an explicit model to override.")
    result = dict(chunk=pin["chunk"], steps=pin["steps"], role=role)
    if pin.get("precision", "auto") != "auto":
        result["precision"] = pin["precision"]
    result.update(take, model=pin["model"], device=device)
    if pin.get("bits"):
        result["bits"] = pin["bits"]
    return result, pin["sha256"]
