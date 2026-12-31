"""Run a local production from a frozen story, with resumable, verified handoffs."""

import argparse
import copy
import http.client
import json
import os
import shutil
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import (
    hybrid,
    hybrid_routes,
    production,
    story_direct,
    story_plan,
    video_batch,
)
from tools.director import check
from tools.video_characters import digest
from tools.video_registry import linked

FORMAT = "studio-production-v1"
PATHS = ("image", "world", "audio", "pose_model", "image_model")
NUMBERED = ("clip", "art", "guide", "overlay", "scene", "checks")


def options(parser):
    parser.prog = "video.py produce"
    parser.description = __doc__
    parser.epilog = (
        "Continue with video.py produce --resume DIR or inspect with --status DIR."
    )
    parser.set_defaults(quality="production")
    voice = parser.add_mutually_exclusive_group()
    voice.add_argument(
        "--narrate",
        action="store_true",
        help="Read the exact action text as local offscreen narration",
    )
    voice.add_argument(
        "--narration",
        type=Path,
        help="One offscreen line per beat. Use a dash for a pause",
    )
    parser.add_argument(
        "--voice-name", help="Voice installed in the local system speech engine"
    )
    parser.add_argument(
        "--max-shots",
        type=int,
        help="Refuse a longer plan before starting any rendering",
    )


def snapshot(args):
    """Keep only data. Re-resolve local executables and accelerators on each invocation."""
    text = args.file.read_text(encoding="utf-8-sig") if args.file else args.prompt
    board = story_plan.compile_story(
        text,
        studio=args.studio,
        style=args.style,
        context=args.context,
        transition=args.transition,
        frames=args.frames,
        seed=args.seed,
        model=args.planner_model,
    )
    count = len(board["shots"])
    check(
        args.max_shots is None or 0 < count <= args.max_shots,
        f"Plan has {count} shots. Check --max-shots",
    )
    check(
        0 < args.guide_strength <= 1
        and -3 <= args.exposure <= 3
        and 0 <= args.bloom <= 1,
        "Invalid guide, bloom or exposure",
    )
    check(
        args.image_model or args.art_variants == 1,
        "Multiple art variants require --image-model",
    )
    args.lines = []
    if args.narration or args.narrate:
        check(args.audio in (None, Path("auto")), "Choose narration or an audio score")
        args.narrate = True
        args.lines = (
            [
                line.strip()
                for line in args.narration.read_text(encoding="utf-8-sig").splitlines()
            ]
            if args.narration
            else [row["action"] for row in board["shots"]]
        )
        check(
            len(args.lines) == count
            and all(args.lines)
            and any(s != "-" for s in args.lines),
            "Give one narration line per beat, with a dash for a pause",
        )
    check(
        not args.voice_name or args.narrate,
        "Choose --narrate or --narration with --voice-name",
    )
    inputs = {}

    def freeze(path):
        path = path.expanduser().resolve(strict=True)
        inputs[str(path)] = digest(path)
        return str(path)

    for key in NUMBERED:
        entries = hybrid_routes.numbered(getattr(args, key), count)
        setattr(args, key, [f"{n}={freeze(path)}" for n, path in entries.items()])
    for key in PATHS:
        path = getattr(args, key)
        if path:
            if key == "image_model":
                value = str(path.expanduser().resolve())
            elif key == "audio" and str(path) in ("source", "auto"):
                value = str(path)
            else:
                value = freeze(path)
            setattr(args, key, value)
    # Also pin authored recordings, cue sheets and sound beds used by the mixer.
    if args.audio and args.audio not in ("source", "auto"):
        from tools import local_cut

        path = Path(args.audio)
        score = video_batch.read(path)
        refs = [score.get("cast")]
        for item in score.get("lines", []):
            refs.extend((item.get("recording"), item.get("cues")))
        refs.extend(track.get("file") for track in score.get("tracks", []))
        for name in filter(None, refs):
            freeze(local_cut.inside(path.parent, name))
    config = {
        k: v
        for k, v in vars(args).items()
        if k not in ("prompt", "file", "out", "narration", "plan_only", "install")
    }
    return {"board": board, "options": config, "inputs": inputs}


