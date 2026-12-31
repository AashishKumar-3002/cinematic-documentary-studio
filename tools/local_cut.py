"""Offline shot renderer and conform for directed projects. No provider or job queue."""
from fractions import Fraction
import hashlib
import time
import json
import math
import os
from pathlib import Path
import subprocess
import shutil
import tempfile

from tools import quality_selection
from tools import shot_engines as backends, shot_review, director, production_engine as engine
from tools.director import check, filled, read
from tools.studio_runtime import find_tool

ROUTES = backends.ROUTES
MASTER = "build/local/master.mp4"
RECEIPT = "build/local/conform.json"


def capabilities(root=None):
    report = backends.registry(root or Path.cwd())
    if root:
        from tools.dashboard import inventory
        report["detected"] = {k: v["purpose"] for k, v in inventory(root, report["tools"]).items() if v["found"]}
    return report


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
    check(filled(cfg.get("audio")), "Specify the final audio mix path, generated or silent.")
    check(cfg["audio"] in ("silent", "generated") or Path(cfg["audio"]).suffix.lower() in
          (".wav", ".flac", ".ogg", ".mp3", ".m4a"), "Use a local audio mix, generated or silent.")
    moving = []
    for shot in plan["shots"]:
        quality_selection.policy(plan, shot)
        take = shot.get("take")
        key = shot["id"]
        check(isinstance(take, dict), f"{key} needs a take.")
        route, need = take.get("route"), take.get("need")
        check(filled(route) and need in backends.ALL, f"{key}: specify a route and need.")
        list(backends.candidates(take))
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
    if route == "ltx":
        from tools import local_video_ai
        names = local_video_ai.inputs(take)
    elif route in ("puppet","rig3d"):
        voices = take.get("voices",{})
        check(isinstance(voices,dict), "Map actor IDs to WAV stems.")
        speech = take.get("speech",{})
        check(isinstance(speech,dict) and (route=="puppet" or not speech),"Speech cues need the puppet route.")
        names = [take.get("src"),take.get("cast"),*voices.values(),*speech.values()]
        if route == "puppet":
            skins,objects = take.get("skins",{}),take.get("objects",{})
            check(isinstance(skins,dict) and isinstance(objects,dict),"Use named skins and objects.")
            for parts in skins.values():
                required = {"head","torso","arm","forearm","hand","thigh","shin","foot"}
                check(isinstance(parts,dict) and required <= parts.keys(),"Incomplete puppet skin.")
                names.extend(parts.values())
            names.extend(objects.values())
            if "background" in take:
                names.append(take["background"])
    elif route == "layers":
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
    deps = take.get("dependencies", [])
    check(isinstance(deps, list), "List supporting files in dependencies.")
    names = [*names, *deps]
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
    try:
        result = subprocess.run([find_tool(tool), "-v", "error", *args], capture_output=True,
                                timeout=int(os.getenv("STUDIO_TIMEOUT", "3600")))
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{tool} timed out. Check STUDIO_TIMEOUT.") from exc
    check(result.returncode == 0, result.stderr.decode(errors="replace")[-1000:] or f"{tool} failed")
    return result.stdout


class NoVisibleMotion(ValueError):
    """A valid encoded clip failed the motion requirement."""


