"""Offline shot renderer and conform for directed projects. No provider or job queue."""
from fractions import Fraction
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import subprocess
import shutil
import tempfile

from tools import director, production_engine as engine
from tools.director import check, filled, read
from tools.studio_runtime import find_tool

ROUTES = {
    "still": ("hold",),
    "clip": ("hold", "motion", "performance"),
    "frames": ("hold", "motion", "performance"),
    "layers": ("hold", "motion", "performance"),
}
MASTER = "build/local/master.mp4"
RECEIPT = "build/local/conform.json"


def capabilities(root=None):
    tools = {name: find_tool(name, False) for name in ("ffmpeg", "ffprobe")}
    inventory = {}
    if root:
        from tools.dashboard import inventory as discover
        inventory = {name: item["purpose"] for name, item in discover(root).items() if item["found"]}
    return {"tools": tools, "detected": inventory, "offline": True, "routes": {
        key: {"supports": needs, "available": bool(all(tools.values()) and
              (key != "layers" or importlib.util.find_spec("PIL")))}
        for key, needs in ROUTES.items()}}


def inside(folder, name):
    check(filled(name) and not Path(name).is_absolute() and ".." not in Path(name).parts,
          f"Use a relative project path: {name}")
    path = folder / name
    check(path.resolve().is_relative_to(folder), f"Path outside project: {name}")
    return path


def settings(plan):
    cfg = plan.get("delivery")
    check(isinstance(cfg, dict), "Add delivery to production.json. See docs/LOCAL_CUT.md.")
    size = cfg.get("size")
    check(isinstance(size, list) and len(size) == 2 and
          all(type(n) is int and n > 0 and n % 2 == 0 for n in size), "Use two even pixel dimensions.")
    a, b = map(Fraction, plan["spec"]["aspect"].split(":"))
    check(abs(size[0] - size[1] * a / b) <= 2, "Size must match the planned aspect.")
    check(filled(cfg.get("audio")), "Specify the final audio mix path or silent.")
    check(cfg["audio"] == "silent" or Path(cfg["audio"]).suffix.lower() in
          (".wav", ".flac", ".ogg", ".mp3", ".m4a"), "Use a local audio mix or silent.")
    moving = []
    for shot in plan["shots"]:
        take = shot.get("take")
        key = shot["id"]
        check(isinstance(take, dict), f"{key} needs a take.")
        route, need = take.get("route"), take.get("need")
        check(filled(route) and need in ROUTES.get(route, ()), f"{key}: {route} cannot deliver {need}.")
        if need != "hold":
            moving.append(key)
    proof = cfg.get("proof")
    check(proof in (moving or [s["id"] for s in plan["shots"]]), "Choose a representative proof shot.")
    if any(s["take"]["need"] == "performance" for s in plan["shots"]):
        check(any(s["id"] == proof and s["take"]["need"] == "performance"
                  for s in plan["shots"]), "Choose a performance shot for the proof.")
    return cfg


def sources(shot):
    take = shot["take"]
    route = take["route"]
    if route == "layers":
        layers = take.get("layers")
        check(isinstance(layers, list) and layers and all(isinstance(x, dict) for x in layers),
              "Supply layers in back-to-front order.")
        names = [x.get("src") for x in layers]
        if take["need"] == "performance":
            check(len(names) >= 2, "Use independently animated parts for a performance.")
    elif route == "frames":
        names = take.get("frames")
        check(isinstance(names, list) and len(names) == shot["out"] - shot["in"],
              "Supply one image path per exposure. Repeat paths for holds.")
    else:
        names = [take.get("src")]
    check(all(filled(n) for n in names), f'{shot["id"]} needs source paths.')
    return list(dict.fromkeys(names))


def position(keys, frame):
    for left, right in zip(keys, keys[1:]):
        if frame <= right[0]:
            t = (frame - left[0]) / (right[0] - left[0])
            t = t * t * (3 - 2 * t)
            return [a + t * (b - a) for a, b in zip(left[1:], right[1:])]
    return keys[-1][1:]


def draw(folder, layers, size, count, temp):
    try:
        from PIL import Image
    except ImportError:
        raise ValueError("Install Pillow for local layer animation.") from None
    parts = []
    for item in layers:
        keys = item.get("keys")
        check(isinstance(keys, list) and keys and all(
            isinstance(k, list) and len(k) == 4 and type(k[0]) is int and
            all(type(v) in (int, float) and math.isfinite(v) for v in k) for k in keys)
            and keys[0][0] == 0 and keys[-1][0] < count and
            all(a[0] < b[0] for a, b in zip(keys, keys[1:])),
            "Use increasing [frame, centerX, centerY, degrees] keys starting at zero.")
        with Image.open(inside(folder, item["src"])) as im:
            parts.append((im.convert("RGBA"), keys))
    for frame in range(count):
        canvas = Image.new("RGBA", size, "black")
        for part, keys in parts:
            x, y, angle = position(keys, frame)
            tile = part.rotate(angle, Image.Resampling.BICUBIC, expand=True) if angle else part
            canvas.alpha_composite(tile, (round(x - tile.width / 2), round(y - tile.height / 2)))
        canvas.convert("RGB").save(temp / f"{frame:08}.png", compress_level=1)


