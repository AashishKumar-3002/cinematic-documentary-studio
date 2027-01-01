"""Owner-only, one-provider provisioning from reviewed, content-locked recipes."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.request import Request, urlopen

from . import catalog, director
from .options import FinishingOptions
from studio_backend.resources import ExecutionPolicy

LOCK = catalog.ROOT / "generation/finishing.setup.json"
GIB = 1 << 30


def recipes():
    return json.loads(LOCK.read_text())["recipes"]


def device_for(recipe, host):
    gpu = host["gpu"]
    for device, spec in recipe["devices"].items():
        if (host.get("ram_mb") or 0) < spec["total_ram_mib"]:
            continue
        if device == "mps" and not (host["os"] == "Darwin" and host["arch"] == "arm64"
                                     and any(g.get("unified_memory") for g in gpu)):
            continue
        if device == "cuda" and not (host["os"] in ("Windows", "Linux") and
                any(g.get("total_mb", 0) >= spec["min_vram_mib"] for g in gpu)):
            continue
        return device, spec
    return None, {}


def runtime_python(folder):
    return folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def found_bytes(path, asset):
    return asset["bytes"] if path.is_file() and not path.is_symlink() and path.stat().st_size == asset["bytes"] else 0


def recipe_assets(recipe, style):
    if recipe["kind"] == "existing-torch":
        from tools import fidelity_models as fm
        spec = fm.LOCK[fm.family(style)]
        return [(fm.destination(style), dict(name=spec["file"], bytes=spec["bytes"],
                    sha256=spec["sha256"], url=fm.LOCK["release"] + spec["file"]))]
    return [(catalog.home()/"models"/recipe["id"]/a["name"], a) for a in recipe["assets"]]


def plan(style, resource_mode="auto", provider=None, task="restore"):
    host = catalog.machine()
    rows = []
    configured = catalog.discover(style)
    def prefer_light(recipe):
        _,spec=device_for(recipe,host)
        return (resource_mode=="balanced" and not recipe["lightweight"]) or (
            resource_mode=="auto" and (host.get("ram_mb") or 0)<spec.get("auto_preferred_ram_mib",0))
    for recipe in sorted(recipes(),key=lambda x:(prefer_light(x),-x["rank"])):
        if recipe["task"] != task or (provider and recipe["id"] != provider):
            continue
        device, spec = device_for(recipe, host)
        assets = recipe_assets(recipe, style)
        missing = sum(a["bytes"]-found_bytes(p,a) for p,a in assets)
        blocked = []
        if not device:
            blocked.append("No supported device with sufficient total RAM/VRAM")
        if resource_mode == "low" and not recipe["lightweight"]:
            blocked.append("Excluded by low-resource policy")
        if recipe["kind"] == "standalone-cli" and not shutil.which("git"):
            blocked.append("Install Git")
        if not catalog.find_tool("ffmpeg", False) or not catalog.find_tool("ffprobe", False):
            blocked.append("Install FFmpeg and FFprobe")
        if sys.version_info[:2] not in ((3,11),(3,12)):
            blocked.append("Use Python 3.11 or 3.12 for the isolated runtime")
        installed = configured.get(recipe["id"],{}).get("configured",False)
        licenses = recipe.get("licenses")
        if licenses is None:
            from tools import fidelity_models as fm
            licenses = [fm.LOCK["license"]]
        rows.append(dict(id=recipe["id"],task=task,device=device,installed=installed,
            eligible=not blocked,blockers=blocked,model=recipe.get("model") or assets[0][1]["name"],
            download_bytes=missing,weight_bytes=sum(a["bytes"] for _,a in assets),
            runtime_disk_gib=spec.get("runtime_disk_gib"),licenses=licenses,
            assets=[dict(a,reuse_candidate=bool(found_bytes(p,a))) for p,a in assets],
            revision=recipe.get("revision"),lightweight=recipe["lightweight"],
            automatic_preference="deprioritized by resource policy" if prefer_light(recipe) else "normal",
            auto_preferred_ram_mib=spec.get("auto_preferred_ram_mib")))
    # Existing owner-registered workflow/native runtimes can also be qualified by the
    # same setup command without installing anything. Never invent download recipes.
    for row in configured.values():
        if row["runtime"]=="ffmpeg" or row["task"]!=task or (provider and row["id"]!=provider):
            continue
        if row["id"] in {r["id"] for r in rows} or not row["configured"]:
            continue
        policy=ExecutionPolicy(mode="strict",provider=row["id"],resource_mode=resource_mode)
        eligible,reason=catalog.eligible(row,policy,{},style)
        rows.append(dict(id=row["id"],task=task,installed=True,eligible=eligible,
                         blockers=[] if eligible else [reason],device=row["device"],
                         model=row["model"],download_bytes=0,weight_bytes=None,
                         runtime_disk_gib=0,licenses=[],lightweight=row["lightweight"]))
    selected = next((r for r in rows if r["eligible"]),None)
    if selected:
        root=catalog.home()
        while not root.exists():
            root=root.parent
        free=shutil.disk_usage(root).free
        selected.update(free_disk_bytes=free,
                        estimated_required_disk_bytes=0 if selected["installed"] else
                        selected["download_bytes"]+(selected["runtime_disk_gib"]+2)*GIB)
        selected["disk_sufficient"]=free>=selected["estimated_required_disk_bytes"]
    return dict(hardware=host,resource_mode=resource_mode,task=task,selected=selected,recipes=rows,
                other_providers=[dict(id=r["id"],configured=r["configured"],
                    reason="Existing owner runtime/workflow only; no reviewed download recipe")
                    for r in configured.values() if r["task"]==task and r["id"] not in {x["id"] for x in recipes()}
                    and r["runtime"]!="ffmpeg"])


def asset(path, spec):
    if path.exists() or path.is_symlink():
        if found_bytes(path,spec) and catalog.digest(path)==spec["sha256"]:
            return
        raise ValueError(f"Existing file failed verification: {path}; move it aside before retrying")
    path.parent.mkdir(parents=True,exist_ok=True)
    print(f"Downloading {spec['name']} ({spec['bytes']} bytes)",file=sys.stderr,flush=True)
    temp = None
    try:
        with NamedTemporaryFile(dir=path.parent,delete=False) as out:
            temp=Path(out.name)
            with urlopen(Request(spec["url"],headers={"User-Agent":"Rushes finishing setup"}),timeout=120) as response:
                if not response.geturl().startswith("https://"):
                    raise ValueError("Insecure weight redirect")
                size=0
                while chunk:=response.read(1<<20):
                    size+=len(chunk)
                    if size>spec["bytes"]:
                        raise ValueError("Weight exceeded pinned length")
                    out.write(chunk)
        if not found_bytes(temp,spec) or catalog.digest(temp)!=spec["sha256"]:
            raise ValueError("Downloaded weight did not match pinned checksum")
        os.replace(temp,path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def run(*argv,cwd=None,capture=False):
    result=subprocess.run([str(x) for x in argv],cwd=cwd,check=True,text=True,
                          stdout=subprocess.PIPE if capture else None,timeout=3600)
    return result.stdout.strip() if capture else None


def git_source(recipe, root):
    if not root.exists():
        root.parent.mkdir(parents=True,exist_ok=True)
        with TemporaryDirectory(dir=root.parent) as tmp:
            src=Path(tmp)/"source"
            run("git","init",src)
            run("git","-C",src,"fetch","--depth=1",recipe["source"],recipe["revision"])
            run("git","-C",src,"checkout","--detach","FETCH_HEAD")
            if run("git","-C",src,"rev-parse","HEAD",capture=True)!=recipe["revision"]:
                raise ValueError("Unexpected upstream runtime revision")
            src.rename(root)
    if run("git","-C",root,"rev-parse","HEAD",capture=True)!=recipe["revision"] or run(
            "git","-C",root,"status","--porcelain","--untracked-files=no",capture=True):
        raise ValueError("Existing runtime does not match the approved clean revision")


def setup_runtime(recipe, device, root, source=None):
    py=runtime_python(root)
    receipt=root/"rushes-runtime.json"
    expected=dict(recipe=recipe["id"],revision=recipe.get("revision"),device=device,
                  runtime=recipe["runtime"],python=list(sys.version_info[:2]))
    probe=("import torch; "
           "assert " + {"cuda":"torch.cuda.is_available()","mps":"torch.backends.mps.is_available()",
                        "cpu":"True"}[device] + "; import numpy, PIL")
    if source:
        probe+="; import torchvision, gguf, cv2, diffusers, peft, omegaconf"
    if receipt.is_file() and py.is_file():
        if json.loads(receipt.read_text()).get("configuration")!=expected:
            raise ValueError("Existing finishing runtime configuration differs; move the runtime aside")
        run(py,"-c",probe)
        return py,receipt
    if not py.is_file():
        run(sys.executable,"-m","venv",root)
    packages=["torch=="+recipe["runtime"]["torch"]]
    if recipe["runtime"].get("torchvision"):
        packages.append("torchvision=="+recipe["runtime"]["torchvision"])
    index=["--index-url","https://download.pytorch.org/whl/cu128"] if device=="cuda" else (
        ["--index-url","https://download.pytorch.org/whl/cpu"] if device=="cpu" and sys.platform!="darwin" else [])
    run(py,"-m","pip","install",*index,*packages)
    run(py,"-m","pip","install","numpy","Pillow","pydantic>=2.11,<3","psutil")
    if source:
        constraint=root/"rushes-torch-constraints.txt"
        constraint.write_text("\n".join(packages)+"\n")
        run(py,"-m","pip","install","--constraint",constraint,"-r",source/recipe["runtime"]["requirements"])
    run(py,"-m","pip","check")
    run(py,"-c",probe)
    atomic_json(receipt,dict(configuration=expected,packages=run(py,"-m","pip","freeze",capture=True)))
    return py,receipt


def atomic_json(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile(mode="w",dir=path.parent,delete=False) as f:
        json.dump(value,f,indent=2)
        tmp=Path(f.name)
    try:
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def install(recipe, selected, style):
    home=catalog.home().absolute()
    device=selected["device"]
    profile=recipe["devices"][device]
    # Estimate includes independent runtime/dependency wheels, temporary space, and missing assets.
    root=home
    while not root.exists():
        root=root.parent
    existing_runtime=runtime_python(home/"runtimes"/f"{recipe['id']}-{device}").is_file()
    if recipe["kind"]=="existing-torch":
        existing_runtime=existing_runtime or bool(catalog.torch_python())
    reserve=(0 if existing_runtime else profile["runtime_disk_gib"])*GIB
    if shutil.disk_usage(root).free < selected["download_bytes"]+reserve+2*GIB:
        raise ValueError("Insufficient estimated free disk for weights, runtime and temporary files")
    home.mkdir(parents=True,exist_ok=True)
    lock=home/".setup-lock"
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise ValueError(f"Another setup is active (or was interrupted): {lock}") from exc
    try:
        assets=recipe_assets(recipe,style)
        if recipe["kind"]=="existing-torch":
            existing=catalog.torch_python()
            usable=False
            if existing:
                try:
                    run(existing,"-c","import torch, numpy, PIL, pydantic, psutil")
                    usable=True
                except (OSError,subprocess.SubprocessError):
                    pass
            if not usable:
                py,receipt=setup_runtime(recipe,device,home/"runtimes"/f"{recipe['id']}-{device}")
                atomic_json(home/"realesrgan-runtime.json",dict(python=str(py),receipt=str(receipt)))
            for path,spec in assets:
                asset(path,spec)
            return
        source=home/"sources"/(recipe["id"]+"-"+recipe["revision"][:12])
        git_source(recipe,source)
        py,receipt=setup_runtime(recipe,device,home/"runtimes"/f"{recipe['id']}-{device}",source)
        for path,spec in assets:
            asset(path,spec)
        # The generic CLI runtime receives a declarative argument template, not model-specific Python.
        spec=dict(task=recipe["task"],runtime="cli",model=recipe["model"],revision=recipe["revision"],
            python=str(py),script=str(source/recipe["runtime"]["script"]),cwd=str(source),
            weights=[str(p.absolute()) for p,_ in assets],weight_hashes={str(p.absolute()):a["sha256"] for p,a in assets},
            runtime_receipt=str(receipt),source_revision=recipe["revision"],device=device,
            min_ram_mib=profile["min_ram_mib"],total_ram_mib=profile["total_ram_mib"],
            min_vram_mib=profile["min_vram_mib"],env=recipe.get("env",{}),
            argv=[a.replace("{model_dir}",str(assets[0][0].absolute().parent)).replace("{model}",recipe["model"])
                  for a in recipe["argv"]])
        atomic_json(home/"workflows"/(recipe["id"]+".json"),spec)
    finally:
        lock.rmdir()


def register_native(args):
    if args.provider not in ("rife","realesrgan-ncnn") or not args.runtime_path or not args.model_path:
        raise ValueError("Native registration requires --provider rife or realesrgan-ncnn and both paths")
    expected_task="interpolate" if args.provider=="rife" else "restore"
    if args.task!=expected_task:
        raise ValueError(f"Provider requires --task {expected_task}")
    exe=args.runtime_path.expanduser().absolute()
    models=args.model_path.expanduser().absolute()
    if not exe.is_file() or not os.access(exe,os.X_OK) or not models.is_dir():
        raise ValueError("Choose an installed executable and model directory")
    name="realesr-animevideov3" if args.style in ("anime","illustration") else "realesrgan-x4plus"
    names=[p.stem for p in models.glob("*.param") if (models/(p.stem+".bin")).is_file()]
    if not names or (args.provider!="rife" and name not in names):
        raise ValueError("Compatible .param/.bin model pair required")
    result=dict(id=args.provider,binary=str(exe),models=str(models))
    if args.dry_run or not args.reviewed_licenses:
        return dict(status="planned" if args.dry_run else "approval_required",registration=result,
                    reason="Review upstream license and binary provenance")
    atomic_json(catalog.home()/"native"/(args.provider+".json"),result)
    return None


def execute(args):
    if not args.auto and not args.provider:
        raise ValueError("Choose --auto or --provider")
    if args.video and not args.out:
        raise ValueError("--video requires --out")
    if args.video:
        if args.task=="interpolate" and not args.fps:
            raise ValueError("An interpolation benchmark requires an explicit target --fps")
        if not args.video.is_file() or args.out.exists():
            raise ValueError("Provide an existing video and a fresh output directory")
        # Validate settings before any network or installation action.
        FinishingOptions(style=args.style,resolution=args.resolution,fps=args.fps,
                         window_frames=args.window_frames,overlap=args.overlap)
    if getattr(args,"runtime_path",None) or getattr(args,"model_path",None):
        result=register_native(args)
        if result:
            return result
    report=plan(args.style,args.resource_mode,args.provider,args.task)
    selected=report["selected"]
    report["status"]="planned" if selected else "blocked"
    if not selected or args.dry_run:
        return report
    if not args.reviewed_licenses:
        report.update(status="approval_required",reason="Review listed licenses, then pass --reviewed-licenses")
        return report
    recipe=next((r for r in recipes() if r["id"]==selected["id"]),None)
    if not selected["installed"]:
        if not recipe:
            raise ValueError("Provider has no approved installation recipe")
        install(recipe,selected,args.style)
    if not catalog.discover(args.style,hashes=True).get(selected["id"],{}).get("configured"):
        raise ValueError("Provisioned provider was not discovered; inspect owner configuration")
    report.update(status="installed",qualification="pending")
    if args.video:
        policy=ExecutionPolicy(mode="strict",provider=selected["id"],resource_mode=args.resource_mode)
        options=FinishingOptions(style=args.style,resolution=args.resolution,fps=args.fps,
            upscaler=policy if args.task=="restore" else ExecutionPolicy(mode="strict",provider="lanczos"),
            interpolator=policy if args.task=="interpolate" else ExecutionPolicy(mode="strict",provider="preserve"),
            cadence="smooth" if args.task=="interpolate" else "preserve",
            window_frames=args.window_frames,overlap=args.overlap,compare=True)
        result=director.finish(args.video,args.out,options)
        report.update(benchmark=result["status"],report=str(args.out/"finish.json"))
        if result["status"]=="failed":
            report.update(status="benchmark_failed",reason=result.get("reason"))
            if result.get("attempts"):
                report["last_attempt"]=result["attempts"][-1]
        else:
            try:
                report.update(qualification="technical_pin",pins=director.qualify(result,options))
            except ValueError as exc:
                report.update(status="needs_review",reason=str(exc))
    return report
