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
SETUP_LOCK = ROOT / "generation/finishing.setup.json"


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def home():
    return Path(os.getenv("RUSHES_FINISH_CACHE", Path.home()/".studio"/"finishing")).expanduser().absolute()


def machine():
    info = hardware(ROOT)
    return dict(os=info["os"], arch=info["arch"], ram_mb=info["ram_mb"],
                gpu=[{k:v for k,v in d.items() if k != "free_mb"} for d in info["gpu"]])


def binary(env, name):
    return shutil.which(os.getenv(env) or name)



def native_paths(name, binary_env, models_env, default_binary, default_models):
    # Environment overrides remain explicit owner preferences.
    try:
        local=json.loads((home()/"native"/(name+".json")).read_text())
    except (OSError,ValueError):
        local={}
    exe=binary(binary_env,local.get("binary",default_binary))
    model=Path(os.getenv(models_env) or local.get("models") or
               (str(Path(exe).parent/default_models) if exe else ".")).expanduser()
    return exe,model

def torch_python():
    explicit = os.getenv("RUSHES_REALESRGAN_PYTHON")
    if explicit:
        return str(Path(explicit).expanduser().absolute()) if Path(explicit).expanduser().is_file() else None
    try:
        managed=json.loads((home()/"realesrgan-runtime.json").read_text())
        if Path(managed["python"]).is_file() and Path(managed["receipt"]).is_file():
            return managed["python"]
    except (OSError,ValueError,KeyError,TypeError):
        pass
    from studio_backend.adapters.registry import video_python
    from importlib.util import find_spec
    local = video_python(ROOT)
    return str(local) if local else sys.executable if find_spec("torch") else None


def model_files(folder):
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix in (".bin", ".param")) if folder.is_dir() else []


def workflows():
    """Owner-local manifests. Agent requests can only select their registered slug."""
    root = os.getenv("RUSHES_FINISH_WORKFLOWS")
    roots=[home()/"workflows"]
    if root:
        roots.append(Path(root).expanduser())
    rows = {}
    for path in (p for directory in roots for p in sorted(directory.glob("*.json"))):
        if path.is_symlink() or path.stat().st_size > 2**20 or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", path.stem):
            continue
        try:
            data = json.loads(path.read_text())
            if data["task"] not in ("restore","interpolate") or data["runtime"] not in ("comfy", "worker", "cli"):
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
                if data["runtime"]=="cli":
                    import string
                    allowed={"input","output","width","height","short_edge","long_edge","fps","frames"}
                    args=data["argv"]
                    if not isinstance(args,list) or not args or len(args)>128 or not all(isinstance(a,str) for a in args):
                        raise ValueError("Invalid CLI template")
                    fields=set()
                    for a in args:
                        for _,field,fmt,conversion in string.Formatter().parse(a):
                            if field is not None:
                                if field not in allowed or fmt or conversion:
                                    raise ValueError("Unsupported CLI binding")
                                fields.add(field)
                    if not {"input","output"}<=fields or not Path(data["cwd"]).expanduser().is_dir():
                        raise ValueError("Missing CLI bindings or working directory")
                    if data.get("env") and (not isinstance(data["env"],dict) or not all(
                            isinstance(k,str) and isinstance(v,str) for k,v in data["env"].items())):
                        raise ValueError("Invalid CLI environment")
                    if data.get("weight_hashes") and set(data["weights"])!=set(data["weight_hashes"]):
                        raise ValueError("Missing weight checksums")
                    if data.get("runtime_receipt") and not Path(data["runtime_receipt"]).is_file():
                        raise ValueError("Missing runtime receipt")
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


def managed_profiles(name, data, path, host):
    """Only apply reviewed recipe profiles to an unchanged managed installation.

    Older manifests remain on disk untouched. Custom CLI templates and external
    workflows keep their owner-selected settings.
    """
    if path != home()/"workflows"/(name+".json") or data["runtime"] != "cli":
        return []
    recipe = next((r for r in json.loads(SETUP_LOCK.read_text())["recipes"]
                   if r["id"] == name and r.get("execution_profiles")), None)
    if recipe is None or data.get("revision") != recipe["revision"]:
        return []
    source = home()/ "sources"/(name+"-"+recipe["revision"][:12])
    model_dir = home()/ "models"/name
    base_args = [a.replace("{model_dir}",str(model_dir)).replace("{model}",recipe["model"])
                 for a in recipe["argv"]]
    weights = {str(model_dir/a["name"]):a["sha256"] for a in recipe["assets"]}
    if (data.get("source_revision") != recipe["revision"] or data.get("model") != recipe["model"]
            or data.get("cwd") != str(source) or data.get("script") != str(source/recipe["runtime"]["script"])
            or data.get("weight_hashes") != weights or data.get("argv") != base_args
            or data.get("env",{}) != recipe.get("env",{})):
        return []
    profiles=[]
    ram=host.get("ram_mb") or 0
    for item in recipe["execution_profiles"]:
        if item["device"] != data["device"] or not 0 < ram <= item["max_ram_mib"]:
            continue
        args = base_args.copy()
        for flag,value in item["argv_overrides"].items():
            if args.count(flag)!=1 or args.index(flag)+1>=len(args):
                raise ValueError("Invalid locked finishing profile override")
            args[args.index(flag)+1]=value
        profiles.append((item["id"],dict(data,argv=args),item.get("retry_on_oom",False)))
    return profiles


