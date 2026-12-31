"""Local editing copies. All paths are server-owned, never client paths."""

import json, re, subprocess, sys, threading, uuid, array
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit


def uid():
    return uuid.uuid4().hex


def read(p):
    return json.loads(p.read_text(encoding="utf8"))


def write(p, d):
    t = p.with_suffix(".tmp")
    t.write_text(json.dumps(d, ensure_ascii=False), encoding="utf8")
    t.replace(p)


def run(*args, timeout=600):
    p = subprocess.run(args, capture_output=True, timeout=timeout)
    if p.returncode:
        raise ValueError(
            p.stderr.decode(errors="replace")[:900] or "Media processing failed"
        )
    return p.stdout


def ff(*args):
    return run(
        "ffmpeg",
        "-nostdin",
        "-loglevel",
        "error",
        "-filter_complex_threads",
        "1",
        *args,
    )


def inside(parent, *parts):
    p = parent.joinpath(*parts).resolve()
    if not p.is_relative_to(parent.resolve()):
        raise ValueError("Invalid media location")
    return p


FORMATS = "mov,matroska,webm,image2,png_pipe,jpeg_pipe,webp_pipe"


def probe(p):
    return json.loads(
        run(
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-format_whitelist",
            FORMATS,
            "-show_streams",
            "-of",
            "json",
            p,
        )
    )["streams"]


