"""Discover local providers and technical qualifications; never download for a job."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

from tools.studio_runtime import ROOT, find_tool
from tools.shot_engines import hardware

CATALOG = ROOT / "generation/finishing.catalog.json"


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def home():
    return Path(os.getenv("RUSHES_FINISH_CACHE", Path.home()/".studio"/"finishing")).expanduser()


def machine():
    info = hardware(ROOT)
    return dict(os=info["os"], arch=info["arch"], ram_mb=info["ram_mb"],
                gpu=[{k:v for k,v in d.items() if k != "free_mb"} for d in info["gpu"]])


def binary(env, name):
    return shutil.which(os.getenv(env) or name)


def torch_python():
    explicit = os.getenv("RUSHES_REALESRGAN_PYTHON")
    if explicit:
        return str(Path(explicit).expanduser().resolve()) if Path(explicit).expanduser().is_file() else None
    from studio_backend.adapters.registry import video_python
    from importlib.util import find_spec
    local = video_python(ROOT)
    return str(local) if local else sys.executable if find_spec("torch") else None


def model_files(folder):
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix in (".bin", ".param")) if folder.is_dir() else []


def workflows():
    """Owner-local manifests. Agent requests can only select their registered slug."""
    root = os.getenv("RUSHES_FINISH_WORKFLOWS")
    if not root:
        return {}
    rows = {}
    for path in sorted(Path(root).expanduser().glob("*.json")):
        if path.is_symlink() or path.stat().st_size > 2**20 or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", path.stem):
            continue
        try:
            data = json.loads(path.read_text())
            if data["task"] not in ("restore","interpolate") or data["runtime"] not in ("comfy", "worker"):
                raise ValueError("Unsupported finishing workflow")
            if not isinstance(data["model"], str) or not isinstance(data["revision"], str) or not data["revision"]:
                raise ValueError("Missing revision")
            if not data.get("weights") or not all(Path(p).expanduser().is_file() for p in data["weights"]):
                raise ValueError("Missing local weights")
            if data["runtime"] == "comfy":
                fields = data["bindings"]
                if not {"video", "width", "height"} <= fields.keys() or set(fields)-{"video","width","height","fps","frames"}:
                    raise ValueError("Expected video/size bindings")
                used = set()
                for node, field in fields.values():
                    if field not in data["graph"][node]["inputs"] or (node, field) in used:
                        raise ValueError("Invalid graph binding")
                    used.add((node, field))
                if data["output"] not in data["graph"]:
                    raise ValueError("Unknown output node")
            else:
                if not all(Path(data[k]).expanduser().is_file() for k in ("python", "script")):
                    raise ValueError("Missing worker executable or script")
            if data.get("device") not in ("cpu","mps","cuda"):
                raise ValueError("Declare execution device")
            if type(data.get("min_ram_mib")) is not int or data["min_ram_mib"] < 1024:
                raise ValueError("Declare minimum RAM")
            if data["device"]=="cuda" and (type(data.get("min_vram_mib")) is not int or data["min_vram_mib"]<1024):
                raise ValueError("Declare minimum VRAM")
            rows[path.stem] = (data, path)
        except (ValueError, TypeError, KeyError, OSError, AttributeError):
            continue
    return rows


def discover(style="general", *, hashes=False):
    rows = {r["id"]:dict(r, configured=False, lightweight=r.get("lightweight",False))
            for r in json.loads(CATALOG.read_text())["models"]}
    ff = find_tool("ffmpeg", False)
    for name in ("preserve","lanczos","optical-flow"):
        rows[name].update(configured=bool(ff), files=[ff] if ff else [], device="cpu")
    if ff:
        filters = subprocess.run([ff,"-hide_banner","-filters"], capture_output=True, text=True, timeout=15)
        rows["optical-flow"]["configured"] = "minterpolate" in filters.stdout
    from tools import fidelity_models as fm
    model = fm.destination(style)
    py = torch_python()
    rows["realesrgan"].update(configured=bool(py and model.is_file()), python=py,
                             files=[py,str(model)] if py and model.is_file() else [], device="auto",
                             model=fm.LOCK[fm.family(style)]["file"], revision=fm.LOCK[fm.family(style)]["sha256"])
    exe = binary("RUSHES_REALESRGAN_BINARY","realesrgan-ncnn-vulkan")
    models = Path(os.getenv("RUSHES_REALESRGAN_MODELS", str(Path(exe).parent/"models") if exe else ".")).expanduser()
    name = "realesr-animevideov3" if fm.family(style)=="anime" else "realesrgan-x4plus"
    files = [models/(name+ext) for ext in (".bin",".param")]
    rows["realesrgan-ncnn"].update(configured=bool(exe and all(p.is_file() for p in files)), binary=exe,
                                  models=str(models), model=name, files=[exe,*map(str,files)] if exe and all(p.is_file() for p in files) else [], device="vulkan")
    exe = binary("RUSHES_RIFE_BINARY","rife-ncnn-vulkan")
    models = Path(os.getenv("RUSHES_RIFE_MODEL", str(Path(exe).parent/"rife-v4.6") if exe else ".")).expanduser()
    files = model_files(models) if exe else []
    rows["rife"].update(configured=bool(exe and files), binary=exe, models=str(models), model=models.name,
                        files=[exe,*map(str,files)] if exe and files else [], device="vulkan")
    for name,(data,path) in workflows().items():
        row = rows.get(name, dict(id=name,task=data["task"],runtime="local-workflow",rank=80,lightweight=False))
        if row["runtime"] != "local-workflow" or row["task"] != data["task"]:
            continue
        files = [str(path), *[str(Path(x).expanduser()) for x in data["weights"]]]
        if data["runtime"]=="worker":
            files += [str(Path(data[k]).expanduser()) for k in ("python","script")]
        rows[name] = dict(row, configured=True, workflow=data, files=files, device=data["device"],
                          model=data["model"], revision=data["revision"])
    for row in rows.values():
        row["reason"] = "Local resources found; execution not yet qualified" if row["configured"] else (
            "Register local workflow and weights" if row["runtime"]=="local-workflow" else "Install or configure the local runtime/weights")
        if hashes and row["configured"]:
            try:
                row["fingerprint"] = identity([digest(p) for p in row["files"]])
            except OSError:
                row.update(configured=False, reason="Unable to hash local resources")
    return rows


def public(row):
    # No machine-local paths, code or graph bodies in agent discovery.
    return {k:v for k,v in row.items() if k not in ("files","workflow","binary","models","python")}


def pin_path(row, style, scope):
    key = identity(dict(provider=row["id"], machine=machine(), style=style,
                        fingerprint=row["fingerprint"], scope=scope))
    return home()/("pin-"+key+".json")


def qualified(row, style, scope):
    if not row.get("fingerprint"):
        return False
    path = pin_path(row,style,scope)
    try:
        record = json.loads(path.read_text())
        return record["verified"] is True and record["scope"] == scope and record["fingerprint"] == row["fingerprint"]
    except (ValueError,OSError,KeyError):
        return False


def pin(row, style, scope, evidence):
    path = pin_path(row,style,scope)
    path.parent.mkdir(parents=True, exist_ok=True)
    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(dict(verified=True, scope=scope, fingerprint=row["fingerprint"], evidence=evidence),f)
        tmp=Path(f.name)
    try:
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def eligible(row, policy, scope, style):
    if not row["configured"]:
        return False, row["reason"]
    if policy.resource_mode=="low" and not row["lightweight"]:
        return False,"Explicit low-resource policy"
    data=row.get("workflow")
    if data:
        host=machine()
        if (host.get("ram_mb") or 0)<data["min_ram_mib"]:
            return False,"Total host RAM below registered recipe"
        if data["device"]=="mps" and host["os"]!="Darwin":
            return False,"MPS requires Apple platform"
        if data["device"]=="cuda" and not any(g.get("total_mb",0)>=data["min_vram_mib"] for g in host["gpu"]):
            return False,"Total CUDA VRAM below registered recipe"
    explicit=policy.provider==row["id"] and policy.mode in ("strict","prefer")
    if not row["lightweight"] and not explicit and not qualified(row,style,scope):
        return False,"Run an explicit technical benchmark and pin this scope first"
    return True,"Eligible; live admission still required"