def profiles(row):
    """The primary and (if provided) one reviewed lower-memory variant."""
    return [row, row["oom_fallback"]] if row.get("oom_fallback") else [row]


def preferred_profile(row, style, scope):
    return next((r for r in profiles(row) if qualified(r,style,scope)),row)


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
    try:
        receipt=json.loads((home()/"realesrgan-runtime.json").read_text())
        if rows["realesrgan"]["configured"] and receipt["python"]==py and Path(receipt["receipt"]).is_file():
            rows["realesrgan"]["files"].append(receipt["receipt"])
    except (ValueError,OSError,KeyError,TypeError):
        pass
    exe,models = native_paths("realesrgan-ncnn","RUSHES_REALESRGAN_BINARY","RUSHES_REALESRGAN_MODELS",
                              "realesrgan-ncnn-vulkan","models")
    name = "realesr-animevideov3" if fm.family(style)=="anime" else "realesrgan-x4plus"
    files = [models/(name+ext) for ext in (".bin",".param")]
    rows["realesrgan-ncnn"].update(configured=bool(exe and all(p.is_file() for p in files)), binary=exe,
                                  models=str(models), model=name, files=[exe,*map(str,files)] if exe and all(p.is_file() for p in files) else [], device="vulkan")
    exe,models = native_paths("rife","RUSHES_RIFE_BINARY","RUSHES_RIFE_MODEL","rife-ncnn-vulkan","rife-v4.6")
    files = model_files(models) if exe else []
    rows["rife"].update(configured=bool(exe and files), binary=exe, models=str(models), model=models.name,
                        files=[exe,*map(str,files)] if exe and files else [], device="vulkan")
    host=machine()
    for name,(data,path) in workflows().items():
        row = rows.get(name, dict(id=name,task=data["task"],runtime="local-workflow",rank=80,lightweight=False))
        if row["runtime"] != "local-workflow" or row["task"] != data["task"]:
            continue
        files = [str(path), *[str(Path(x).expanduser()) for x in data["weights"]]]
        if data["runtime"] in ("worker","cli"):
            files += [str(Path(data[k]).expanduser()) for k in ("python","script")]
        if data.get("runtime_receipt"):
            files.append(data["runtime_receipt"])
        rows[name] = dict(row, configured=True, workflow=data, files=files, device=data["device"],
                          model=data["model"], revision=data["revision"])
        variants=managed_profiles(name,data,path,host)
        if variants:
            primary=[dict(rows[name],memory_profile=profile,workflow=workflow)
                     for profile,workflow,retry in variants if not retry]
            fallback=[dict(rows[name],memory_profile=profile,workflow=workflow)
                      for profile,workflow,retry in variants if retry]
            if len(primary)!=1 or len(fallback)>1:
                raise ValueError("Invalid locked finishing profile sequence")
            rows[name]=primary[0]
            if fallback:
                rows[name]["oom_fallback"]=fallback[0]
                rows[name]["oom_retry_profile"]=fallback[0]["memory_profile"]
    for row in rows.values():
        row["reason"] = "Local resources found; execution not yet qualified" if row["configured"] else (
            "Register local workflow and weights" if row["runtime"]=="local-workflow" else "Install or configure the local runtime/weights")
        if row.get("oom_fallback"):
            row["oom_fallback"]["reason"]=row["reason"]
        if hashes and row["configured"]:
            try:
                data=row.get("workflow",{})
                if data.get("source_revision"):
                    source=data["cwd"]
                    result=subprocess.run(["git","-C",source,"rev-parse","HEAD"],capture_output=True,text=True,check=True,timeout=15)
                    status=subprocess.run(["git","-C",source,"status","--porcelain","--untracked-files=no"],capture_output=True,text=True,check=True,timeout=15)
                    if result.stdout.strip()!=data["source_revision"] or status.stdout.strip():
                        raise ValueError("Modified upstream runtime")
                hs=[digest(p) for p in row["files"]]
                if row["id"]=="realesrgan" and hs[1]!=row["revision"]:
                    raise ValueError("Changed Real-ESRGAN checkpoint")
                expected=data.get("weight_hashes",{})
                if any(hs[row["files"].index(p)]!=h for p,h in expected.items()):
                    raise ValueError("Changed weight")
                for variant in profiles(row):
                    variant["fingerprint"] = identity([hs,variant["memory_profile"],variant["workflow"]["argv"]]) if "memory_profile" in variant else identity(hs)
            except (OSError, ValueError, subprocess.SubprocessError):
                row.update(configured=False, reason="Unable to verify local resources")
                row.pop("oom_fallback",None)
    return rows


def public(row):
    # No machine-local paths, code or graph bodies in agent discovery.
    return {k:v for k,v in row.items() if k not in ("files","workflow","binary","models","python","oom_fallback")}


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
        if (host.get("ram_mb") or 0)<data.get("total_ram_mib",data["min_ram_mib"]):
            return False,"Total host RAM below registered recipe"
        if data["device"]=="mps" and (host["os"]!="Darwin" or host["arch"]!="arm64"):
            return False,"MPS requires Apple platform"
        if data["device"]=="cuda" and not any(g.get("total_mb",0)>=data["min_vram_mib"] for g in host["gpu"]):
            return False,"Total CUDA VRAM below registered recipe"
    explicit=policy.provider==row["id"] and policy.mode in ("strict","prefer")
    if not row["lightweight"] and not explicit and not any(qualified(r,style,scope) for r in profiles(row)):
        return False,"Run an explicit technical benchmark and pin this scope first"
    return True,"Eligible; live admission still required"
