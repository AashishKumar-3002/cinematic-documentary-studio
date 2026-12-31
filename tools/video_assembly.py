"""Publish one offline, frame-accurate MP4 from a passing sequence and its selections."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from tools import local_cut, video_batch as batch, video_characters as assets, video_reference
from tools.director import check
from tools.studio_runtime import find_tool, frame_passthrough
from tools.video_registry import linked
from tools.video_scene import inspect_clip


def inputs(root):
    """Reject stale reports, moved media and superseded or unreviewed selections."""
    index = root / "sequence.json"
    check(not linked(index), "Linked sequence report")
    report = batch.read(index)
    shots = report["shots"]
    check(report["format"] == "studio-sequence-v1" and report["status"] == "passed"
          and isinstance(shots, dict) and shots and report.get("order", list(shots)) == list(shots),
          "Expected a complete passing sequence in original shot order")
    approved = {}
    rows, cursor = [], 0
    for name, shot in shots.items():
        assets.identifier(name)
        check(shot["status"] in ("accepted","reused"), f"{name} needs review")
        path = local_cut.inside(root, shot["video"])
        parts = path.relative_to(root).parts
        check(len(parts) >= 4 and parts[0] == name and not any(linked(p) for p in
              (path, *path.parents[:len(parts)-1])), f"Invalid take path for {name}")
        cache = root / name / parts[1]
        check(not linked(cache/"inputs.json"), "Linked input receipt")
        evidence = batch.read(cache/"inputs.json")
        spec = evidence["shot"]
        check(batch.fingerprint(evidence) == cache.name and spec["id"] == name,
              f"Changed shot inputs for {name}")
        selected = batch.selection(cache)
        check(selected and selected["sha256"] == shot["sha256"]
              and selected["seed"] == shot["seed"] and cache / selected["video"] == path
              and selected["review"]["passed"] is True and not selected["review"]["events"],
              f"Missing, changed or unreviewed selection for {name}")
        if "world" in selected or "world_policy" in shot:
            check(selected.get("world") and batch.fingerprint(selected["world"]) == shot.get("world_policy")
                  and selected["review"].get("world") == shot.get("world"),
                  f"Changed world review for {name}")
        count = spec["frames"]
        size = inspect_clip(path, count)
        check(size == selected["review"]["size"] and count == selected["review"]["frames"],
              f"Review geometry changed for {name}")
        parent = spec["source"].get("continue_from")
        check(shot.get("continue_from") == parent, f"Changed handoff for {name}")
        if parent:
            check(rows and rows[-1]["id"] == parent and
                  rows[-1]["sha256"] == spec["source"]["previous_sha256"]
                  and selected["review"]["conditioning"]["verified"] is True,
                  f"Stale or unverified predecessor for {name}")
            w,h = rows[-1]["size"]
            check(size[0]*h == size[1]*w, f"Aspect ratio changed at continuation {name}. Use a cut.")
        match = spec["source"].get("match_from")
        check(shot.get("match_from") == match, f"Changed cut reference for {name}")
        if match:
            check(match in approved and approved[match] == spec["source"]["previous_sha256"]
                  and selected["review"]["conditioning"]["verified"] is True,
                  f"Stale or unverified cut reference for {name}")
        approved[name] = selected["sha256"]
        audio = bool(local_cut.run("ffprobe","-select_streams","a:0","-show_entries","stream=index",
                                   "-of","csv=p=0",path).strip())
        skip = int(bool(parent))
        end = cursor + count - skip
        rows.append(dict(id=name, video=shot["video"], sha256=shot["sha256"], size=size, audio=audio,
                         source_frames=count, trim_start=skip, start=cursor, end=end,
                         selection=assets.digest(cache/"selected.json")))
        cursor = end
    return rows


def pair(path, start):
    """Inspect two decoded frames without seeking to a rounded timestamp."""
    import numpy as np
    raw = local_cut.run("ffmpeg", "-nostdin", "-protocol_whitelist", "file", "-i", path, "-map", "0:v:0",
                        "-vf", f"trim=start_frame={start}:end_frame={start+2},scale=96:54:flags=area",
                        "-frames:v", "2", "-pix_fmt", "rgb24", "-f", "rawvideo", "-")
    return np.frombuffer(raw, dtype=np.uint8).reshape(2,54,96,3).astype(np.float32)


def joins(root, rows):
    results = []
    for a,b in zip(rows,rows[1:]):
        if b["trim_start"] == 0:
            continue
        _, last = pair(root/a["video"], a["source_frames"]-2)
        first, kept = pair(root/b["video"], 0)
        overlap = video_reference.compare(last, first)
        step = video_reference.compare(last, kept)
        check(overlap["verified"] and step["verified"],
              f"Visible jump at {a['id']} to {b['id']}, frame {b['start']}. Inspect the seam.")
        results.append(dict(frame=b["start"], before=a["id"], after=b["id"], overlap=overlap, step=step))
    return results


def audio_track(root, rows, stage):
    # Each frame occupies exactly 2,000 stereo samples at 48 kHz and 24 fps.
    # Decode before trimming, so AAC priming never shifts the next shot.
    target = stage / "mix.pcm"
    with target.open("wb") as out:
        for row in rows:
            samples = (row["end"] - row["start"]) * 2000
            if row["audio"]:
                start = row["trim_start"] * 2000
                piece = stage / "piece.pcm"
                local_cut.run("ffmpeg", "-nostdin", "-protocol_whitelist", "file", "-i", root/row["video"],
                              "-map","0:a:0", "-af", f"aresample=48000:async=1:first_pts=0,atrim=start_sample={start}"
                              f",apad=whole_len={samples},atrim=end_sample={samples}",
                              "-ac","2","-f","s16le",piece)
                check(piece.stat().st_size == samples*4, "Unexpected PCM sample count")
                with piece.open("rb") as audio:
                    shutil.copyfileobj(audio, out)
                piece.unlink()
            else:
                out.seek(samples*4, 1)
        out.truncate()
    return target


def encode(root, rows, target, mix, *, lossless=False):
    """Only one decoder is active, even for a long edit. Feed a continuous 24 fps clock."""
    ffmpeg = find_tool("ffmpeg")
    sync = frame_passthrough(ffmpeg)
    width, height = rows[0]["size"]
    args = [ffmpeg, "-v","error","-nostdin","-f","rawvideo","-pix_fmt","yuv420p",
            "-s",f"{width}x{height}", "-r","24","-i","pipe:0"]
    if mix:
        args += ["-f","s16le","-ar","48000","-ac","2","-i",mix,"-map","0:v:0","-map","1:a:0",
                 "-c:a","aac","-b:a","192k"]
    args += ["-c:v","libx264","-crf","0" if lossless else "16","-movflags","+faststart",target]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as encoder:
        for row in rows:
            filters = [f"trim=start_frame={row['trim_start']}"]
            if row["size"] != [width,height]:
                filters += [f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2",
                            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2", "setsar=1"]
            cmd = [ffmpeg, "-v","error","-nostdin","-protocol_whitelist","file","-i",root/row["video"],
                   "-map","0:v:0","-vf",",".join(filters), *sync,
                   "-pix_fmt","yuv420p","-f","rawvideo","pipe:1"]
            with subprocess.Popen(cmd, stdout=subprocess.PIPE) as decoder:
                shutil.copyfileobj(decoder.stdout, encoder.stdin, 1024*1024)
            check(decoder.returncode == 0, f"Could not decode {row['id']}")
    check(encoder.returncode == 0, "Could not encode master")


def assemble(source, out, *, silent=False, audio=None, lossless=False):
    check(not (silent and audio), "Choose --silent or --audio")
    root = source.resolve()
    check(not out.exists() and not linked(out), "Choose a new folder for the master")
    rows = inputs(root)
    seams = joins(root, rows)
    frames = rows[-1]["end"]
    out.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp)
        result = stage/"result"
        result.mkdir()
        movie = result/"master.mp4"
        keep = not silent
        if audio:
            from tools import video_mix, video_score
            if audio.is_file():
                board = dict(shots=[dict(r,frames=r["source_frames"],follow=bool(r["trim_start"])) for r in rows],
                             frames=frames)
                video_score.prepare(audio, result/"audio", board, fixed=True)
                audio = result/"audio"
            keep = video_mix.inspect(audio.absolute(), rows)["source_db"] is not None
        mix = audio_track(root, rows, stage) if keep and any(r["audio"] for r in rows) else None
        if audio:
            mix = video_mix.mix(audio,rows,stage,result,mix)
        encode(root, rows, movie, mix, lossless=lossless)
        local_cut.verify(movie, 24, frames, sound=bool(mix))
        check(inputs(root) == rows, "Selections changed during export")
        batch.write(result/"timeline.json", dict(format="studio-master-v1", video_crf=0 if lossless else 16, fps=24, frames=frames, size=rows[0]["size"],
                    audio="directed" if audio else "source" if mix else "silent", sha256=assets.digest(movie), shots=rows, joins=seams))
        check(not out.exists() and not linked(out), "Master folder appeared during export")
        result.rename(out)
    print(out/"master.mp4")
    return 0


def main(argv):
    parser = argparse.ArgumentParser(prog="video.py assemble", description=__doc__)
    parser.add_argument("sequence", type=Path, help="Folder containing sequence.json")
    parser.add_argument("--out", required=True, type=Path, help="New directory for master.mp4 and timeline.json")
    parser.add_argument("--audio", type=Path, help="Audio direction JSON or prepared audio folder")
    parser.add_argument("--silent", action="store_true", help="Discard all source audio")
    args = parser.parse_args(argv)
    try:
        return assemble(args.sequence, args.out, silent=args.silent, audio=args.audio)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        print("Assembly stopped:", exc, file=sys.stderr)
        return 1