def settings(spec, folder, install, wait):
    a = argparse.Namespace(**spec["options"])
    for name in PATHS:
        if getattr(a, name):
            setattr(a, name, Path(getattr(a, name)))
    a.out = folder
    a.plan_only = False
    a.install = install
    a.job_limits = True
    if wait is not None:
        a.wait = wait
    production.configure(a)
    return a


@contextmanager
def exclusive(root):
    """An OS lock is released on process death, including Windows crashes."""
    path = root / ".producer.lock"
    check(not linked(path), "Linked job lock")
    with path.open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt

                if lock.tell() == 0:
                    lock.write(b"0")
                    lock.flush()
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("Another producer holds this job") from exc
        yield


def inventory(folder, *, project=False):
    files = {}
    for base, dirs, names in os.walk(folder):
        directory = Path(base)
        if project and directory == folder:
            dirs[:] = [d for d in dirs if d not in ("takes", "edit", "finish")]
            names = [n for n in names if n not in ("hybrid.json", "contact-sheet.html")]
        check(
            not any(linked(directory / n) for n in dirs + names), "Linked job artifact"
        )
        for name in names:
            path = directory / name
            files[path.relative_to(folder).as_posix()] = digest(path)
    return files


def save(root, job, state, **fields):
    job.update(state=state, **fields)
    video_batch.write(root / "job.json", job)
    print("Production", state, root, flush=True)


def stage(root, job, *, preview, install, wait):
    """Publish a complete input tree atomically. Never leave a half-written plan for rendering."""
    spec = job["spec"]

    def unchanged():
        for name, sha in spec["inputs"].items():
            check(digest(Path(name)) == sha, f"Source changed since planning: {name}")

    unchanged()
    with TemporaryDirectory(dir=root) as temp:
        folder = Path(temp) / "project"
        a = settings(spec, folder, install and not preview, wait)
        a.plan_only = preview
        mode = (
            "narration"
            if a.narrate
            else "auto"
            if a.auto_sound
            else "directed"
            if a.audio
            else "source"
        )
        if preview:
            a.audio = None
        _, board, plan = story_direct.prepare(a, compiled=copy.deepcopy(spec["board"]))
        report = {
            "format": "studio-hybrid-v1",
            "status": "planning",
            "quality": a.quality,
            "audio": mode,
        }
        hybrid.produce(a, folder, board, plan, report, stage_only=True)
        rows = report["shots"]
        job["estimate"] = {
            "shots": len(rows),
            "frames": board["frames"],
            "fps": 24,
            "drafts": sum(r["art"] == "cinematic" for r in rows),
            "stills": sum(r["art"] == "diffusion" for r in rows) * a.art_variants,
            "take_limit": sum(r["motion"] == "image-to-video" for r in rows)
            * a.max_renders,
        }
        unchanged()
        if preview:
            shutil.copyfile(folder / "storyboard.html", root / "storyboard.html")
            video_batch.write(root / "routes.json", report)
            save(root, job, "planned")
            return
        staged = {}
        for n, path in hybrid_routes.numbered(a.overlay, len(rows)).items():
            name = f"overlay-{n}{path.suffix.lower()}"
            shutil.copyfile(path, folder / name)
            check(
                digest(folder / name) == report["overlays"][n],
                "Overlay changed while staging",
            )
            staged[n] = name
        video_batch.write(folder / "routing.json", report)
        job["prepared"] = inventory(folder, project=True)
        job["overlays"] = staged
        save(root, job, "staging")
        folder.rename(root / "project")
        save(root, job, "prepared")