def verify(path, fps, count, moving=False, sound=False, *, localized=False):
    """Verify complete media and, optionally, spatially localized motion.

    The default full-frame threshold is intentionally unchanged. A controlled
    performance may move only a small limb against an otherwise still frame;
    opt in to a higher-resolution tile check for that route.
    """
    data = json.loads(run("ffprobe", "-count_frames", "-show_streams", "-of", "json", path))
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), {})
    check(video.get("nb_read_frames") == str(count) and video.get("r_frame_rate") == str_rate(fps),
          f"Expected {count} frames at {fps} fps. Check source duration.")
    if sound:
        audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), {})
        check(abs(float(audio.get("duration", 0)) - float(count / fps)) <= max(.05, 1 / float(fps)),
              "Audio mix does not cover the cut.")
    metrics = {"frames": count, "fps": str(fps)}
    if moving:
        w, h = (96, 54) if localized else (48, 27)
        raw = run("ffmpeg", "-i", path, "-map", "0:v:0", "-an",
                  "-vf", f"scale={w}:{h},format=gray", "-fps_mode", "passthrough",
                  "-c:v", "rawvideo", "-pix_fmt", "gray", "-threads", "1",
                  "-f", "rawvideo", "-")
        pixels = w * h
        check(len(raw) == pixels * count, "Could not decode the complete video for motion verification.")
        first = raw[:pixels]
        changes = [sum(abs(a-b) for a, b in zip(raw[i-pixels:i], raw[i:i+pixels])) / pixels
                   for i in range(pixels, len(raw), pixels)]
        metrics["changed_pairs"] = sum(d > 0.5 for d in changes)
        metrics["max_luma_step"] = round(max(changes, default=0), 3)
        global_change = any(sum(abs(a-b) for a, b in zip(first, raw[i:i+pixels])) > pixels // 2
                            for i in range(pixels, len(raw), pixels))
        local_change = False
        if localized:
            # At least eight appreciably changed pixels in an 8x9 tile over
            # multiple frames. This admits a hand/face gesture, not single
            # pixel noise or a single corrupt frame. It is not a pose check.
            tile_w, tile_h = 8, 9
            local_frames = 0
            max_tile_pixels = 0
            for i in range(pixels, len(raw), pixels):
                tiles = [0] * (w // tile_w * (h // tile_h))
                for j, (a, b) in enumerate(zip(first, raw[i:i+pixels])):
                    if abs(a-b) >= 12:
                        y, x = divmod(j, w)
                        tiles[(y // tile_h) * (w // tile_w) + x // tile_w] += 1
                peak = max(tiles)
                max_tile_pixels = max(max_tile_pixels, peak)
                local_frames += peak >= 8
            metrics.update(local_motion_frames=local_frames, max_changed_tile_pixels=max_tile_pixels)
            local_change = local_frames >= min(3, count-1) and count > 1
        if not (global_change or local_change):
            raise NoVisibleMotion("No visible change in motion shot.")
    return metrics


def str_rate(fps):
    return f"{fps.numerator}/{fps.denominator}"


def render(folder, shot, cfg, fps, temp, external=None):
    take = shot["take"]
    count = shot["out"] - shot["in"]
    route = take["route"]
    w, h = cfg["size"]
    if route in ("layers", "frames", "puppet"):
        if route == "puppet":
            from tools.character_motion import load_take
            from tools.character_draw import render_sequence
            frames,cast = load_take(folder,take,count,fps)
            render_sequence(frames,cast,temp,(w,h),folder,take)
        elif route == "layers":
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
        src = external or inside(folder, take["src"])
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
    return target, verify(target, fps, count, take["need"] != "hold")


def choice(shot, index):
    options = list(backends.candidates(shot["take"]))
    check(type(index) is int and 0 <= index < len(options), "Unknown take candidate.")
    return {**shot, "take": options[index]}


def shortlist(folder, shot, inventory):
    rows = []
    for i, take in enumerate(backends.candidates(shot["take"])):
        names = sources({**shot, "take": take})
        missing = [n for n in names if not inside(folder, n).is_file()]
        reason = backends.blocked(take, inventory)
        if not reason and missing:
            reason = f"Missing source: {missing[0]}"
        rows.append({"index": i, "route": take["route"], "missing": missing,
                     "reason": reason, "quality": take.get("quality", 0)})
    return rows


def dispatch(folder, plan, index, script, inventory, temp, fps, benchmark):
    shot = plan["shots"][index]
    cfg = plan["delivery"]
    rows = shortlist(folder, shot, inventory)
    machine = backends.machine_key(inventory)
    stats = inside(folder, f"build/local/bench-{machine}-{index}.json")
    history = read(stats) if stats.exists() else {}
    for row in rows:
        if row["reason"]:
            continue
        i = row["index"]
        path = inventory["routes"][row["route"]]["runtime"]
        try:
            row["runtime"] = backends.runtime_id(path)
            if row["route"] in ("threejs", "hyperframes", "remotion"):
                row["runtime"].extend(backends.runtime_id(inventory["tools"][k]) for k in ("node", "browser"))
        except OSError as exc:
            row["reason"] = str(exc)
            continue
        old = history.get(str(i), {})
        if (old.get("runtime") == row["runtime"] and type(old.get("seconds")) in (float, int)
                and not old.get("reason")):
            try:
                if old.get("source") == record(folder, plan, shot, script, i):
                    row["previous_seconds"] = old["seconds"]
                    peak = old.get("peak_rss_mb", 0)
                    free = inventory["hardware"]["available_mb"]
                    if free and isinstance(peak, (int, float)) and peak > free:
                        row["reason"] = f"Previous peak {peak} MiB exceeds available {free} MiB."
            except (ValueError, OSError) as exc:
                row["reason"] = str(exc)
    rows.sort(key=lambda r: (-r["quality"], r.get("previous_seconds", float("inf")), r["index"]))
    attempts = []
    target = None
    best = None
    config = quality_selection.policy(plan, shot)
    for row in rows:
        i = row["index"]
        attempts.append(row)
        if row["reason"]:
            continue
        selected = choice(shot, i)
        take = selected["take"]
        work = temp / str(i)
        work.mkdir()
        finish = backends.monitor(row) if benchmark else None
        start = time.monotonic()
        try:
            before = record(folder, plan, shot, script, i)
            external = None
            if take["route"] in backends.EXTERNAL:
                external = backends.external(take, folder, work, row["runtime"][0],
                                             shot["out"] - shot["in"], fps, run, inventory["tools"], cfg["size"])
            if take["route"] == "ltx":
                from tools import local_video_ai
                count = shot["out"] - shot["in"]
                result, row["generation"] = local_video_ai.generate(folder, take, work, cfg["size"], count, fps)
                row["checks"] = verify(result, fps, count, True)
            else:
                result, row["checks"] = render(folder, selected, cfg, fps, work, external)
            if os.getenv("STUDIO_VISION_RETRY") == "1":
                row["vision"] = shot_review.assess(result, selected, run)
                check(row["vision"]["verdict"] != "revise", "Local model requested a revision.")
            check(before == record(folder, plan, shot, script, i), "Source changed during render.")
            row["bytes"] = result.stat().st_size
            row["source"] = before
            video, receipt = files(index)
            previous_path = inside(folder, receipt)
            decision_path = inside(folder, video).with_suffix(".vision.json")
            if not benchmark and decision_path.is_file():
                previous_decision = read(decision_path)
                if previous_decision.get("verdict") != "pass":
                    with result.open("rb") as stream:
                        digest = hashlib.file_digest(stream, "sha256").hexdigest()
                    check(previous_decision.get("output") != {video: digest}, "Unresolved take already assessed.")
            if not benchmark and previous_path.is_file():
                prior = read(previous_path)
                if prior.get("assessment", {}).get("verdict") in ("revise", "uncertain"):
                    with result.open("rb") as stream:
                        digest = hashlib.file_digest(stream, "sha256").hexdigest()
                    check(prior.get("output") != {video: digest}, "Unresolved take already assessed.")
            if config and not benchmark:
                reference = inside(folder, config["reference"]) if config["reference"] else None
                row["visual"] = quality_selection.evaluate(result, work, shot, config, reference)
                check(not row["visual"]["reasons"], ", ".join(row["visual"]["reasons"]))
                if best is None or quality_selection.rank(row) < quality_selection.rank(best):
                    target = temp / "best.mp4"
                    result.replace(target)
                    best = row
            else:
                target = result
                best = row
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            row["reason"] = str(exc)[-650:]
        finally:
            row["seconds"] = round(time.monotonic() - start, 4)
            if finish:
                finish()
        if not benchmark and not config and not row["reason"]:
            break
        shutil.rmtree(work)
    report = {"shot": shot["id"], "machine": machine, "attempts": attempts,
              "hardware": inventory["hardware"]}
    if best and not benchmark:
        report["selected"] = best["index"]
    engine.save_manifest(inside(folder, f"build/local/attempts-{index}.json"), report)
    if benchmark:
        engine.save_manifest(stats, {str(row["index"]): row for row in attempts})
        return None, report
    if target is None:
        raise ValueError("No successful route. " + " | ".join(
            f'{r["route"]}: {r["reason"]}' for r in attempts))
    return target, report


def record(folder, plan, shot, script, index=0):
    names = sources(choice(shot, index))
    config = quality_selection.policy(plan, shot)
    if config and config["reference"]:
        names.append(config["reference"])
    for name in names:
        path = inside(folder, name)
        check(path.is_file() and not path.resolve().is_relative_to(folder / "build/local"),
              f"Missing or recursive source: {name}")
    context = [script, plan["spec"], plan["delivery"]["size"], plan["canon"], shot]
    selected = choice(shot, index)["take"]
    if selected["route"] == "ltx":
        from tools import local_video_ai
        resolved, info = local_video_ai.resolved_model(selected)
        context.append(info["sha256"])
        if resolved is not selected:
            context.append(resolved)
    if config:
        context.append(config)
    digest = hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest()
    return {"context": digest, "inputs": engine.fingerprint(folder, names)}


def files(index):
    stem = f"build/local/shot-{index:06}"
    return stem + ".mp4", stem + ".json"


def reviewed(folder, plan, index, script, approved=True, reassess=False):
    shot = plan["shots"][index]
    video, receipt = files(index)
    path = inside(folder, receipt)
    check(path.is_file(), f'Render {shot["id"]} first.')
    data = read(path)
    check(data.get("source") == record(folder, plan, shot, script, data.get("selected", 0)) and
          data.get("output") == engine.fingerprint(folder, [video]), f'Stale take: {shot["id"]}')
    quality_selection.require(data, quality_selection.policy(plan, shot))
    decision = inside(folder, video).with_suffix(".vision.json")
    if not reassess:
        check(data.get("assessment", {}).get("verdict", "pass") == "pass",
              "Unresolved model assessment. Reassess or replace this take.")
    if not reassess and decision.is_file():
        assessment = read(decision)
        if assessment.get("output") == data["output"]:
            check(assessment.get("verdict") == "pass", "Unresolved model assessment. Reassess or replace this take.")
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
    if audio not in ("silent", "generated"):
        inside(folder, audio)
        names.append(audio)
    return list(dict.fromkeys(names))


def generated_mix(folder, plan, fps, temp):
    """Place each decoded stereo track on the frame clock without accumulating AAC padding."""
    import wave
    mix = temp / "generated.wav"
    heard = False
    with wave.open(str(mix), "wb") as out:
        out.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
        for i, shot in enumerate(plan["shots"]):
            path = inside(folder, files(i)[0])
            length = round(shot["out"] * 48000 / fps) - round(shot["in"] * 48000 / fps)
            tracks = run("ffprobe", "-select_streams", "a:0", "-show_entries", "stream=index",
                         "-of", "csv=p=0", path)
            pcm = b""
            if tracks.strip():
                pcm = run("ffmpeg", "-nostdin", "-i", path, "-map", "0:a:0", "-ar", "48000",
                          "-ac", "2", "-f", "s16le", "-")
                heard = heard or any(pcm)
            out.writeframes(pcm[:length * 4].ljust(length * 4, b"\x00"))
    check(heard, "No shot audio found. Choose silent or provide a mix.")
    return mix


def conform(folder, plan, script, fps, temp):
    names = evidence(folder, plan, script)
    before = engine.fingerprint(folder, names)
    playlist = temp / "cuts.txt"
    playlist.write_text("".join(f"file '../shot-{i:06}.mp4'\n" for i in range(len(plan["shots"]))),
                        encoding="ascii")
    args = ["-f", "concat", "-safe", "0", "-i", playlist]
    audio = plan["delivery"]["audio"]
    if audio == "silent":
        args += ["-map", "0:v:0", "-an"]
    else:
        mix = generated_mix(folder, plan, fps, temp) if audio == "generated" else inside(folder, audio)
        args += ["-protocol_whitelist", "file", "-format_whitelist", "wav,mp3,flac,mov,ogg",
                 "-i", mix, "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac",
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
        inventory = capabilities(root)
        return {**inventory, "proof": cfg["proof"], "shots": [
            {"id": s["id"], "need": s["take"]["need"], "route": s["take"]["route"],
             "preview": files(i)[0], "cue_frame": s["cue"] - s["in"],
             "candidates": shortlist(folder, s, inventory)} for i, s in enumerate(shots)]}
    gate = engine.gate_status(folder, manifest)["script"]
    check(gate["state"] == "approved", "Current script sign-off required.")
    script = gate["version"]
    engine.check_export(folder, manifest, script)
    if action == "correct":
        check(cfg.get("visual_review") is not None, "Configure delivery.visual_review first.")
        check(key is None or key in ids, "Unknown shot.")
        summary = {"reused": [], "replaced": [], "failed": {}}
        for i in ([ids.index(key)] if key else [proof] + [n for n in range(len(ids)) if n != proof]):
            if i != proof:
                reviewed(folder, plan, proof, script)
            try:
                reviewed(folder, plan, i, script, False)
                summary["reused"].append(ids[i])
                continue
            except (ValueError, FileNotFoundError):
                pass
            try:
                execute(root, slug, "render", ids[i])
                summary["replaced"].append(ids[i])
                if i == proof:
                    summary["review_proof"] = ids[i]
                    return summary
            except (ValueError, OSError) as exc:
                summary["failed"][ids[i]] = str(exc)
                if i == proof:
                    break
        check(not summary["failed"], json.dumps(summary))
        return summary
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
        if action in ("render", "benchmark"):
            target, report = dispatch(folder, plan, index, script, backends.registry(root),
                                      Path(tmp), fps, action == "benchmark")
            if action == "benchmark":
                return report
            winner = next(row for row in report["attempts"] if row["index"] == report["selected"])
            check(winner["source"] == record(folder, plan, shot, script, winner["index"]),
                  "Winning inputs changed during comparison.")
            decision = inside(folder, video).with_suffix(".vision.json")
            if decision.is_file():
                previous = read(decision)
                with target.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                check(previous.get("verdict") == "pass" or previous.get("output") != {video: digest},
                      "Same unresolved take. Supply another candidate or reassess.")
            cue = shot["cue"] - shot["in"]
            start = max(0, min(cue - 2, shot["out"] - shot["in"] - 5))
            strip = Path(tmp) / "cue.jpg"
            run("ffmpeg", "-i", target, "-vf",
                f"trim=start_frame={start},scale=256:-2,tile=5x1", "-frames:v", "1", "-q:v", "2", strip)
            strip.replace(inside(folder, video).with_suffix(".jpg"))
            target.replace(inside(folder, video))
            data = {"source": winner["source"], "selected": winner["index"],
                    "routing": report, "output": engine.fingerprint(folder, [video])}
            if "visual" in winner:
                data["visual"] = winner["visual"]
        elif action == "assess":
            data = reviewed(folder, plan, index, script, False, reassess=True)
            result = shot_review.assess(inside(folder, video), shot, run)
            check(data == reviewed(folder, plan, index, script, False, reassess=True), "Take changed during assessment.")
            data["assessment"] = result
            if result["verdict"] != "pass":
                data.pop("review", None)
            engine.save_manifest(inside(folder, receipt), data)
            engine.save_manifest(inside(folder, video).with_suffix(".vision.json"),
                                 {**result, "output": data["output"]})
            return result
        else:
            check(action == "review" and filled(note), "Record what passed with --note.")
            data = reviewed(folder, plan, index, script, False)
            data["review"] = note
        engine.save_manifest(inside(folder, receipt), data)
        return {"shot": key, "file": video, "routing": data.get("routing"), "cue_strip": str(Path(video).with_suffix(".jpg")),
                "reviewed": "review" in data}
