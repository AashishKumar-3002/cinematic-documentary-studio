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
from tools.studio_runtime import find_tool

ALL = ("hold", "motion", "performance")
ROUTES = {"still": ("hold",), **dict.fromkeys(
    ("clip", "frames", "layers", "bloodshot", "blender", "hyperframes", "remotion", "threejs"), ALL)}
EXTERNAL = set(ROUTES) - {"still", "clip", "frames", "layers"}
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
    node = shutil.which("node")
    blender = shutil.which("blender") or next((str(p) for pat in (
        ".cache/blender/*/blender.exe", ".cache/blender/*/blender",
        ".cache/blender/**/Contents/MacOS/Blender") for p in root.glob(pat) if p.is_file()), None)
    if not blender and Path("/Applications/Blender.app/Contents/MacOS/Blender").is_file():
        blender = "/Applications/Blender.app/Contents/MacOS/Blender"
    hf = root / "node_modules/hyperframes/bin/hyperframes.mjs"
    rem = root / "tools/motion-runtime/node_modules/@remotion/cli/remotion-cli.js"
    film = os.environ.get("STUDIO_BLOODSHOT_BINARY", "")
    local = {name: find_tool(name, False) for name in ("ffmpeg", "ffprobe")}
    available = {"blender": blender, "bloodshot": film if Path(film).is_absolute()
                 and Path(film).is_file() and os.access(film, os.X_OK) else None,
                 "layers": sys.executable if importlib.util.find_spec("PIL") else None,
                 "remotion": str(rem) if node and rem.is_file() else None,
                 "hyperframes": str(hf) if node and hf.is_file() else None}
    available["threejs"] = available["hyperframes"]
    routes = {}
    for name, needs in ROUTES.items():
        runtime = available.get(name, local["ffmpeg"])
        reason = None
        if not all(local.values()):
            reason = "Install FFmpeg and FFprobe."
        elif not runtime:
            reason = {"bloodshot": "Set STUDIO_BLOODSHOT_BINARY to the trusted compiled film.",
                      "blender": "Install Blender or add it to PATH.",
                      "layers": "Install Pillow."}.get(name, "Install Node and the local studio runtime.")
        elif name in ("threejs", "hyperframes", "remotion") and os.getenv("STUDIO_TRUST_WEB") != "1":
            reason = "Review the local web composition before setting STUDIO_TRUST_WEB=1."
        routes[name] = dict(supports=needs, available=not reason, reason=reason, runtime=runtime)
    return dict(tools=local, routes=routes, hardware=hardware(root), offline=True)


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
    if take["route"] == "bloodshot" and Path(route["runtime"]).stem != take.get("film"):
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


def external(take, folder, temp, runtime, count, fps, run):
    src = (folder / take["src"]).resolve()
    out = temp / "external.mp4"
    args = command(take, src, out, runtime, count)
    with tempfile.TemporaryFile() as log:
        result = subprocess.run(args, cwd=src.parent, stdin=subprocess.DEVNULL, stdout=log,
                                stderr=subprocess.STDOUT, timeout=int(os.getenv("STUDIO_TIMEOUT", "3600")))
        if result.returncode:
            log.seek(max(0, log.tell() - 600))
            raise ValueError(log.read().decode(errors="replace") or f"Renderer exited {result.returncode}")
    if take["route"] == "blender":
        run("ffmpeg", "-framerate", str(fps), "-start_number", str(take.get("first", 1)),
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