def restore(folder, job, install, wait):
    from tools import face_sources, fidelity

    check(
        not linked(folder)
        and all(not linked(folder / p) for p in ("takes", "edit", "finish")),
        "Linked project",
    )
    spec = job["spec"]
    a = settings(spec, folder, install, wait)
    board = video_batch.read(folder / "storyboard.json")
    plan = video_batch.read(folder / "plan.json")
    report = video_batch.read(folder / "routing.json")
    a.beats = board["shots"]
    a.look = report["look"]
    a.vision = (
        None if report["vision_policy"] == "technical_only" else report["vision_policy"]
    )
    a.auto_sound = report["audio"] == "auto"
    a.audio = folder / "audio" if (folder / "audio").is_dir() else None
    if a.quality == "production":
        fidelity.resolve(a, board["style"])
        face_sources.configure(a, len(a.beats))
        for n, row in enumerate(report["shots"], 1):
            if row.get("face_policy"):
                a.face_boxes[n] = row["face_policy"]["boxes"]
                a.face_methods[n] = row["face_detection"]
    return a, board, plan, report


def verify_edit(folder):
    from tools import cine_edit, video_assembly

    _, info = cine_edit.existing(folder / "edit")
    check(
        info["shots"] == video_assembly.inputs((folder / "takes").resolve()),
        "Edit differs from selected takes",
    )
    return info


def complete(root, job):
    folder = root / "project"
    final = folder / "finish"
    check(not linked(folder) and not linked(final), "Linked delivery")
    report = video_batch.read(final / "cinema.json")
    check(
        report["origin"]["master_sha256"] == job["edit_sha256"]
        and digest(final / "master.mp4") == report["sha256"],
        "Final video does not match the edit or report",
    )
    check(
        report["status"] == ("needs_review" if report["events"] else "technical_pass"),
        "Inconsistent review",
    )
    hashes = inventory(final)
    check(
        "review.html" in hashes and "cinema.json" in hashes, "Missing delivery reports"
    )
    delivery = dict(
        format="studio-delivery-v1",
        creative_review="pending",
        folder="project/finish",
        files=hashes,
        status=report["status"],
        events=report["events"],
        **{k: report[k] for k in ("frames", "fps", "size", "audio", "scaling")},
    )
    if "delivery" in job:
        check(
            job["delivery"] == delivery
            and video_batch.read(root / "delivery.json") == delivery,
            "Delivery changed",
        )
    else:
        video_batch.write(root / "delivery.json", delivery)
        save(root, job, report["status"], delivery=delivery)
    print(final / "review.html", flush=True)
    return 2 if report["events"] else 0


def advance(root, job, *, install=False, wait=None):
    folder = root / "project"
    if "delivery" in job:
        return complete(root, job)
    if job["state"] == "staging" and folder.exists():
        save(root, job, "prepared")
    if job["state"] in ("planned", "staging"):
        check(not folder.exists() and not linked(folder), "Unexpected project folder")
        stage(root, job, preview=False, install=install, wait=wait)
    check(not linked(folder) and folder.is_dir(), "Missing or linked prepared project")
    check(
        inventory(folder, project=True) == job["prepared"],
        "Staged inputs changed. Start a new job",
    )
    a, board, plan, report = restore(folder, job, install, wait)
    if job["state"] in ("prepared", "rendering", "deferred", "take_review"):
        if not (folder / "edit").exists():
            save(root, job, "rendering")
            status = story_direct.render(a, folder, board, plan)
            if status:
                state = {2: "take_review", 75: "deferred"}.get(status, "rendering")
                save(root, job, state)
                return status
        check(job["state"] == "rendering", "Unexpected edit folder")
        info = verify_edit(folder)
        hybrid.record_render(a, folder, report)
        video_batch.write(folder / "hybrid.json", report)
        save(
            root,
            job,
            "edited",
            selected=report,
            edit_sha256=info["sha256"],
            edit_files=inventory(folder / "edit"),
        )
    else:
        check(job["state"] in ("edited", "finishing"), "Unknown production stage")
        check(
            inventory(folder / "edit") == job["edit_files"],
            "Edit changed since assembly",
        )
        check(
            verify_edit(folder)["sha256"] == job["edit_sha256"], "Edit digest changed"
        )
        report = job["selected"]
    if not (folder / "finish").exists():
        save(root, job, "finishing")
        overlays = {
            int(n): video_batch.input_path(folder, name)
            for n, name in job["overlays"].items()
        }
        hybrid.finish(a, folder, plan, report, overlays)
    else:
        check(job["state"] == "finishing", "Unexpected finish folder")
        hybrid.record_finish(folder, report)
    video_batch.write(folder / "hybrid.json", report)
    return complete(root, job)


