"""Optional local production tools. Run from any directory with Python 3.11+."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import urllib.request
import venv

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache" / "video-tools"
SOURCES = json.loads((ROOT / "tools/video-sources.json").read_text())
WIN = os.name == "nt"
LITE = CACHE / "3d-animator-lite/skills/3d-animator-lite"
NPM = "npm.cmd" if WIN else "npm"
VOICE = "en_US-lessac-medium"
USER_AGENT = "Rushes-Cinematic-Documentary-Studio/1.0"


def environment():
    env = os.environ.copy()
    for name, path in {
        "UV_CACHE_DIR": ".cache/uv", "PIP_CACHE_DIR": ".cache/pip",
        "HF_HOME": ".cache/huggingface", "TORCH_HOME": ".cache/video-tools/torch",
        "HY3DGEN_MODELS": ".cache/video-tools/weights", "AGNES_CONFIG_DIR": ".cache/video-tools/agnes-config",
        "BLENDER_USER_RESOURCES": ".cache/video-tools/blender-profile",
        "BLENDER_USER_CONFIG": ".cache/video-tools/blender-profile/config",
        "BLENDER_USER_SCRIPTS": ".cache/video-tools/blender-profile/scripts",
        "PLAYWRIGHT_BROWSERS_PATH": ".cache/playwright", "npm_config_cache": ".cache/npm",
        "TMP": ".cache/tmp", "TEMP": ".cache/tmp", "TMPDIR": ".cache/tmp",
        "MPLCONFIGDIR": ".cache/video-tools/matplotlib", "NUMBA_CACHE_DIR": ".cache/numba",
    }.items():
        folder = ROOT / path
        folder.mkdir(parents=True, exist_ok=True)
        env[name] = str(folder)
    env.update(BLENDER_MCP_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_TELEMETRY="1",
               HF_HUB_DISABLE_XET="1", GIT_LFS_SKIP_SMUDGE="1", PYTHONUTF8="1")
    env["PATH"] = str(ROOT / "tools/bin") + os.pathsep + env["PATH"]
    return env


def run(args, cwd=ROOT, env=None):
    subprocess.run(list(map(str, args)), cwd=cwd, env=env or environment(), check=True)


def py(name):
    return CACHE / name / ("Scripts/python.exe" if WIN else "bin/python")


def install(name, *packages):
    interpreter = py(name)
    if not interpreter.exists():
        venv.create(CACHE / name, with_pip=True)
    cmd = ["uv", "pip", "install", "--python", interpreter] if shutil.which("uv") else [interpreter, "-m", "pip", "install"]
    run([*cmd, *packages])


def hardware():
    try:
        result = subprocess.check_output(["nvidia-smi", "--query-gpu=memory.total",
            "--format=csv,noheader,nounits"], text=True, stderr=subprocess.DEVNULL)
        return int(result.splitlines()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0


def blender():
    candidates = [*ROOT.glob(".cache/blender/*/blender.exe"), *ROOT.glob(".cache/blender/*/blender"),
                  *ROOT.glob(".cache/blender/**/Contents/MacOS/Blender")]
    return next(iter(candidates), None) or shutil.which("blender")


def sources():
    for name, spec in SOURCES.items():
        folder = CACHE / name
        if not (folder / ".git").exists():
            run(["git", "clone", "--no-checkout", "--filter=blob:none", spec["url"], folder])
        head = subprocess.check_output(["git", "-C", folder, "rev-parse", "HEAD"], text=True).strip()
        if head != spec["commit"] or not (folder / "README.md").exists() and not any(folder.glob("*.json")):
            run(["git", "-C", folder, "checkout", "--detach", spec["commit"]])
        elif not any(p.name != ".git" for p in folder.iterdir()):
            run(["git", "-C", folder, "checkout", "--detach", spec["commit"]])


def download(url, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=90) as response, tmp.open("wb") as stream:
        shutil.copyfileobj(response, stream)
    tmp.replace(dest)


def install_blender():
    """Fetch a checksum-pinned portable Blender if the host has none."""
    import tempfile
    if blender():
        return
    system = platform.system()
    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    platforms = {"Darwin": ("macos","dmg"), "Windows": ("windows","zip"), "Linux": ("linux","tar.xz")}
    os_name, ext = platforms[system]
    filename = f"blender-4.5.15-{os_name}-{arch}.{ext}"
    checksums = {'blender-4.5.15-macos-arm64.dmg': 'bfbc0bda099d1ab7aef0992a584f872f58bed9bb491210ad45f9ca071aa2e688', 'blender-4.5.15-macos-x64.dmg': '3801a97619292a012ede0e855ee705ae872a680474845297b777254f7f21ed78', 'blender-4.5.15-linux-x64.tar.xz': '0d2b8bb2efe97e6c8eb57de6b7322f8800e1984e3125b60decca5f6771e4773e', 'blender-4.5.15-windows-x64.zip': '52dd02fd74877fa08e74b67d7854cf32468a232c02aaa19b6844c91285574f8d', 'blender-4.5.15-windows-arm64.zip': 'a095662a0c0063ccfb3d50760462d4a3cc74e6ee20880e85f639c28bc323db93'}
    if filename not in checksums:
        raise SystemExit(f"Install Blender for {system}/{arch} on PATH then rerun setup.")
    directory = ROOT / ".cache/blender"
    directory.mkdir(parents=True,exist_ok=True)
    archive = directory / filename
    download("https://download.blender.org/release/Blender4.5/" + filename, archive)
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream,"sha256").hexdigest() != checksums[filename]:
            raise RuntimeError("Portable Blender checksum mismatch")
    if system == "Darwin":
        with tempfile.TemporaryDirectory(dir=directory) as mount:
            run(["hdiutil","attach","-readonly","-nobrowse","-mountpoint",mount,archive])
            try:
                app = next(Path(mount).glob("*.app"))
                shutil.copytree(app,directory/app.name,symlinks=True,dirs_exist_ok=True)
            finally:
                run(["hdiutil","detach",mount])
    else:
        shutil.unpack_archive(archive,directory)
    if not blender():
        raise RuntimeError("Portable Blender executable could not be located after extraction")


def setup():
    sources()
    install_blender()
    install("python", CACHE / "mcp-for-blender", "piper-tts==1.9.2", "auto-editor")
    install("agnes-env", "-r", CACHE / "agnes-video-generator/requirements.txt")
    for cwd, args in [(CACHE / "astra-3d-studio", ["ci"]), (LITE, ["install", "--ignore-scripts"]),
                      (ROOT / "tools/motion-runtime", ["ci", "--ignore-scripts"])]:
        if not (cwd / "node_modules").exists():
            run([NPM, *args, "--no-audit", "--no-fund"], cwd)
    run([NPM, "run", "build"], CACHE / "astra-3d-studio")
    for file in [VOICE + ".onnx", VOICE + ".onnx.json", "MODEL_CARD"]:
        dest = CACHE / "voices" / file
        if not dest.exists():
            download("https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/" + file, dest)
    if blender():
        dest = Path(environment()["BLENDER_USER_SCRIPTS"]) / "addons/blender_mcp.py"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(CACHE / "mcp-for-blender/addon.py", dest)
    (CACHE / "enabled").touch()


def install_rig():
    if platform.system() != "Linux" or hardware() < 8192:
        raise SystemExit("UniRig requires a CUDA Linux environment and at least 8 GiB of VRAM.")
    if sys.version_info[:2] != (3, 11) or not shutil.which("nvcc"):
        raise SystemExit("Provision UniRig with Python 3.11 and the CUDA 12.1 build toolkit on PATH.")
    index = "https://download.pytorch.org/whl/cu121"
    install("rig-env", "torch==2.4.1", "torchvision==0.19.1", "--index-url", index)
    install("rig-env", "pip", "setuptools<81", "wheel", "ninja", "packaging", "psutil")
    install("rig-env", "spconv-cu120", "torch_scatter", "torch_cluster",
            "--find-links", "https://data.pyg.org/whl/torch-2.4.0+cu121.html")
    install("rig-env", "-r", CACHE / "UniRig/requirements.txt", "numpy==1.26.4", "--no-build-isolation")
    run([py("rig-env"), "-c", "import torch,flash_attn,spconv,torch_scatter,torch_cluster,bpy; "
         "assert torch.cuda.is_available()"])


def runtime_checks():
    """Distinguish a checkout from its installed runtime. No model imports or downloads."""
    scripts = py("python").parent
    return {
        "Blender MCP": (scripts / ("mcp-for-blender.exe" if WIN else "mcp-for-blender")).is_file()
                       and (CACHE / "blender-profile/scripts/addons/blender_mcp.py").is_file(),
        "Piper": py("python").is_file() and (CACHE / "voices" / (VOICE + ".onnx")).is_file(),
        "Auto-Editor": (scripts / ("auto-editor.exe" if WIN else "auto-editor")).is_file(),
        "Remotion": (ROOT / "tools/motion-runtime/node_modules/.bin" / ("remotion.cmd" if WIN else "remotion")).is_file(),
        "Agnes UI": py("agnes-env").is_file() and (CACHE / "agnes-video-generator/static/index.html").is_file(),
        "Astra": (CACHE / "astra-3d-studio/dist/index.html").is_file(),
        "Lite": (LITE / "node_modules/three/package.json").is_file(),
        "MapAnything environment": py("map-env").is_file(),
        "Hunyuan CUDA environment": py("shape-cuda").is_file(),
        "Hunyuan environment": py("shape-env").is_file(),
        "UniRig environment": py("rig-env").is_file(),
    }


def rig_arguments(stage, args):
    # UniRig interpolates paths in shell scripts. Limit flags and arguments to plain paths.
    required = ("--source", "--target", "--output") if stage == "merge" else ("--input", "--output")
    if len(args) != 2 * len(required) or set(args[::2]) != set(required):
        raise SystemExit("Supply exactly these flags with file paths: " + ", ".join(required))
    result = []
    for flag, value in zip(args[::2], args[1::2]):
        path = Path(value).resolve()
        if not re.fullmatch(r"/[a-zA-Z0-9_./-]+", str(path)):
            raise SystemExit("UniRig needs Linux paths without spaces or shell punctuation")
        if flag == "--output":
            if path.exists():
                raise SystemExit(f"Choose a fresh output path: {path}")
            path.parent.mkdir(parents=True, exist_ok=True)
        elif not path.is_file():
            raise SystemExit(f"Missing input: {path}")
        result.extend([flag, str(path)])
    return result


def cpp_frame(args):
    if len(args) != 2 or not args[0].isdigit() or not 0 <= int(args[0]) < 144:
        raise SystemExit("cpp-frame FRAME_NUMBER OUTPUT.ppm (0 through 143)")
    src = CACHE / "cpp-3d-styles/examples/wet-enamel"
    executable = src / ("lamp.exe" if WIN else "lamp")
    if not executable.is_file():
        if WIN:
            vs = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Microsoft Visual Studio"
            dev = next(vs.glob("*/Community/Common7/Tools/VsDevCmd.bat"), None)
            if not dev:
                raise SystemExit("Use the MSVC x64 developer shell to compile main.cpp as lamp.exe.")
            batch = CACHE / "compile-lamp.cmd"
            batch.write_text(f'@call "{dev}" -arch=x64 && cl /nologo /EHsc /std:c++20 /O2 main.cpp /Fe:lamp.exe\n')
            run(["cmd.exe", "/d", "/c", batch], src)
        else:
            run(["c++", "-std=c++20", "-O3", "-pthread", "main.cpp", "-o", executable], src)
    output = Path(args[1]).resolve()
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open("xb") as stream:
        subprocess.run([executable,args[0],"320"],cwd=src,env=environment(),stdout=stream,check=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices="setup sources enable disable status astra agnes lite cpp piper edit blender mcp remotion map shape models polyhaven skills proof provision rig cpp-frame bootstrap relief verify".split())
    cli.add_argument("args", nargs=argparse.REMAINDER)
    a = cli.parse_args()
    args = a.args
    CACHE.mkdir(parents=True, exist_ok=True)
    flag = CACHE / "enabled"
    if a.action == "setup":
        return setup()
    if a.action == "sources":
        return sources()
    if a.action == "enable":
        if not py("python").exists():
            cli.error("Run setup before enabling local tools")
        return flag.touch()
    if a.action == "disable":
        return flag.unlink(missing_ok=True)
    if a.action == "status":
        memory = hardware()
        print(f"Local routing {'enabled' if flag.exists() else 'disabled'}; GPU 0 reports {memory} MiB")
        print("Blender:", blender() or "missing")
        for name in SOURCES:
            print(name, "source present" if (CACHE / name / ".git").is_dir() else "missing")
        for label, ok in runtime_checks().items():
            print(label, "files detected" if ok else "missing runtime files")
        print("Hunyuan Mini:", "CUDA FP16 with CPU offload" if memory >= 4096 and py("shape-cuda").is_file() else "check GPU and run models shape-cuda")
        print("Hunyuan full shape:", "eligible for CUDA setup" if memory >= 6144 else "use Mini with offload")
        print("Hunyuan full texture:", "eligible for CUDA setup" if memory >= 16384 else "use Blender materials")
        print("UniRig:", "candidate for native CUDA setup" if memory >= 8192 and platform.system()=="Linux" else "use Blender rig")
        return
    if a.action == "skills":
        for name in ["skills", "agnes-video-generator-skills", "cpp-3d-styles", "3d-animator-lite", "astra-3d-studio", "auto-editor"]:
            skill_root = CACHE / name / (".agents" if name == "astra-3d-studio" else "")
            for file in sorted(skill_root.glob("skills/*/SKILL.md")):
                print(file)
        return
    if not flag.exists():
        raise SystemExit("Optional local tools disabled. Use setup for first install or enable to resume.")
    if a.action == "cpp-frame":
        return cpp_frame(args)
    if a.action == "proof":
        if not blender():
            cli.error("Blender is required for the armature proof")
        env = environment()
        output = CACHE / "proof"
        env["RUSHES_PROOF_DIR"] = str(output)
        env["RUSHES_HDR"] = str(CACHE / "assets/studio_small_09-1k.hdr")
        run([blender(), "--background", "--threads", "4", "--python-exit-code", "1",
             "--python", ROOT / "tools/video_rig_proof.py"], env=env)
        run(["ffmpeg", "-v", "error", "-y", "-framerate", "12", "-start_number", "1", "-i",
             output / "frames/shot-%04d.png", "-c:v", "libx264", "-pix_fmt", "yuv420p", output / "desk-lamp.mp4"])
        print(output / "desk-lamp.mp4")
        return
    if a.action == "verify":
        import struct
        proof = CACHE / "proof"
        model = (proof / "desk-lamp.glb").read_bytes()
        if model[:4] != b"glTF":
            raise SystemExit("Invalid lamp file. Run proof first.")
        length = struct.unpack_from("<I", model, 12)[0]
        gltf = json.loads(model[20:20+length])
        if not gltf.get("skins") or not gltf.get("animations"):
            raise SystemExit("No skin or animation in the exported rig")
        fields = subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0",
            "-show_entries","stream=nb_frames,width,height,duration","-of","json",proof/"desk-lamp.mp4"],
            env=environment(), text=True)
        stream = json.loads(fields)["streams"][0]
        if int(stream["nb_frames"]) != 24 or abs(float(stream["duration"])-2) > 0.01:
            raise SystemExit("Lamp clip timing mismatch")
        print("Animated GLB and MP4 passed", stream)
        return
    if a.action == "bootstrap":
        # Only an explicit bootstrap installs the full optional pack on a fresh checkout.
        setup()
        run([sys.executable, __file__, "polyhaven", "studio_small_09", "1k"])
        run([sys.executable, __file__, "proof"])
        run([sys.executable, __file__, "verify"])
        run([sys.executable, __file__, "provision"])
        return
    if a.action == "provision":
        # CPU mini is portable. On CUDA machines use a driver-compatible wheel index.
        if hardware() >= 6144 and "RUSHES_TORCH_INDEX" not in os.environ:
            # A binary wheel still needs a sufficiently recent NVIDIA driver.
            os.environ["RUSHES_TORCH_INDEX"] = "https://download.pytorch.org/whl/cu126"
        for kind in ("map", "shape"):
            run([sys.executable, __file__, "models", kind])
        if hardware() >= 4096:
            run([sys.executable, __file__, "models", "shape-cuda"])
        if hardware() >= 8192 and platform.system() == "Linux":
            install_rig()
        return
    if a.action == "rig":
        if platform.system() != "Linux" or hardware() < 8192:
            cli.error("UniRig needs Linux CUDA dependencies and 8 GiB VRAM. Use Blender armatures here.")
        if not args or args[0] not in ("skeleton", "skin", "merge"):
            cli.error("rig skeleton|skin|merge --input ... --output ...")
        script = {"skeleton":"generate_skeleton", "skin":"generate_skin", "merge":"merge"}[args[0]]
        env = environment()
        rig_python = py("rig-env")
        if not rig_python.is_file():
            cli.error("Provision rig-env with the CUDA recipe in docs/LOCAL_VIDEO.md")
        env["PATH"] = str(rig_python.parent) + os.pathsep + env["PATH"]
        paths = rig_arguments(args[0], args[1:])
        run(["bash", f"launch/inference/{script}.sh", *paths], CACHE / "UniRig", env)
        output = Path(paths[paths.index("--output") + 1])
        if not output.is_file() or not output.stat().st_size:
            raise SystemExit("UniRig finished without producing the requested file. Check its inference log.")
        return
    if a.action == "models":
        if args == ["shape-cuda"]:
            index = os.environ.get("RUSHES_TORCH_INDEX", "https://download.pytorch.org/whl/cu126")
            install("shape-cuda", "torch", "torchvision", "--index-url", index)
            install("shape-cuda", "transformers<5", "diffusers<0.36", "einops", "omegaconf",
                    "trimesh", "scikit-image", "accelerate", "opencv-python-headless", "pygltflib", "pymeshlab")
            return run([py("shape-cuda"), "-c", "import torch; assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0))"])
        if args == ["rig"]:
            return install_rig()
        if args not in (["map"], ["shape"]):
            cli.error("models takes map, shape or rig")
        name = args[0]
        envname = name + "-env"
        index = os.environ.get("RUSHES_TORCH_INDEX", "https://download.pytorch.org/whl/cpu")
        install(envname, "torch", "torchvision", "--index-url", index)
        deps = [CACHE / "map-anything", "trimesh"] if name=="map" else [
            "transformers<5", "diffusers<0.36", "einops", "omegaconf", "trimesh", "scikit-image",
            "accelerate", "opencv-python-headless", "pygltflib", "pymeshlab"]
        return install(envname, *deps)
    if a.action == "polyhaven":
        if len(args)!=2 or not all(c.isalnum() or c=="_" for c in args[0]) or args[1] not in ["1k","2k","4k"]:
            cli.error("polyhaven ASSET_ID 1k|2k|4k")
        asset, size = args
        req = urllib.request.Request("https://api.polyhaven.com/files/" + asset, headers={"User-Agent":USER_AGENT})
        details = json.load(urllib.request.urlopen(req,timeout=45))["hdri"][size]["hdr"]
        dest = CACHE / "assets" / f"{asset}-{size}.hdr"
        download(details["url"], dest)
        with dest.open("rb") as stream:
            if hashlib.file_digest(stream,"md5").hexdigest() != details["md5"]:
                dest.unlink()
                raise SystemExit("Asset checksum mismatch")
        dest.with_suffix(".json").write_text(json.dumps(dict(source="https://polyhaven.com/a/"+asset,license="CC0",**details),indent=2))
        print(dest)
        return
    if a.action == "relief":
        return run([py("shape-env"), ROOT / "tools/video_geometry.py", "relief", *args])
    if a.action in ("map","shape"):
        args = [part for item in args for part in (item.split("=", 1) if item.startswith("--device=") else [item])]
        if a.action == "shape" and "--device" not in args and hardware() >= 4096 and py("shape-cuda").is_file():
            probe = subprocess.run([py("shape-cuda"), "-c", "import torch,sys;sys.exit(int(not torch.cuda.is_available()))"],
                                   env=environment())
            if probe.returncode == 0:
                args += ["--device", "cuda"]
        if a.action == "shape" and hardware() < 6144 and "--device" not in args:
            cli.error("For Mini on a 4 GiB NVIDIA card run models shape-cuda. Otherwise use Blender, Lite or relief.")
        if "--device" not in args and hardware() >= 6144:
            probe = subprocess.run([py(a.action+"-env"), "-c", "import torch,sys;sys.exit(int(not torch.cuda.is_available()))"],
                                   env=environment())
            if probe.returncode == 0:
                args += ["--device", "cuda"]
        env = environment()
        env["PYTHONPATH"] = str(CACHE / "Hunyuan3D-2") if a.action=="shape" else str(CACHE / "map-anything")
        runtime = py(a.action + "-env")
        if a.action == "shape" and "--device" in args and args[args.index("--device")+1:][:1] == ["cuda"]:
            if py("shape-cuda").exists():
                runtime = py("shape-cuda")
            if hardware() < 6144:
                if "--offload" not in args:
                    args.append("--offload")
                if "--size" not in args and not any(x.startswith("--size=") for x in args):
                    args.extend(["--size", "96"])
        return run([runtime, ROOT / "tools/video_geometry.py", a.action, *args], env=env)
    if a.action == "blender":
        if not blender():
            cli.error("Install portable Blender under .cache/blender or set it on PATH")
        return run([blender(),"--addons","blender_mcp",*args])
    scripts = py("python").parent
    commands = {
        "astra": ([NPM, "run", "dev", "--", "--port", "5184", "--strictPort"], CACHE / "astra-3d-studio"),
        "agnes": ([py("agnes-env"), "-m", "uvicorn", "server:app", "--host", "127.0.0.1", "--port", "8787"], CACHE / "agnes-video-generator"),
        "lite": (["node", LITE / "render.mjs"], LITE),
        "cpp": ([sys.executable,"styles.py"], CACHE / "cpp-3d-styles"),
        "piper": ([py("python"), "-m", "piper", "-m", CACHE / "voices" / (VOICE+".onnx")], ROOT),
        "edit": ([scripts / ("auto-editor.exe" if WIN else "auto-editor")], ROOT),
        "mcp": ([scripts / ("mcp-for-blender.exe" if WIN else "mcp-for-blender")], ROOT),
        "remotion": ([ROOT/"tools/motion-runtime/node_modules/.bin"/("remotion.cmd" if WIN else "remotion")], ROOT/"tools/motion-runtime/template")
    }
    cmd, cwd = commands[a.action]
    run([*cmd, *args], cwd)


if __name__ == "__main__":
    main()