def run(tool, *args):
    result = subprocess.run([find_tool(tool), "-v", "error", *args], capture_output=True)
    check(result.returncode == 0, result.stderr.decode(errors="replace")[-1000:] or f"{tool} failed")
    return result.stdout


def verify(path, fps, count, moving=False, sound=False):
    data = json.loads(run("ffprobe", "-count_frames", "-show_streams", "-of", "json", path))
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), {})
    check(video.get("nb_read_frames") == str(count) and video.get("r_frame_rate") == str_rate(fps),
          f"Expected {count} frames at {fps} fps. Check source duration.")
    if sound:
        audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), {})
        check(abs(float(audio.get("duration", 0)) - float(count / fps)) <= max(.05, 1 / float(fps)),
              "Audio mix does not cover the cut.")
    if moving:
        raw = run("ffmpeg", "-i", path, "-vf", "scale=48:27,format=gray", "-f", "rawvideo", "-")
        pixels = 48 * 27
        check(any(sum(abs(a-b) for a, b in zip(raw[:pixels], raw[i:i+pixels])) > pixels // 2
                  for i in range(pixels, len(raw), pixels)), "No visible change in motion shot.")


def str_rate(fps):
    return f"{fps.numerator}/{fps.denominator}"


def render(folder, shot, cfg, fps, temp):
    take = shot["take"]
    count = shot["out"] - shot["in"]
    route = take["route"]
    w, h = cfg["size"]
    if route in ("layers", "frames"):
        if route == "layers":
            draw(folder, take["layers"], (w, h), count, temp)
        else:
            for i, name in enumerate(take["frames"]):
                check(Path(name).suffix.lower() == ".png", "Use PNG exposures.")
                src = inside(folder, name).resolve()
                dest = temp / f"{i:08}.png"
                try:
                    dest.hardlink_to(src)
                except OSError:
                    shutil.copyfile(src, dest)
        args = ["-framerate", str(fps), "-i", temp / "%08d.png"]
    else:
        src = inside(folder, take["src"])
        args = ["-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,webm,avi"]
        if route == "still":
            check(src.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"), "Use a still image.")
            args = ["-f", "image2", "-pattern_type", "none", "-loop", "1", "-framerate", str(fps)]
        else:
            start = take.get("start", 0)
            check(type(start) is int and start >= 0, "Start must be a nonnegative timeline frame.")
            args += ["-ss", str(float(start / fps))]
        args += ["-i", src]
    target = temp / "shot.mp4"
    vf = f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    run("ffmpeg", "-nostdin", *args, "-an", "-vf", vf, "-frames:v", str(count),
        "-c:v", "libx264", "-crf", "14", "-pix_fmt", "yuv420p", target)
    verify(target, fps, count, take["need"] != "hold")
    return target


def record(folder, plan, shot, script):
    names = sources(shot)
    for name in names:
        path = inside(folder, name)
        check(path.is_file() and not path.resolve().is_relative_to(folder / "build/local"),
              f"Missing or recursive source: {name}")
    context = [script, plan["spec"], plan["delivery"]["size"], plan["canon"], shot]
    digest = hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest()
    return {"context": digest, "inputs": engine.fingerprint(folder, names)}


def files(index):
    stem = f"build/local/shot-{index:06}"
    return stem + ".mp4", stem + ".json"


def reviewed(folder, plan, index, script, approved=True):
    shot = plan["shots"][index]
    video, receipt = files(index)
    path = inside(folder, receipt)
    check(path.is_file(), f'Render {shot["id"]} first.')
    data = read(path)
    check(data.get("source") == record(folder, plan, shot, script) and
          data.get("output") == engine.fingerprint(folder, [video]), f'Stale take: {shot["id"]}')
    if approved:
        check(filled(data.get("review")), f'Review {shot["id"]} at speed before continuing.')
    return data


def evidence(folder, plan, script):
    names = ["production.json", "direction.csv"]
    for i in range(len(plan["shots"])):
        data = reviewed(folder, plan, i, script)
        names.extend(files(i))
        names.extend(data["source"]["inputs"])
    audio = plan["delivery"]["audio"]
    if audio != "silent":
        inside(folder, audio)
        names.append(audio)
    return list(dict.fromkeys(names))


def conform(folder, plan, script, fps, temp):
    names = evidence(folder, plan, script)
    before = engine.fingerprint(folder, names)
    playlist = temp / "cuts.txt"
    playlist.write_text("".join(f"file '../shot-{i:06}.mp4'\n" for i in range(len(plan["shots"]))),
                        encoding="ascii")
    args = ["-f", "concat", "-safe", "0", "-i", playlist]
    audio = plan["delivery"]["audio"]
    if audio != "silent":
        args += ["-protocol_whitelist", "file", "-format_whitelist", "wav,mp3,flac,mov,ogg",
                 "-i", inside(folder, audio), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac",
                 "-af", f"atrim=duration={float(plan['frames'] / fps)},asetpts=PTS-STARTPTS"]
    target = temp / "master.mp4"
    run("ffmpeg", "-nostdin", *args, "-vf", f"setpts=N/({fps}*TB)", "-r", str(fps),
        "-c:v", "libx264", "-crf", "16", "-movflags", "+faststart", target)
    verify(target, fps, plan["frames"], sound=audio != "silent")
    check(before == engine.fingerprint(folder, names), "Inputs changed while assembling.")
    target.replace(inside(folder, MASTER))
    engine.save_manifest(inside(folder, RECEIPT), {**before, **engine.fingerprint(folder, [MASTER])})


def final_artifacts(folder, script, artifacts):
    plan = read(folder / "production.json")
    director.validate(plan)
    settings(plan)
    check(MASTER in artifacts, f"Submit {MASTER} from studio.py produce SLUG assemble.")
    names = evidence(folder, plan, script) + [MASTER]
    check(read(inside(folder, RECEIPT)) == engine.fingerprint(folder, names),
          "Conform changed. Assemble the reviewed takes again.")
    return names + [RECEIPT]


def execute(root, slug, action, key=None, note=None):
    folder = engine.project_folder(root, slug)
    manifest = read(folder / "project.json")
    plan = read(folder / "production.json")
    fps = director.validate(plan)
    cfg = settings(plan)
    shots = plan["shots"]
    ids = [s["id"] for s in shots]
    proof = ids.index(cfg["proof"])
    if action == "plan":
        return {**capabilities(root), "proof": cfg["proof"], "shots": [
            {"id": s["id"], "need": s["take"]["need"], "route": s["take"]["route"],
             "preview": files(i)[0], "cue_frame": s["cue"] - s["in"],
             "missing": [n for n in sources(s) if not inside(folder, n).is_file()]} for i, s in enumerate(shots)]}
    gate = engine.gate_status(folder, manifest)["script"]
    check(gate["state"] == "approved", "Current script sign-off required.")
    script = gate["version"]
    engine.check_export(folder, manifest, script)
    if action == "batch":
        reviewed(folder, plan, proof, script)
        rendered = []
        for i, shot in enumerate(shots):
            try:
                reviewed(folder, plan, i, script, False)
            except (ValueError, FileNotFoundError):
                rendered.append(execute(root, slug, "render", shot["id"]))
        return {"rendered": rendered, "reused": len(shots) - len(rendered)}
    base = inside(folder, "build/local")
    check(base.resolve() == base, "Use an ordinary build/local folder inside the project.")
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        if action == "assemble":
            conform(folder, plan, script, fps, Path(tmp))
            outputs = manifest.setdefault("outputs", [])
            manifest["outputs"] = [item for item in outputs if item != MASTER] + [MASTER]
            manifest["next_action"] = "Review the local master at speed, silent and audio-only before final-cut submission."
            engine.save_manifest(folder / "project.json", manifest)
            return {"candidate": MASTER, "frames": plan["frames"]}
        check(key in ids, "Select a shot with --shot ID.")
        index = ids.index(key)
        if index != proof:
            reviewed(folder, plan, proof, script)
        shot = shots[index]
        video, receipt = files(index)
        if action == "render":
            source = record(folder, plan, shot, script)
            target = render(folder, shot, cfg, fps, Path(tmp))
            check(source == record(folder, plan, shot, script), "Source changed during render.")
            cue = shot["cue"] - shot["in"]
            start = max(0, min(cue - 2, shot["out"] - shot["in"] - 5))
            strip = Path(tmp) / "cue.jpg"
            run("ffmpeg", "-i", target, "-vf",
                f"trim=start_frame={start},scale=256:-2,tile=5x1", "-frames:v", "1", "-q:v", "2", strip)
            strip.replace(inside(folder, video).with_suffix(".jpg"))
            target.replace(inside(folder, video))
            data = {"source": source, "output": engine.fingerprint(folder, [video])}
        else:
            check(action == "review" and filled(note), "Record what passed with --note.")
            data = reviewed(folder, plan, index, script, False)
            data["review"] = note
        engine.save_manifest(inside(folder, receipt), data)
        return {"shot": key, "file": video, "cue_strip": str(Path(video).with_suffix(".jpg")),
                "reviewed": "review" in data}