def load_job(root):
    path = root / "job.json"
    check(
        root.is_dir() and not linked(root) and not linked(path),
        "Use an existing local job",
    )
    job = video_batch.read(path)
    check(
        job["format"] == FORMAT
        and job["recipe"] == video_batch.fingerprint(job["spec"]),
        "Changed job recipe",
    )
    return job


def status(root, job):
    result = {k: job[k] for k in ("state", "estimate", "error", "delivery") if k in job}
    path = root / "project" / "takes" / "sequence.json"
    if path.is_file():
        seq = video_batch.read(path)
        result["shots"] = {
            name: row.get("status", "pending") for name, row in seq["shots"].items()
        }
        result["issues"] = {
            name: {
                key: row[key]
                for key in (
                    "reason",
                    "missing_features",
                    "missing_predecessor",
                    "missing_anchor",
                    "best_rejected",
                )
                if row.get(key)
            }
            for name, row in seq["shots"].items()
            if row["status"] in ("blocked", "rejected")
        }
        result["next"] = [
            name
            for name in seq["order"]
            if result["shots"].get(name) not in ("accepted", "reused")
        ]
        if seq.get("error"):
            result["error"] = seq["error"]
        if seq.get("interrupted_shot"):
            result["interrupted_shot"] = seq["interrupted_shot"]
    print(json.dumps(result, indent=2))
    return 0


def main(argv):
    try:
        if argv[:1] in (["--resume"], ["--status"]):
            p = argparse.ArgumentParser(prog="video.py produce " + argv[0])
            p.add_argument("folder", type=Path)
            if argv[0] == "--resume":
                p.add_argument("--wait", type=int)
                p.add_argument("--install", action="store_true")
            a = p.parse_args(argv[1:])
            root = a.folder.absolute()
            if argv[0] == "--status":
                return status(root, load_job(root))
            check(a.wait is None or a.wait >= 0, "Use a nonnegative wait")
            check(
                root.is_dir() and not linked(root),
                "Missing or linked production directory",
            )
            new = False
        else:
            a = story_direct.arguments(argv, hybrid=True, job=True)
            root = a.out.absolute()
            check(
                not root.exists() and not linked(root),
                "Choose a fresh destination or use --resume DIR",
            )
            spec = snapshot(copy.deepcopy(a))
            root.mkdir(parents=True)
            new = True
        with exclusive(root):
            if new:
                job = {
                    "format": FORMAT,
                    "spec": spec,
                    "recipe": video_batch.fingerprint(spec),
                }
                save(root, job, "planned")
            else:
                job = load_job(root)
            if job.pop("error", None):
                video_batch.write(root / "job.json", job)
            try:
                if new and a.plan_only:
                    stage(root, job, preview=True, install=False, wait=None)
                    return status(root, job)
                return advance(root, job, install=a.install, wait=a.wait)
            except (Exception, KeyboardInterrupt) as exc:
                job["error"] = str(exc) or type(exc).__name__
                video_batch.write(root / "job.json", job)
                raise
    except KeyboardInterrupt:
        print("Interrupted. Use --resume with the job directory.", file=sys.stderr)
        return 130
    except (
        ValueError,
        TypeError,
        OSError,
        KeyError,
        RuntimeError,
        ImportError,
        subprocess.SubprocessError,
        http.client.HTTPException,
    ) as exc:
        print("Production stopped.", exc, file=sys.stderr)
        return 1
