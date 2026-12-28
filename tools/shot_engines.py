"""Local shot backends. Only run trusted projects and explicitly enabled native films."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

from tools.director import check, filled
from tools import engine_runtime

ALL = ("hold", "motion", "performance")
ROUTES = {"still": ("hold",), **dict.fromkeys(
    ("ltx", "clip", "frames", "layers", "puppet", "rig3d", "bloodshot", "blender", "hyperframes", "remotion", "threejs"), ALL)}
EXTERNAL = set(ROUTES) - {"ltx", "still", "clip", "frames", "layers", "puppet"}
MIB = 1024 ** 2


def probe(*args):
    try:
        return subprocess.check_output(args, stderr=subprocess.DEVNULL, timeout=4, text=True).strip()
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""


def hardware(root):
    system = platform.system()
    ram = free = None
    if system == "Linux" and Path("/proc/meminfo").is_file():
        info = dict(re.findall(r"^(MemTotal|MemAvailable):\s+(\d+)", Path("/proc/meminfo").read_text(), re.M))
        ram, free = (int(info.get(k, 0)) // 1024 or None for k in ("MemTotal", "MemAvailable"))
    elif system == "Darwin":
        ram = int(probe("sysctl", "-n", "hw.memsize") or 0) // MIB or None
    elif system == "Windows":
        import ctypes
        stats = (ctypes.c_ulonglong * 8)()
        stats[0] = ctypes.sizeof(stats)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stats)):
            ram, free = stats[1] // MIB, stats[2] // MIB
    if free is None and importlib.util.find_spec("psutil"):
        import psutil
        free = psutil.virtual_memory().available // MIB
    gpu = []
    for row in probe("nvidia-smi", "--query-gpu=name,memory.total,memory.free",
                     "--format=csv,noheader,nounits").splitlines():
        fields = row.rsplit(", ", 2)
        if len(fields) == 3 and all(x.isdigit() for x in fields[1:]):
            gpu.append({"name": fields[0], "total_mb": int(fields[1]), "free_mb": int(fields[2])})
    if not gpu and system == "Windows":
        names = probe("powershell.exe", "-NoProfile", "-Command",
                      "(Get-CimInstance Win32_VideoController).Name")
        gpu = [{"name": name} for name in names.splitlines()]
    if not gpu and system == "Darwin":
        name = probe("sysctl", "-n", "machdep.cpu.brand_string")
        if name.startswith("Apple"):
            gpu.append({"name": name, "unified_memory": True})
    return dict(os=system, arch=platform.machine(), threads=os.cpu_count(), ram_mb=ram,
                available_mb=free, gpu=gpu, disk_mb=shutil.disk_usage(root).free // MIB)


def registry(root):
    tools = engine_runtime.discover(root)
    launcher, binary = tools["bloodshot_launcher"], tools["bloodshot_binary"]
    web = {"threejs", "hyperframes", "remotion"}
    routes = {}
    for name, needs in ROUTES.items():
        runtime = tools.get(name, tools["ffmpeg"])
        reason = None
        if name == "ltx":
            runtime = sys.executable
            missing = [p for p in ("torch", "diffusers", "transformers", "accelerate", "sentencepiece", "PIL")
                       if not importlib.util.find_spec(p)]
            if missing:
                reason = "Missing optional LTX packages: " + ", ".join(missing)
            else:
                from tools.local_video_ai import inventory
                try:
                    if not any("error" not in row for row in inventory()):
                        reason = "No compatible local LTX model. See motion models."
                except (ValueError, OSError) as exc:
                    reason = str(exc)
        elif name == "rig3d":
            runtime = tools["blender"]
            if not runtime:
                reason = "Install Blender to render procedural armatures."
        elif name in ("layers", "puppet"):
            runtime = sys.executable if importlib.util.find_spec("PIL") else None
            if not runtime:
                reason = "Install Pillow into the active Python environment."
        elif name == "bloodshot":
            runtime = binary or launcher
            if not runtime:
                reason = "Set STUDIO_BLOODSHOT_BINARY or point STUDIO_BLOODSHOT_ROOT at a trusted checkout."
            elif not binary and not tools["blood_compiler"]:
                reason = "Found Bloodshot. Run its scripts/bloodshot setup to install the compiler."
            elif not binary and not os.getenv("STUDIO_BLOODSHOT_ROOT") and os.getenv("STUDIO_TRUST_BLOODSHOT") != "1":
                reason = "Found a checkout. Review it and set STUDIO_TRUST_BLOODSHOT=1."
        elif name == "blender" and not runtime:
            reason = "Install Blender or set STUDIO_BLENDER to its executable."
        elif name in web:
            required = ["node", name, "browser"] + (["puppeteer"] if name == "threejs" else [])
            missing = [k for k in required if not tools[k]]
            if missing:
                reason = "Missing " + ", ".join(missing) + ". See studio.py doctor --deep."
            elif os.getenv("STUDIO_TRUST_WEB") != "1":
                reason = "Review the local web composition before setting STUDIO_TRUST_WEB=1."
        if not tools["ffmpeg"] or not tools["ffprobe"]:
            reason = "Install FFmpeg and FFprobe."
        routes[name] = dict(supports=needs, available=not reason, reason=reason, runtime=runtime)
    return dict(tools=tools, routes=routes, hardware=hardware(root), offline=True)


def candidates(take):
    options = take.get("candidates") if take["route"] == "auto" else [take]
    check(isinstance(options, list) and options, "Auto routing needs prepared candidates.")
    for option in options:
        check(isinstance(option, dict), "Expected a candidate object.")
        name = option.get("route")
        check(filled(name) and take["need"] in ROUTES.get(name, ()),
              f'{name} cannot deliver {take["need"]}.')
        check(option.get("need", take["need"]) == take["need"], "Cannot downgrade shot intent.")
        for field in ("min_ram_mb", "min_vram_mb", "min_disk_mb", "quality"):
            check(type(option.get(field, 0)) is int and option.get(field, 0) >= 0,
                  f"Invalid {field}.")
        check(option.get("quality", 0) <= 100, "Quality must be 0 to 100.")
        yield {**option, "need": take["need"]}


def blocked(take, inventory):
    route = inventory["routes"][take["route"]]
    hw = inventory["hardware"]
    if route["reason"]:
        return route["reason"]
    if (take["route"] == "bloodshot"
            and route["runtime"] != inventory.get("tools", {}).get("bloodshot_launcher")
            and Path(route["runtime"]).stem != take.get("film")):
        return "Configured Bloodshot film does not match the requested film."
    resources = {"ram": hw["available_mb"] if hw["available_mb"] is not None else hw["ram_mb"],
                 "disk": hw["disk_mb"], "vram": max((g.get("free_mb", 0) for g in hw["gpu"]), default=0)}
    for resource, amount in resources.items():
        minimum = take.get("min_" + resource + "_mb", 0)
        if (amount or 0) < minimum:
            return f"Insufficient or unknown {resource} (requires {minimum} MiB)."
    return None


def runtime_id(path):
    stat = Path(path).stat()
    return [str(path), stat.st_size, stat.st_mtime_ns]


def command(take, src, out, runtime, count):
    name = take["route"]
    if name == "bloodshot":
        return [runtime, "-o", out, "--preset", "master"]
    if name == "blender":
        check(src.suffix.lower() == ".blend", "Supply a .blend file.")
        first = take.get("first", 1)
        check(type(first) is int and first >= 0, "Use a nonnegative Blender start frame.")
        return [runtime, "-b", "--factory-startup", "--disable-autoexec", src,
                "-t", str(max(1, (os.cpu_count() or 2) - 1)),
                "-o", out.parent / "frame-########", "-F", "PNG", "-x", "1",
                "-s", str(first), "-e", str(first + count - 1), "-a"]
    args = [shutil.which("node"), runtime, "render"]
    if name == "remotion":
        comp = take.get("composition")
        check(filled(comp) and re.fullmatch(r"[A-Za-z0-9_-]+", comp), "Choose a Remotion composition.")
        return args + [src, comp, out, "--concurrency=1"]
    check(src.name == "index.html", "Use a local HyperFrames index.html composition.")
    return args + [src.parent, "--output", out, "--quality", "delivery"]


def invoke(args, cwd, env=None):
    with tempfile.TemporaryFile() as log:
        result = subprocess.run(args, cwd=cwd, stdin=subprocess.DEVNULL, stdout=log, env=env,
                                stderr=subprocess.STDOUT, timeout=int(os.getenv("STUDIO_TIMEOUT", "3600")))
        if result.returncode:
            log.seek(max(0, log.tell() - 900))
            raise ValueError(log.read().decode(errors="replace") or f"Renderer exited {result.returncode}")


def bloodshot_render(launcher, film, src, out, preview=False):
    check(filled(film) and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", film), "Choose a Bloodshot film ID.")
    checkout = Path(launcher).parent.parent
    examples = checkout / "src/examples"
    matches = list(examples.glob(f"*/{film}.blood")) + list(examples.glob(f"*/{film}/main.blood"))
    check(len(matches) == 1, f"Register exactly one {film} under Bloodshot src/examples.")
    check(matches[0].read_bytes() == src.read_bytes(), "Bloodshot source differs from the tracked project copy.")
    # verify invokes the launcher's incremental compiler before the scene lint.
    invoke([launcher, "verify", film], checkout)
    args = [launcher, "render", film, out]
    if preview:
        args += ["--from", "f0", "--to", "f12", "--fps", "24", "--size", "320x180", "--no-audio"]
    invoke(args, checkout)


def external(take, folder, temp, runtime, count, fps, run, tools, size):
    src = (folder / take["src"]).resolve()
    out = temp / "external.mp4"
    name = take["route"]
    if name == "rig3d":
        from tools.character_motion import bake
        src = bake(folder, take, count, fps, size, runtime, temp)
        take = {"route":"blender"}
        name = "blender"
    env = dict(os.environ, DO_NOT_TRACK="1", HYPERFRAMES_NO_TELEMETRY="1",
               HYPERFRAMES_NO_UPDATE_CHECK="1", PUPPETEER_SKIP_DOWNLOAD="true")
    if name == "bloodshot" and runtime == tools["bloodshot_launcher"]:
        bloodshot_render(runtime, take.get("film"), src, out)
    elif name == "threejs" and src.suffix in (".js", ".mjs"):
        invoke([tools["node"], Path(__file__).with_name("render_three.mjs"), tools["puppeteer"],
                tools["browser"], runtime, src, temp, str(count), str(float(fps)), *map(str, size)], src.parent)
    else:
        if name == "threejs":
            check(tools["hyperframes"], "Legacy HTML scenes require HyperFrames. Use .mjs for native Three.js.")
            runtime = tools["hyperframes"]
        args = command(take, src, out, runtime, count)
        if name == "remotion":
            args.append("--browser-executable=" + tools["browser"])
        if name in ("hyperframes", "threejs"):
            env["HYPERFRAMES_BROWSER_PATH"] = tools["browser"]
        invoke(args, src.parent, env)
    if name == "blender" or (name == "threejs" and src.suffix in (".js", ".mjs")):
        run("ffmpeg", "-framerate", str(fps), "-start_number", str(take.get("first", 1) if name == "blender" else 0),
            "-i", temp / "frame-%08d.png", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "12", out)
    check(out.is_file() and out.stat().st_size, "Renderer did not export an MP4.")
    return out


def machine_key(inventory):
    hw = inventory["hardware"]
    stable = [hw["os"], hw["arch"], hw["threads"], hw["ram_mb"], [g["name"] for g in hw["gpu"]]]
    return hashlib.sha256(json.dumps(stable).encode()).hexdigest()[:16]


def monitor(row):
    """Sample process-tree RSS during a benchmark when psutil is installed."""
    import threading
    stop = threading.Event()
    try:
        import psutil
    except ImportError:
        return stop.set
    parent = psutil.Process()

    def sample():
        while True:
            try:
                rss = sum(p.memory_info().rss for p in [parent, *parent.children(recursive=True)])
                row["peak_rss_mb"] = max(row.get("peak_rss_mb", 0), round(rss / MIB, 1))
            except psutil.Error:
                pass
            if stop.wait(.1):
                break

    worker = threading.Thread(target=sample, daemon=True)
    worker.start()

    def finish():
        stop.set()
        worker.join()

    return finish
