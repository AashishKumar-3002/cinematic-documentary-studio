"""Plan, render, resume and review a multi-chapter local production."""

import argparse
import html
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import (
    cine_review,
    episode_edit,
    episode_jobs,
    episode_plan,
    production_sound,
    video_job,
)
from tools.director import check
from tools.video_batch import directory, fingerprint, read, write
from tools.video_registry import linked

FORMAT = "studio-episode-v1"
SETTINGS = (
    "quality",
    "studio",
    "vision",
    "bits",
    "frames",
    "seed",
    "max_renders",
    "upscaler",
)


def arguments(argv):
    p = argparse.ArgumentParser(
        allow_abbrev=False, prog="video.py longform", description=__doc__
    )
    p.add_argument("script", type=Path, nargs="?")
    p.add_argument("--out", type=Path)
    p.add_argument("--previous", type=Path, help="Completed previous episode directory")
    action = p.add_mutually_exclusive_group()
    action.add_argument("--plan-only", action="store_true")
    action.add_argument("--status", type=Path)
    action.add_argument("--resume", type=Path)
    p.add_argument(
        "--scene-beats",
        type=int,
        default=4,
        help="Maximum actions per auto-split scene",
    )
    p.add_argument(
        "--chapter-scenes",
        type=int,
        default=6,
        help="Scenes per chapter in unheaded text",
    )
    p.add_argument("--redo", action="append", default=[], metavar="SCENE")
    p.add_argument(
        "--jobs",
        type=int,
        choices=(1, 2),
        default=1,
        help="Concurrent footage previews",
    )
    p.add_argument("--wait", type=int, default=0)
    p.add_argument("--studio", help="Studio recipe, e.g. documentary, cinema, anime")
    p.add_argument("--quality", choices=("preview", "production"), default="production")
    p.add_argument(
        "--upscaler",
        choices=("auto", "lanczos", "realesrgan", "neural", "regional"),
        default="auto",
    )
    p.add_argument(
        "--vision", choices=("off", "auto", "advisory", "required"), default="auto"
    )
    p.add_argument("--bits", type=int, choices=(4, 8, 16))
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--max-renders", type=int, default=1)
    p.add_argument("--frames", type=int)
    a = p.parse_args(argv)
    check(
        a.wait >= 0
        and a.max_renders > 0
        and a.scene_beats > 0
        and a.chapter_scenes > 0
        and 0 <= a.seed < 2**31,
        "Invalid budget, seed or wait",
    )
    if a.status or a.resume:
        check(
            not (a.script or a.out or a.previous or a.redo),
            "Use a script to change an episode",
        )
        check(
            not any(
                s.split("=")[0]
                in {
                    "--" + k.replace("_", "-")
                    for k in (*SETTINGS, "scene_beats", "chapter_scenes")
                }
                for s in argv
            ),
            "Resume keeps stored settings. Re-run the script to change settings",
        )
    else:
        check(a.script and a.out, "Give a script and --out DIR")
        check(
            a.quality == "production" or a.upscaler == "auto",
            "Preview uses automatic scaling",
        )
        check(not (a.plan_only and a.redo), "Use --redo when rendering")
    return a


def load(root):
    state = read(root / "episode.json")
    check(state.get("format") == FORMAT, "Unknown episode format")
    return state


def verify(folder):
    check(folder.is_dir() and not linked(folder), "Missing or linked edition")
    files = video_job.inventory(folder)
    files.pop("delivery.json", None)
    receipt = read(folder / "delivery.json")
    check(
        files == receipt["files"]
        and "master.mp4" in files
        and "continuity.json" in files
        and receipt["edition"] == folder.name,
        "Episode delivery changed",
    )
    return receipt


def previous(root):
    state = load(root)
    check(
        state["status"] in ("technical_pass", "needs_review"),
        "Previous episode is incomplete",
    )
    folder = root / "edits" / state["edition"]
    check(verify(folder) == state["delivery"], "Previous receipt changed")
    return read(folder / "continuity.json")


