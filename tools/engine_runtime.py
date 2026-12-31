"""Read-only host discovery and explicit, isolated setup for the local studio."""
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile

from tools.director import check
from tools.studio_runtime import find_tool


def first(paths, executable=False):
    for item in paths:
        if not item:
            continue
        p = Path(item).expanduser()
        if p.is_file() and (not executable or os.access(p, os.X_OK)):
            return str(p.resolve())
    return None


def capture(*args):
    try:
        return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=8).strip()
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""


def bloodshot(root):
    home = Path.home()
    configured = os.getenv("STUDIO_BLOODSHOT_ROOT")
    launcher = shutil.which("bloodshot")
    choices = [root / ".cache/bloodshot", root.parent / "bloodshot",
               root / "tools/bloodshot", root / "bloodshot"]
    if launcher:
        choices.append(Path(launcher).resolve().parent.parent)
    for parent in ("", "Developer", "Development", "Projects", "Code", "Documents",
                   "Desktop", "src", "repos", "Documents/GitHub", "Downloads"):
        choices.append(home / parent / "bloodshot")
    if configured:
        choices = [Path(configured).expanduser()]
    elif platform.system() == "Darwin" and shutil.which("mdfind"):
        paths = capture("mdfind", "-onlyin", str(home), "kMDItemFSName == 'workspace.blood'")
        choices.extend(Path(p).parent for p in paths.splitlines() if Path(p).is_absolute())
    name = "bloodshot.cmd" if os.name == "nt" else "bloodshot"
    for repo in choices:
        path = repo / "scripts" / name
        if path.is_file() and (repo / "workspace.blood").is_file():
            compiler = first([os.getenv("BLOOD_BIN"), *repo.glob(".toolchain/*/bin/blood"),
                              *repo.glob(".toolchain/*/bin/blood.exe"), shutil.which("blood")], True)
            return str(path.resolve()), compiler
    return None, None


def modules(root):
    paths = [root / ".cache/engines/core/node_modules", root / ".cache/engines/motion/node_modules",
             root / "node_modules", root / "tools/motion-runtime/node_modules"]
    paths.extend(Path(p) for p in os.getenv("NODE_PATH", "").split(os.pathsep) if p)
    npm = shutil.which("npm")
    if npm:
        global_root = capture(npm, "root", "-g")
        if global_root:
            paths.append(Path(global_root))
    for tool in ("node", "hyperframes", "remotion"):
        path = shutil.which(tool)
        if path:
            paths.extend(p for p in Path(path).resolve().parents if p.name == "node_modules")
    return list(dict.fromkeys(p.resolve() for p in paths))


def discover(root):
    paths = modules(root)
    def js(rel):
        return first(p / rel for p in paths)
    programs = [Path(os.environ[k]) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")
                if os.environ.get(k)]
    blender = first([os.getenv("STUDIO_BLENDER"), shutil.which("blender"),
                     *root.glob(".cache/blender/*/blender*"),
                     *root.glob(".cache/blender/**/Contents/MacOS/Blender"),
                     *Path("/Applications").glob("Blender*.app/Contents/MacOS/Blender"),
                     *(p for d in programs for p in sorted(d.glob("Blender Foundation/Blender */blender.exe"),
                                                           reverse=True))], True)
    browser = first([os.getenv("STUDIO_BROWSER"), os.getenv("HYPERFRAMES_BROWSER_PATH"),
                     *(shutil.which(n) for n in ("google-chrome", "chromium", "chrome", "chrome-headless-shell")),
                     "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                     "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
                     "/Applications/Chromium.app/Contents/MacOS/Chromium",
                     *(d / file for d in programs for file in ("Google/Chrome/Application/chrome.exe",
                       "Microsoft/Edge/Application/msedge.exe"))], True)
    binary = os.getenv("STUDIO_BLOODSHOT_BINARY", "")
    launcher, compiler = bloodshot(root)
    if browser == "/usr/bin/chromium" and not Path("/usr/lib/chromium/chromium").exists():
        if not capture(browser, "--version"):
            browser = None
    return {"node": shutil.which("node"), "npm": shutil.which("npm"), "browser": browser,
            "hyperframes": js("hyperframes/bin/hyperframes.mjs"),
            "remotion": js("@remotion/cli/remotion-cli.js"),
            "threejs": js("three/build/three.module.js"), "puppeteer": js("puppeteer-core/package.json"),
            "blender": blender, "bloodshot_launcher": launcher, "blood_compiler": compiler,
            "bloodshot_binary": first([binary], True) if Path(binary).is_absolute() else None,
            **{name: find_tool(name, False) for name in ("ffmpeg", "ffprobe")}}


