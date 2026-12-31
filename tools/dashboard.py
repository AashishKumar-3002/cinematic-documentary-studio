"""A loopback-only dashboard for the shared studio CLI."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import csv
from datetime import datetime, timezone
import hashlib
import json
import mimetypes
import re
import shutil
import threading
from types import SimpleNamespace

from tools import director, production_engine, studio_runtime, shot_engines, engine_runtime


def project_cuts(root, folder, manifest):
    """Expose registered outputs, local shot previews and the existing animation proof."""
    choices = {}
    for item in reversed(manifest.get("outputs") or []):
        if not isinstance(item, str) or not item.lower().endswith((".mp4", ".webm")):
            continue
        path = (folder / item).resolve()
        if path.is_relative_to(folder) and path.is_file():
            choices[item] = path
    if "director" in manifest:
        for path in sorted((folder / "build/local").glob("shot-*.mp4")):
            if (re.fullmatch(r"shot-[0-9]+[.]mp4", path.name) and path.is_file()
                    and path.resolve().is_relative_to(folder) and path.with_suffix(".json").is_file()):
                choices[str(path.relative_to(folder))] = path
    if folder.name == "empty-seat":
        proof = root / ".cache/empty-seat/anime-motion-v4/empty-seat-v4.mp4"
        if proof.resolve().is_relative_to(root.resolve()) and proof.is_file():
            choices[proof.name] = proof
    result = {}
    for name, path in choices.items():
        stat = path.stat()
        version = f"{name}:{stat.st_mtime_ns}:{stat.st_size}"
        result[hashlib.sha256(version.encode()).hexdigest()[:20]] = path
    return result


def inventory(root, runtimes=None):
    """Detect executable and package presence without loading optional runtimes."""
    tools = {}

    def record(name, purpose, available):
        tools[name] = {"purpose": purpose, "found": bool(available)}

    record("FFmpeg", "Encode, trim and assemble video", studio_runtime.find_tool("ffmpeg", False))
    record("FFprobe", "Inspect streams and timing", studio_runtime.find_tool("ffprobe", False))
    record("Node.js", "Run browser and motion tools", shutil.which("node"))
    for name, slug, checkout, purpose in (
        ("Lemo-Opuscar", "lemo", "lemo-opuscar", "Stage browser-rendered scenes"),
        ("PixelFX", "pixelfx", "pixelfx", "Produce pixel effects and sprites"),
    ):
        paths = [f".cache/creative/sources/{slug}", f".cache/tool-review/{checkout}"]
        record(name, purpose, any((root / path).is_dir() for path in paths))
    record("Blender", "Model, rig and render 3D scenes",
           shutil.which("blender") or any(root.glob(".cache/blender/*/blender.exe")) or any(root.glob(".cache/blender/*/blender")))
    for name, purpose, pattern in (
        ("HyperFrames", "Animate HTML compositions", "node_modules/.bin/hyperframes*"),
        ("Remotion", "Render React motion graphics", "tools/motion-runtime/node_modules/.bin/remotion*"),
        ("React Three Rapier", "Simulate rigid bodies", "tools/effects-runtime/node_modules/@react-three/rapier/package.json"),
        ("Sculta", "Build mesh assets", ".cache/forma/sculta/sculta.exe"),
        ("BoneDry", "Rig and animate meshes", ".cache/forma/bonedry/target/*/release/bonedry.exe"),
        ("Paint MV", "Plan and animate painted sequences", ".cache/motion/paint-mv/installed.json"),
        ("Anything2Explainer", "Prepare illustrated explainers", ".cache/motion/anything2explainer/installed.json"),
        ("yt-dlp", "Retrieve public media and captions", ".research-venv/*/yt-dlp*"),
    ):
        record(name, purpose, any(root.glob(pattern)))
    for name, purpose, package in (
        ("Kokoro", "Synthesize voiceover", "kokoro_onnx"),
        ("Whisper", "Transcribe recordings", "faster_whisper"),
        ("Playwright", "Capture browser scenes", "playwright"),
        ("OpenCV", "Inspect frames and motion", "cv2"),
        ("librosa", "Analyze beats and audio levels", "librosa"),
    ):
        env = ".audio-venv" if package == "librosa" else ".venv"
        locations = (root / env / "Lib", *(root / env / "lib").glob("python*"))
        record(name, purpose, any((path / "site-packages" / package).is_dir() for path in locations))
    optional = root / ".cache/video-tools"
    if (optional / "enabled").exists():
        for name, purpose, evidence in (
            ("Astra 3D Studio", "Direct and preview coded scenes", "astra-3d-studio/dist/index.html"),
            ("3D Animator Lite", "Render procedural Three.js shots", "3d-animator-lite/skills/3d-animator-lite/node_modules/three/package.json"),
            ("Poly Haven HDRI", "Light scenes with a downloaded studio environment", "assets/studio_small_09-1k.hdr"),
            ("Piper voice", "Narrate locally using the Lessac model", "voices/en_US-lessac-medium.onnx"),
            ("MapAnything weights", "Reconstruct stationary scenes from multiple views", "weights/facebook/map-anything-apache/model.safetensors"),
            ("Hunyuan3D mini weights", "Generate a shape from a cutout on compatible hardware", "weights/tencent/Hunyuan3D-2mini/hunyuan3d-dit-v2-mini/model.fp16.safetensors"),
        ):
            record(name, purpose, (optional / evidence).is_file())
    runtimes = runtimes or engine_runtime.discover(root)
    for route, label in (("bloodshot_launcher", "Bloodshot checkout"), ("blood_compiler", "Blood compiler"),
                         ("browser", "Chromium browser"), ("threejs", "Three.js"),
                         ("hyperframes", "HyperFrames"), ("remotion", "Remotion"), ("blender", "Blender")):
        tools[label] = {"found": bool(runtimes[route]),
                        "purpose": tools.get(label, {}).get("purpose", "Local render dependency")}
    return tools


def asset_register(folder):
    assets = []
    for path in sorted(folder.glob("assets*.csv")):
        if not path.is_file() or not path.resolve().is_relative_to(folder):
            continue
        with path.open(encoding="utf-8-sig", errors="replace", newline="") as stream:
            for row in csv.DictReader(stream):
                if row.get("asset_id"):
                    assets.append({"register": path.name, **{key: row.get(key) for key in
                                   ("asset_id", "description", "creator", "license", "local_path")}})
    return assets


def workspace(root):
    studios, craft = director.library(root)
    catalog = director.read(root / "hub/catalog.json")
    projects = production_engine.queue(root)["projects"]
    seen = set()
    for project in projects:
        slug = project["id"]
        seen.add(slug)
        if "error" in project:
            continue
        folder = production_engine.project_folder(root, slug)
        manifest = director.read(folder / "project.json")
        cuts = project_cuts(root, folder, manifest)
        project.update(title=manifest.get("title") or slug, workflow=manifest.get("workflow"),
                       notes=[item for item in manifest.get("feedback", [])
                              if isinstance(item, dict) and item.get("gate") == "cut-note"],
                       cuts=[dict(name=path.name, url=f"/cuts/{slug}/{key}") for key, path in cuts.items()],
                       assets=asset_register(folder),
                       direction=manifest.get("director", {}),
                       review=(folder / "build/review.html").is_file(),
                       feedback=len(manifest.get("feedback", [])),
                       modified=(folder / "project.json").stat().st_mtime)
    for folder in (root / "projects").iterdir():
        if folder.is_dir() and folder.name not in seen and (folder / "README.md").is_file():
            projects.append(dict(id=folder.name, stage="Legacy", next_action="Read the project README."))
    projects.sort(key=lambda p: p.get("modified", 0), reverse=True)
    backend = shot_engines.registry(root)
    tools = inventory(root, backend["tools"])
    skills = {}
    summaries = director.read(root / "hub/dashboard/skills.json")
    for name, item in catalog["skills"].items():
        if name in summaries:
            skills[name] = summaries[name]
            continue
        path = root / item["path"]
        header = path.read_text(encoding="utf-8").split("---", 2)[1]
        description = re.search(r"^description:\s*(.+)", header, re.M)
        text = description.group(1).strip('"') if description else item["type"]
        skills[name] = re.split(r"(?<=\.)\s+", text, maxsplit=1)[0]
    routing = {name: {"available": row["available"], "reason": row["reason"]}
               for name, row in backend["routes"].items()}
    return dict(hardware=backend["hardware"], routing=routing,
                projects=projects, studios=studios, craft=craft, skills=skills,
                tools=tools, workflows=catalog["workflows"], packs=catalog["packs"])


def create(root, body, new_project):
    if not isinstance(body, dict) or not isinstance(body.get("settings"), dict):
        raise ValueError("Provide project settings.")
    for key in ("title", "slug", "prompt", "studio", "format"):
        director.check(director.filled(body.get(key)), f"Enter a valid {key}.")
    director.check(body["format"] in ("short-form", "long-form"), "Choose a length.")
    settings = [f"{key}={value}" for key, value in body["settings"].items() if director.filled(value)]
    args = SimpleNamespace(file=None, prompt=body["prompt"], title=body["title"].strip(),
                           slug=body["slug"], studio=body["studio"], format=body["format"],
                           settings=settings, create=True)
    director.intake(root, args, new_project)
    return {"id": args.slug}


def update_project(root, body, note=False):
    slug = body.get("id")
    director.check(director.filled(slug) and re.fullmatch("[a-z0-9-]+", slug), "Invalid project.")
    action = body.get("action")
    director.check(director.filled(action) and len(action) <= 800, "Enter the next task.")
    path = production_engine.project_folder(root, slug) / "project.json"
    manifest = director.read(path)
    if note:
        key = body.get("cut")
        seconds = body.get("seconds")
        director.check(director.filled(key), "Choose a cut.")
        cut = project_cuts(root, path.parent, manifest).get(key)
        director.check(cut, "The cut has changed. Refresh before adding a note.")
        director.check(type(seconds) in (int, float) and 0 <= seconds < 86400, "Invalid playback position.")
        feedback = manifest.setdefault("feedback", [])
        item = {"gate": "cut-note", "version": key, "file": cut.name, "seconds": round(seconds, 3),
                "note": action.strip(), "recorded_at": datetime.now(timezone.utc).isoformat()}
        for previous in feedback:
            if isinstance(previous, dict) and all(previous.get(k) == item[k] for k in ("version", "seconds", "note")):
                return previous
        feedback.append(item)
        production_engine.save_manifest(path, manifest)
        return item
    director.check(manifest.get("next_action") == body.get("previous"), "Task changed. Refresh before editing.")
    manifest["next_action"] = action.strip()
    production_engine.save_manifest(path, manifest)
    return {"id": slug}


def serve(root, port, new_project):
    assets = root / "hub/dashboard"
    public = {"/": assets / "index.html", "/app.js": assets / "app.js", "/style.css": assets / "style.css"}
    from tools.cut_room import Room
    room = Room(root)
    public["/classic"] = public["/"]
    if (room.dist / "index.html").is_file():
        public["/"] = room.dist / "index.html"
        public.update({"/assets/" + p.name: p for p in (room.dist / "assets").glob("*") if p.is_file()})
    public["/sequence.js"] = assets / "sequence.js"
    public.update({"/photos/" + p.name: p for p in (assets / "photos").glob("*.jpg")})
    public.update({"/type/" + p.name: p for p in (assets / "type").glob("*.woff2")})
    lock = threading.Lock()
    runtime_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def send_cut(self, slug, key):
            folder = production_engine.project_folder(root, slug)
            if not (folder / "project.json").is_file():
                return self.send_error(404)
            path = project_cuts(root, folder, director.read(folder / "project.json")).get(key)
            if not path:
                return self.send_error(404)
            size = path.stat().st_size
            start, end = 0, size - 1
            requested = self.headers.get("Range")
            if requested:
                match = re.fullmatch(r"bytes=(\d{0,18})-(\d{0,18})", requested)
                if not match:
                    return self.send_error(416)
                first, last = match.groups()
                if first:
                    start = int(first)
                    if last:
                        end = min(end, int(last))
                else:
                    start = max(0, size - int(last or 0))
                if start > end:
                    return self.send_error(416)
            self.send_response(206 if requested else 200)
            self.send_header("Content-Type", "video/" + path.suffix[1:].lower())
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Cache-Control", "private, no-cache")
            if requested:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            remaining = end - start + 1
            self.send_header("Content-Length", str(remaining))
            self.end_headers()
            try:
                with path.open("rb") as stream:
                    stream.seek(start)
                    while remaining:
                        chunk = stream.read(min(remaining, 256 * 1024))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
            except (ConnectionError, BrokenPipeError):
                return

        def respond(self, data, media="application/json", status=200):
            if not isinstance(data, bytes):
                data = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", media)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                return

        def do_GET(self):
            if self.headers.get("Host") != host:
                return self.send_error(403)
            if re.fullmatch(r"/media/[a-f0-9]{32}\.(mp4|jpg)", self.path):
                return room.media(self)
            cut = re.fullmatch(r"/cuts/([a-z0-9-]+)/([0-9a-f]{20})", self.path)
            if cut:
                return self.send_cut(*cut.groups())
            if self.path == "/api/workspace":
                with lock:
                    return self.respond(workspace(root))
            path = public.get(self.path)
            match = re.fullmatch(r"/projects/([a-z0-9-]+)/(brief.md|script.md|README.md|direction.csv|build/review.html)", self.path)
            if match:
                folder = production_engine.project_folder(root, match[1])
                path = (folder / match[2]).resolve()
                if not path.is_relative_to(folder):
                    return self.send_error(403)
            if not path or not path.is_file():
                return self.send_error(404)
            media = mimetypes.guess_type(path.name)[0] or "text/plain"
            if path.suffix in (".md", ".csv"):
                media = "text/plain; charset=utf-8"
            if path.suffix == ".js":
                media = "text/javascript"
            self.respond(path.read_bytes(), media)

        def do_POST(self):
            if self.path.startswith("/editor/"):
                return room.post(self, host)
            if (self.path not in ("/api/projects", "/api/task", "/api/note", "/api/engines") or self.headers.get("Host") != host
                    or self.headers.get("Origin") != "http://" + host
                    or self.headers.get_content_type() != "application/json"):
                return self.send_error(403)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                director.check(0 < size <= 2000000, "Use a brief under 2 MB.")
                body = json.loads(self.rfile.read(size))
                director.check(isinstance(body, dict), "Invalid request.")
                if self.path == "/api/engines":
                    from tools import engine_checks
                    action = body.get("action")
                    director.check(action in ("discover", "verify", "setup", "repair"), "Unknown runtime action.")
                    if not runtime_lock.acquire(blocking=False):
                        return self.respond({"error": "A runtime check is already running."}, status=409)
                    try:
                        if action in ("setup", "repair"):
                            result = engine_runtime.setup(root, repair=action == "repair")
                        else:
                            registry = shot_engines.registry(root)
                            if action == "discover":
                                result = dict(versions=engine_runtime.details(registry["tools"]),
                                              acceleration=engine_runtime.acceleration())
                            else:
                                result = engine_checks.verify(root, registry)
                        return self.respond(result)
                    finally:
                        runtime_lock.release()
                with lock:
                    if self.path == "/api/projects":
                        result = create(root, body, new_project)
                    else:
                        result = update_project(root, body, note=self.path == "/api/note")
                self.respond(result, status=201)
            except (ValueError, OSError) as exc:
                self.respond({"error": str(exc)}, status=400)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        host = f"127.0.0.1:{server.server_port}"
        print(f"Studio running at http://{host}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
