"""Bounded local workers. Only independent, CPU-only previews can overlap."""

import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import story_direct, video_job, video_scene, video_world
from tools.director import check
from tools.video_batch import directory, fingerprint, input_path, read, write
from tools.video_characters import digest
from tools.video_registry import linked


def capacity(requested):
    if requested == 1 or (os.cpu_count() or 1) < 4:
        return 1
    try:
        import psutil
    except ImportError:
        return 1
    return 2 if psutil.virtual_memory().available >= 4 * 1024**3 else 1


def light(row, opts):
    return (
        opts.quality == "preview"
        and opts.vision == "off"
        and row["beats"] == len(row["clips"])
        and "narration" not in row
        and row.get("audio") in (None, "source", "auto")
    )


def prepare(root, row, opts, revision, memory, completed):
    name = row["id"]
    seed = (opts.seed + int(fingerprint(name)[:7], 16) + revision) % 2**31
    args = [
        "--out",
        str(root),
        "--prompt=" + row["text"],
        "--context=" + row["context"],
        "--seed",
        str(seed),
        "--quality",
        opts.quality,
        "--vision",
        opts.vision,
        "--max-renders",
        str(opts.max_renders),
        "--upscaler",
        opts.upscaler,
    ]
    if row["clips"]:
        # A supplied cut is independent even if the beat starts with "Then".
        args.extend(["--transition", "cuts"])
    for key in ("frames", "studio", "bits"):
        if getattr(opts, key) is not None:
            args.append("--" + key + "=" + str(getattr(opts, key)))
    for key in ("image", "narration", "audio"):
        if key in row:
            args.extend(["--" + key, row[key]])
    for n, path in row["clips"].items():
        args.extend(["--clip", f"{n}={path}"])
    if row["follow"]:
        prior = completed[row["follow"]]
        index = prior["frames"] - prior["trim_out"] - 1
        image = video_scene.boundary(
            Path(prior["path"]), prior["sha256"], index, root, False
        )
        args.extend(["--image", str(image)])
    if row["world"]:
        spec = dict(
            row["world"], memory={k: memory[k] for k in row["features"] if k in memory}
        )
        path = directory(root / "worlds") / (fingerprint(spec) + ".json")
        check(not linked(path), "Linked scene world")
        if not path.exists():
            write(path, spec)
        check(read(path) == spec, "Changed scene world")
        args.extend(["--world", str(path)])
    spec = video_job.snapshot(story_direct.arguments(args, hybrid=True, job=True))
    # produce embeds narration lines in its recipe, unlike staged media.
    inputs = dict(spec["inputs"])
    if "narration" in row:
        path = Path(row["narration"])
        inputs[str(path)] = digest(path)
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        check(
            [line.strip() for line in lines] == spec["options"]["lines"],
            "Narration changed while reading",
        )
    check(
        row["sources"].items() <= inputs.items(),
        "Scene input changed after planning",
    )
    recipe = fingerprint(spec)
    parent = directory(directory(root / "scenes") / name)
    folder = parent / recipe
    check(not linked(folder), "Linked scene directory")
    if not folder.exists():
        with TemporaryDirectory(dir=parent) as tmp:
            stage = directory(Path(tmp) / "job")
            write(
                stage / "job.json",
                {
                    "format": video_job.FORMAT,
                    "recipe": recipe,
                    "spec": spec,
                    "state": "planned",
                },
            )
            stage.rename(folder)
    job = video_job.load_job(folder)
    check(job["recipe"] == recipe, "Scene recipe changed")
    return folder, job


def collect(folder, row, memory):
    job = video_job.load_job(folder)
    check(job["recipe"] == folder.name, "Mismatched job")
    delivery = job["delivery"]
    check(
        not linked(folder / "project")
        and not linked(folder / "project" / "finish")
        and read(folder / "delivery.json") == delivery
        and video_job.inventory(folder / "project" / "finish") == delivery["files"],
        "Scene delivery changed. Inspect or redo " + row["id"],
    )
    if row["features"]:
        takes = folder / "project" / "takes"
        seq = read(takes / "sequence.json")
        export = read(input_path(takes, seq["world_file"]))
        check(
            seq["world_file"] == f"world-{fingerprint(export)}.json",
            "Changed scene references",
        )
        video_world.validate_memory(export["memory"])
        for key in row["features"]:
            anchor = export["memory"][key]
            check(
                memory.setdefault(key, anchor) == anchor, "Conflicting visual reference"
            )
    edit = row["edit"]
    check(
        edit["trim_in"] + edit["trim_out"] < delivery["frames"],
        "Trim removes scene " + row["id"],
    )
    from studio_backend.finishing.timeline import rows_cuts
    # The inventory check above binds this shot report to the verified scene.
    cinema = read(folder / "project" / "finish" / "cinema.json")
    shot_cuts = rows_cuts(cinema["shots"], delivery["frames"])
    return dict(
        shot_cuts=shot_cuts,
        path=str(folder / "project" / "finish" / "master.mp4"),
        sha256=delivery["files"]["master.mp4"],
        captions=delivery["files"].get("captions.srt"),
        recipe=folder.name,
        **edit,
        **{k: row[k] for k in ("id", "title", "chapter", "chapter_title")},
        **{k: delivery[k] for k in ("size", "frames", "status", "audio")},
    )


def launch(folder, opts):
    command = [
        sys.executable,
        str(Path(__file__).resolve().parents[1] / "video.py"),
        "produce",
        "--resume",
        str(folder),
        "--wait",
        str(opts.wait),
    ]
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    return subprocess.Popen(command, env=env)


def render(root, plan, opts, state):
    memory = dict(plan["world"]["memory"])
    rows = {row["id"]: row for row in plan["scenes"]}
    pending, active, completed, failures = dict(rows), {}, {}, []

    def record(name, status, **extra):
        state["scenes"][name] = dict(status=status, **extra)
        write(root / "episode.json", state)
        print(name, status, flush=True)

    def finish(name, folder, code, cached=False):
        job = video_job.load_job(folder)
        if code in (0, 2) and "delivery" in job:
            completed[name] = collect(folder, rows[name], memory)
            record(name, job["state"], recipe=folder.name, reused=cached)
        else:
            failures.append(code or 1)
            record(
                name,
                job["state"] if code in (2, 75) else "failed",
                code=code,
                recipe=folder.name,
            )

    try:
        while pending or active:
            for name, (proc, folder) in list(active.items()):
                code = proc.poll()
                if code is not None:
                    del active[name]
                    finish(name, folder, code)
            for name, row in list(pending.items()):
                if active and (
                    len(active) >= capacity(opts.jobs)
                    or any(not light(rows[n], opts) for n in active)
                ):
                    break
                if active and not light(row, opts):
                    continue
                if any(n not in completed for n in row["dependencies"]):
                    continue
                folder, job = prepare(
                    root, row, opts, state["revisions"].get(name, 0), memory, completed
                )
                del pending[name]
                if "delivery" in job:
                    finish(name, folder, 0, True)
                else:
                    record(name, "rendering", recipe=folder.name)
                    active[name] = (launch(folder, opts), folder)
            if active:
                time.sleep(0.15)
            elif pending:
                for name in pending:
                    record(name, "blocked", requires=rows[name]["dependencies"])
                break
    finally:
        for proc, _ in active.values():
            if proc.poll() is None:
                proc.terminate()
            proc.wait()
    if failures:
        return (
            (1 if set(failures) - {2, 75} else 75 if 75 in failures else 2),
            [],
            memory,
        )
    return 0, [completed[n] for n in rows], memory