def details(tools):
    result = {}
    for key, value in tools.items():
        if not value:
            continue
        path = Path(value)
        if key in ("threejs", "remotion", "hyperframes", "puppeteer"):
            package = next((d / "package.json" for d in path.parents if (d / "package.json").is_file()
                            and d.name in ("three", "cli", "hyperframes", "puppeteer-core")), None)
            if package:
                try:
                    result[key] = json.loads(package.read_text(encoding="utf8")).get("version")
                except (OSError, ValueError):
                    result[key] = "unreadable"
        elif key == "blood_compiler" and not (os.getenv("STUDIO_BLOODSHOT_ROOT")
                                               or os.getenv("STUDIO_TRUST_BLOODSHOT") == "1"):
            result[key] = "detected, awaiting checkout trust"
        elif key in ("node", "npm", "ffmpeg", "ffprobe", "blender", "browser", "blood_compiler"):
            output = capture(value, "-version" if key.startswith("ff") else "--version")
            result[key] = output.splitlines()[0][:120] if output else "probe failed"
    return result


def acceleration():
    result = {"metal": "unknown", "cuda": "unknown"}
    if platform.system() == "Darwin":
        data = capture("system_profiler", "SPDisplaysDataType")
        result["metal"] = next((s.strip() for s in data.splitlines() if "Metal" in s), "unknown")
    if shutil.which("nvidia-smi"):
        version = re.search(r"CUDA Version:\s*([\d.]+)", capture("nvidia-smi"))
        if version:
            result["cuda"] = "driver supports " + version[1]
    return result


def setup(root, repair=False):
    """Never replace user node_modules. Stage in a private cache and swap after npm succeeds."""
    npm = shutil.which("npm")
    check(npm and shutil.which("node"), "Install Node.js and npm first.")
    cache = root / ".cache/engines"
    check(cache.resolve() == root.resolve() / ".cache/engines", "Use a real workspace cache directory.")
    cache.mkdir(parents=True, exist_ok=True)
    results = {}
    for name, source, entries in (
        ("core", root, ["hyperframes/bin/hyperframes.mjs", "three/build/three.module.js",
                        "puppeteer-core/package.json"]),
        ("motion", root / "tools/motion-runtime", ["@remotion/cli/remotion-cli.js"])):
        dest = cache / name
        check(not dest.is_symlink(), "Refusing to replace a linked cache.")
        files = ["package.json", "package-lock.json"]
        if not repair and all((dest / f).exists() and (dest / f).read_bytes() == (source / f).read_bytes()
                              for f in files) and all((dest / "node_modules" / e).is_file() for e in entries):
            results[name] = "current"
            continue
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            stage = Path(tmp) / "stage"
            stage.mkdir()
            for f in files:
                shutil.copyfile(source / f, stage / f)
            try:
                run = subprocess.run([npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
                                     cwd=stage, capture_output=True, timeout=900)
            except subprocess.TimeoutExpired as exc:
                raise ValueError(f"{name} setup timed out. Existing cache retained.") from exc
            if run.returncode or not all((stage / "node_modules" / e).is_file() for e in entries):
                raise ValueError(f"{name} setup failed: {run.stderr.decode(errors='replace')[-600:]}")
            old = Path(tmp) / "old"
            if dest.exists():
                dest.rename(old)
            try:
                stage.rename(dest)
            except OSError:
                if old.exists():
                    old.rename(dest)
                raise
            results[name] = "installed"
    return results