def publish(root, plan, parts, memory):
    rows = episode_edit.timeline(parts)
    continuity = {k: plan[k] for k in ("series", "episode", "history", "last_action")}
    continuity["world"] = dict(plan["world"], memory=memory)
    edition = fingerprint([FORMAT, rows, plan["bed"], continuity])
    edits = directory(root / "edits")
    folder = edits / edition
    if folder.exists():
        return verify(folder)
    check(not linked(folder), "Linked edition")
    with TemporaryDirectory(dir=edits) as tmp:
        stage = Path(tmp)
        final = directory(stage / "final")
        size, audio, cues = episode_edit.assemble(rows, plan["bed"], stage, final)
        report = cine_review.inspect(final / "master.mp4", rows, size, audio)
        events = report["events"]
        if audio:
            report["sound"] = {}
            production_sound.review(
                final / "master.mp4", rows, audio, events, report["sound"]
            )
        for row in rows:
            if row["status"] != "technical_pass":
                events["review_scene_" + row["id"]] = {
                    "first_frame": row["start"],
                    "count": 1,
                }
        status = "needs_review" if events else "technical_pass"
        report.update(status=status, scenes=rows, size=size, captions=cues)
        write(final / "cinema.json", report)
        write(final / "continuity.json", continuity)
        links = "".join(
            f'<li><a href="master.mp4#t={row["start"] / 24:.4f}">'
            f"{html.escape(row['chapter_title'])} · {html.escape(row['title'])}</a> "
            f"({row['status']})</li>"
            for row in rows
        )
        page = cine_review.page(report) + "<h2>Scenes</h2><ol>" + links + "</ol>"
        if cues:
            page += '<a href="captions.srt">Episode subtitles</a>'
        (final / "review.html").write_text(page, encoding="utf8")
        receipt = {
            "edition": edition,
            "status": status,
            "creative_review": "pending",
            "frames": rows[-1]["end"],
            "fps": 24,
            "audio": audio,
            "captions": cues,
            "files": video_job.inventory(final),
        }
        write(final / "delivery.json", receipt)
        final.rename(folder)
    return receipt


def run(root, opts):
    manifest = root / "episode.json"
    old = load(root) if manifest.exists() else {}
    if opts.resume:
        check(old, "Missing episode")
        bundle = read(root / "plans" / (old["plan"] + ".json"))
        check(fingerprint(bundle) == old["plan"], "Episode plan changed")
        plan = bundle["plan"]
        vars(opts).update(bundle["settings"])
    else:
        earlier = previous(opts.previous.resolve()) if opts.previous else None
        plan = episode_plan.compile_episode(opts.script, opts, earlier)
        check(
            not old
            or (old["series"], old["episode"]) == (plan["series"], plan["episode"]),
            "Choose a different folder for a different episode",
        )
        bundle = {"plan": plan, "settings": {k: getattr(opts, k) for k in SETTINGS}}
    names = {r["id"] for r in plan["scenes"]}
    check(set(opts.redo) <= names, "Unknown scene requested for redo")
    revisions = dict(old.get("revisions", {}))
    for name in set(opts.redo):
        revisions[name] = revisions.get(name, 0) + 1
    key = fingerprint(bundle)
    path = directory(root / "plans") / (key + ".json")
    write(path, bundle)
    state = {
        "format": FORMAT,
        "series": plan["series"],
        "episode": plan["episode"],
        "plan": key,
        "revisions": revisions,
        "status": "planned",
        "scenes": {r["id"]: {"status": "planned"} for r in plan["scenes"]},
    }
    print(path, flush=True)
    print(
        len(names),
        "scenes,",
        plan["generated_shots"],
        "generated shots, up to",
        plan["take_limit"],
        "takes plus drafts",
    )
    if opts.plan_only:
        if not old:
            write(manifest, state)
        else:
            print(
                "Existing episode unchanged. Run the script without --plan-only to apply edits."
            )
        return 0
    state["status"] = "rendering"
    write(manifest, state)
    try:
        code, parts, memory = episode_jobs.render(root, plan, opts, state)
        if code:
            state["status"] = {75: "deferred", 2: "take_review"}.get(code, "failed")
            return code
        state["status"] = "assembling"
        write(manifest, state)
        receipt = publish(root, plan, parts, memory)
        state.update(
            status=receipt["status"], edition=receipt["edition"], delivery=receipt
        )
        print(
            receipt["status"],
            root / "edits" / receipt["edition"] / "review.html",
            flush=True,
        )
        return 0 if state["status"] == "technical_pass" else 2
    except (Exception, KeyboardInterrupt) as exc:
        state.update(
            status="interrupted" if isinstance(exc, KeyboardInterrupt) else "failed",
            error=str(exc) or type(exc).__name__,
        )
        raise
    finally:
        write(manifest, state)


def main(argv):
    try:
        opts = arguments(argv)
        if opts.status:
            print(json.dumps(load(opts.status), indent=2))
            return 0
        root = (opts.resume or opts.out).absolute()
        check(not linked(root), "Linked episode directory")
        if opts.resume:
            check((root / "episode.json").is_file(), "Missing episode")
        root = directory(root).resolve()
        with video_job.exclusive(root):
            return run(root, opts)
    except KeyboardInterrupt:
        print("Interrupted. Continue with longform --resume DIR.", file=sys.stderr)
        return 130
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as exc:
        print("Episode stopped.", exc, file=sys.stderr)
        return 1
