"""Local LTX defaults. A pin records a measured configuration, never free RAM."""
import json
import os
import platform
import tempfile
from importlib.metadata import version
from pathlib import Path


def runtime():
    import torch
    device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    return dict(os=platform.system(), arch=platform.machine(), device=device,
                gpu=torch.cuda.get_device_name() if device == "cuda" else platform.processor(),
                torch=str(torch.__version__), diffusers=version("diffusers"), transformers=version("transformers"))


def save(root, report, receipt, system):
    job = receipt["job"]
    take = job["take"]
    model = receipt["model"]
    if (report.get("exit_code") != 0 or report.get("blockers") or
            receipt["device"] != system["device"] or take["device"] != system["device"] or
            take["model"] != model["name"] or not model.get("sha256") or
            job["frames"] != 9 or job["size"] != [320, 192] or not report.get("stream")):
        raise ValueError("Benchmark evidence mismatch. Existing pin preserved.")
    data = dict(system=system, model=model["name"], sha256=model["sha256"],
                chunk=take["chunk"], steps=take["steps"], seconds=report["seconds"])
    with tempfile.NamedTemporaryFile(mode="w", dir=root, delete=False) as temp:
        json.dump(data, temp, indent=2)
    try:
        os.replace(temp.name, root / ".ltx-pin.json")
    finally:
        Path(temp.name).unlink(missing_ok=True)
    return data["model"]


def resolve(root, take):
    if take.get("model") not in (None, "auto"):
        return take, None
    path = root / ".ltx-pin.json"
    if not path.is_file():
        raise ValueError("No local LTX default. Run benchmark --pin or specify a model.")
    pin = json.loads(path.read_text(encoding="utf8"))
    if pin["system"] != runtime():
        raise ValueError("Runtime or hardware changed. Run benchmark --pin again.")
    device = pin["system"]["device"]
    if take.get("device", "auto") not in ("auto", device) or take.get("int8"):
        raise ValueError("Pinned settings conflict. Specify an explicit model to override.")
    result = dict(chunk=pin["chunk"], steps=pin["steps"])
    result.update(take, model=pin["model"], device=device)
    return result, pin["sha256"]