def clip(folder, source, title, still=False, surf=False):
    key = uid()
    dest = folder / (key + ".mp4")
    audio = not still and any(s["codec_type"] == "audio" for s in probe(source))
    args = ["-loop", "1", "-framerate", "24", "-t", "3"] if still else []
    args += [
        "-protocol_whitelist",
        "file,pipe",
        "-format_whitelist",
        FORMATS,
        "-i",
        source,
    ]
    if not audio:
        args += [
            "-f",
            "lavfi",
            "-i",
            (
                "anoisesrc=color=pink:amplitude=0.13:seed=14:r=48000,lowpass=f=1400,tremolo=f=0.4:d=0.7"
                if surf
                else "anullsrc=r=48000:cl=stereo"
            ),
        ]
    ff(
        *args,
        "-map",
        "0:v:0",
        "-map",
        "0:a:0" if audio else "1:a:0",
        "-af",
        "apad",
        "-shortest",
        "-vf",
        "fps=24,scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1",
        "-pix_fmt",
        "yuv420p",
        "-c:v",
        "libx264",
        "-crf",
        "16",
        "-preset",
        "veryfast",
        "-ac",
        "2",
        "-ar",
        "48000",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        dest,
    )
    frames = int(probe(dest)[0]["nb_frames"])
    if frames < 2:
        raise ValueError("Clip too short")
    ff("-i", dest, "-frames:v", "1", "-vf", "scale=400:225", folder / (key + ".jpg"))
    samples = array.array(
        "h", ff("-i", dest, "-ac", "1", "-ar", "800", "-f", "s16le", "-")
    )
    step = max(1, len(samples) // 240)
    peaks = [max(map(abs, samples[i : i + step])) for i in range(0, len(samples), step)]
    return dict(
        id=uid(),
        media=key,
        title=title[:120],
        frames=frames,
        start=0,
        end=frames,
        gain=100,
        fade=0,
        prompt="",
        wave=[round(v / max(1, max(peaks)), 3) for v in peaks],
        notes=[],
        kind="Board" if still else "Video",
    )


def render(folder, scenes):
    if not scenes:
        raise ValueError("Add scenes first")
    args = []
    filters = []
    length = 0
    prev = 0
    prior = 0
    for i, s in enumerate(scenes):
        n = s["end"] - s["start"]
        d = s["fade"] if i else 0
        if d >= n or (i and d + prev >= prior):
            raise ValueError("Shorten overlapping dissolves in " + s["title"])
        args += ["-i", folder / (s["media"] + ".mp4")]
        filters.extend(
            [
                f'[{i}:v]trim=start_frame={s["start"]}:end_frame={s["end"]},setpts=PTS-STARTPTS,fps=24,settb=AVTB[v{i}]',
                f'[{i}:a]atrim=start_sample={s["start"]*2000}:end_sample={s["end"]*2000},asetpts=PTS-STARTPTS,volume={s["gain"]/100},apad=whole_len={n*2000},atrim=end_sample={n*2000}[a{i}]',
            ]
        )
        if i:
            if d:
                filters.extend(
                    [
                        f"{v}[v{i}]xfade=duration={d/24}:offset={(length-d)/24},fps=24,settb=AVTB[x{i}]",
                        f"{a}[a{i}]acrossfade=ns={d*2000}[y{i}]",
                    ]
                )
            else:
                filters.extend(
                    [
                        f"{v}[v{i}]concat=n=2:v=1:a=0,fps=24,settb=AVTB[x{i}]",
                        f"{a}[a{i}]concat=n=2:v=0:a=1[y{i}]",
                    ]
                )
            v, a = f"[x{i}]", f"[y{i}]"
        else:
            v, a = "[v0]", "[a0]"
        length += n - d
        prev = d
        prior = n
    dest = folder / (uid() + ".mp4")
    ff(
        *args,
        "-filter_complex",
        ";".join(filters),
        "-map",
        v,
        "-map",
        a,
        "-c:v",
        "libx264",
        "-crf",
        "16",
        "-pix_fmt",
        "yuv420p",
        "-r",
        "24",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        dest,
    )
    if int(probe(dest)[0]["nb_frames"]) != length:
        raise ValueError("Unexpected export duration")
    return dest.name


def validate(folder, project):
    if not isinstance(project["title"], str) or not project["title"].strip():
        raise ValueError("Name the project")
    seen = set()
    for s in project["scenes"]:
        if (
            s["id"] in seen
            or not re.fullmatch("[a-f0-9]{32}", s["media"])
            or not (folder / (s["media"] + ".mp4")).is_file()
        ):
            raise ValueError("Invalid scene")
        seen.add(s["id"])
        for k in ("gain", "start", "end", "fade", "frames"):
            if type(s[k]) != int:
                raise ValueError("Use whole frame numbers")
        if not (
            0 <= s["start"] < s["end"] <= s["frames"]
            and 0 <= s["gain"] <= 200
            and 0 <= s["fade"] <= s["frames"]
        ):
            raise ValueError("Invalid trim, volume or fade")
    return project


class Room:
    def __init__(self, root):
        self.root = root
        self.out = inside(root, "output")
        self.folder = inside(self.out, "editor")
        self.lock = threading.Lock()
        self.worker = threading.Lock()
        self.dist = root / "editor/dist"

    def episodes(self):
        return {
            p.parent.name: p.parent
            for p in self.out.glob("*/episode.json")
            if p.resolve().is_relative_to(self.out)
        }

    def call(self, op, body):
        folder = self.folder
        folder.mkdir(exist_ok=True, parents=True)
        if op == "index":
            with self.lock:
                docs = [
                    read(p)
                    for p in sorted(
                        folder.glob("*.json"), key=lambda p: -p.stat().st_mtime
                    )
                ]
                return dict(projects=docs, episodes=list(self.episodes()))
        if op == "save":
            with self.lock:
                p = validate(folder, body)
                if not re.fullmatch("[a-f0-9]{32}", p["id"]):
                    raise ValueError("Invalid project")
                path = folder / (p["id"] + ".json")
                if p["version"] != (read(path)["version"] if path.exists() else 0):
                    raise ValueError(
                        "Another tab saved changes. Reload before continuing."
                    )
                p["version"] += 1
                write(path, p)
                return p
        if not self.worker.acquire(False):
            raise ValueError("Another media job is running")
        try:
            if op == "demo":
                rows = []
                for i, name in enumerate(
                    ["The keeper", "Salt cliffs", "First light", "Night watch"]
                ):
                    s = clip(
                        folder, self.root / f"editor/boards/{i}.jpg", name, True, True
                    )
                    s["prompt"] = [
                        "Wind catches her scarf as she watches the horizon.",
                        "Hold on the lighthouse above the clouds.",
                        "Her hand lights the brass lantern.",
                        "A beam traces the coastline at night.",
                    ][i]
                    rows.append(s)
                return rows
            if op == "episode":
                base = self.episodes()[body["name"]]
                state = read(base / "episode.json")
                plan = read(inside(base, "plans", state["plan"] + ".json"))["plan"]
                rows = []
                for row in plan["scenes"]:
                    key = row["id"]
                    recipe = state["scenes"][key].get("recipe")
                    if not recipe:
                        raise ValueError("Complete the episode before importing.")
                    src = inside(
                        base, "scenes", key, recipe, "project/finish/master.mp4"
                    )
                    s = clip(folder, src, row["title"])
                    s["fade"] = row["edit"].get("dissolve", 0)
                    s["start"] = row["edit"]["trim_in"]
                    s["end"] -= row["edit"]["trim_out"]
                    rows.append(s)
                return rows
            if op == "render":
                return {"file": render(folder, validate(folder, body)["scenes"])}
            if op == "generate":
                prompt = body["prompt"].strip()
                if body["studio"] not in (
                    "anime",
                    "cinema",
                    "documentary",
                    "animation",
                    "drama",
                ):
                    raise ValueError("Unknown production style")
                if not prompt:
                    raise ValueError("Enter a scene direction")
                extra = []
                ref = body.get("reference")
                if ref:
                    if (
                        not re.fullmatch("[a-f0-9]{32}", ref["id"])
                        or type(ref["frame"]) != int
                        or ref["frame"] < 0
                    ):
                        raise ValueError("Invalid reference frame")
                    source = inside(folder, ref["id"] + ".mp4")
                    frame = folder / (uid() + ".png")
                    ff(
                        "-ss",
                        str(ref["frame"] / 24),
                        "-i",
                        source,
                        "-frames:v",
                        "1",
                        frame,
                    )
                    if not frame.exists():
                        raise ValueError("Cannot decode the opening frame")
                    extra = ["--image", frame]
                dest = folder / uid()
                run(
                    sys.executable,
                    self.root / "video.py",
                    "produce",
                    "--studio",
                    body["studio"],
                    "--prompt",
                    prompt,
                    *extra,
                    "--max-renders",
                    "2",
                    "--out",
                    dest,
                    timeout=14400,
                )
                return clip(folder, dest / "project/finish/master.mp4", body["title"])
            raise ValueError("Unknown operation")
        finally:
            self.worker.release()

    def post(self, h, host):
        if h.headers.get("Host") != host or h.headers.get("Origin") != "http://" + host:
            return h.send_error(403)
        op = h.path.split("/")[-1]
        try:
            size = int(h.headers["Content-Length"])
            if op == "import":
                if not 0 < size <= 1024**3:
                    raise ValueError("Choose a file under 1 GiB")
                ext = h.headers.get("X-Extension", "").lower()
                if ext not in ("mp4", "webm", "mov", "png", "jpg", "jpeg", "webp"):
                    raise ValueError("Unsupported media type")
                self.folder.mkdir(parents=True, exist_ok=True)
                with TemporaryDirectory(dir=self.folder) as tmp:
                    src = Path(tmp) / ("source." + ext)
                    with src.open("wb") as f:
                        while size:
                            b = h.rfile.read(min(size, 1024**2))
                            if not b:
                                raise ValueError("Upload interrupted")
                            f.write(b)
                            size -= len(b)
                    result = clip(
                        self.folder,
                        src,
                        "Imported scene",
                        ext in ("jpg", "jpeg", "png", "webp"),
                    )
            else:
                if not 0 < size <= 8000000:
                    raise ValueError("Invalid project size")
                result = self.call(op, json.loads(h.rfile.read(size)))
            h.respond(result)
        except (
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OSError,
            subprocess.SubprocessError,
            IndexError,
        ) as e:
            h.respond({"error": str(e)}, status=400)

    def media(self, h):
        p = inside(self.folder, h.path.split("/")[-1])
        if not p.is_file():
            return h.send_error(404)
        size = p.stat().st_size
        match = re.fullmatch(r"bytes=(\d+)-(\d*)", h.headers.get("Range", ""))
        start = int(match[1]) if match else 0
        end = min(size - 1, int(match[2])) if match and match[2] else size - 1
        if not 0 <= start <= end:
            return h.send_error(416)
        h.send_response(206 if match else 200)
        h.send_header(
            "Content-Type", "video/mp4" if p.suffix == ".mp4" else "image/jpeg"
        )
        h.send_header("Content-Length", str(end - start + 1))
        h.send_header("Accept-Ranges", "bytes")
        if match:
            h.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        h.end_headers()
        with p.open("rb") as f:
            f.seek(start)
            left = end - start + 1
            while left:
                b = f.read(min(left, 262144))
                if not b:
                    break
                h.wfile.write(b)
                left -= len(b)
