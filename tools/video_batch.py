"""Resumable, offline job runner. Reuse only reviewed, byte-identical outputs."""
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile

from tools import local_cut, video_characters as assets, video_continuity as continuity
from tools import video_semantics, video_checks, video_direction, video_keyframes, video_reference
from tools import video_regions, video_strategy as strategy
from tools.video_registry import linked

OPTIONS = {"image", "video", "at", "keyframe", "character", "style", "look", "pose", "motion",
           "camera", "end", "region", "travel", "frames", "seed", "retries", "checks", "takes", "continuity", "anchors", "motion_regions"}


def write(path, data):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=path.parent, delete=False) as tmp:
        json.dump(data, tmp, indent=2, allow_nan=False)
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def read(path):
    data = json.loads(path.read_text(encoding="utf8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return data


def directory(path):
    if linked(path):
        raise ValueError("Refusing linked output directory")
    path.mkdir(parents=True, exist_ok=True)
    return path


def fingerprint(data):
    encoded = json.dumps(data, sort_keys=True, allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()[:32]


def input_path(folder, name):
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Expected a project-relative input path")
    path = local_cut.inside(folder, name)
    if not path.is_file():
        raise ValueError(f"Missing input {path}")
    return path


@dataclass
class Shot:
    name: str
    direction: dict
    source: dict
    files: dict
    frames: int
    seed: int
    retries: int
    region: list | None
    travel: float | None
    checks: dict
    takes: int
    continuity: dict | None
    anchors: str
    motion_regions: list

    def describe(self):
        return dict(id=self.name, direction=self.direction, source=self.source, frames=self.frames,
                    seed=self.seed, region=self.region, travel=self.travel,
                    inputs={k: assets.digest(v) for k,v in self.files.items()})


def prepare(item, parent, root, fallback):
    name = assets.identifier(item.get("id"))
    if set(item) - OPTIONS - {"id", "prompt"}:
        raise ValueError(f"Unknown shot fields in {name}")
    prompt = item.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError(f"Missing prompt for {name}")
    frames, seed, retries = item.get("frames",25), item.get("seed",0), item.get("retries",1)
    if type(frames) is not int or frames < 9 or frames % 8 != 1:
        raise ValueError("Use 8k+1 frames, minimum 9")
    if type(seed) is not int or not 0 <= seed < 2**31 or type(retries) is not int or retries < 0:
        raise ValueError("Use a 31-bit nonnegative seed and nonnegative integer retries")
    takes = item.get("takes", 1)
    if type(takes) is not int or not 1 <= takes <= 16:
        raise ValueError("Use 1 to 16 passing takes per shot")
    sources = set(item) & {"image","video","character","keyframe"}
    if len(sources) > 1 or ("at" in item and "video" not in item):
        raise ValueError("Use one source per shot. Only video accepts at.")
    files = {key: input_path(parent, item[key]) for key in ("image","video","look","end") if key in item}
    region = item.get("region")
    source = {}
    if "character" in item:
        data, files["image"] = assets.load(root, item["character"])
        source.update(character=data)
        region = item.get("region", data["region"])
        if data["description"]:
            prompt = data["description"] + ". " + prompt
    elif not sources and fallback:
        kind, path, at = fallback
        if not path.is_file():
            raise ValueError(f"Missing {kind} file {path}")
        files[kind] = path.resolve()
        if at is not None:
            item["at"] = at
    if "video" in files:
        at = item.get("at")
        if at is not None and (type(at) not in (float,int) or not math.isfinite(at) or at < 0):
            raise ValueError("Use a nonnegative frame time")
        source["at"] = at
    elif "image" not in files:
        source["keyframe"] = video_direction.prepare(item.get("keyframe", prompt), style=item.get("style"),
            look=files.get("look"), pose=item.get("pose"))["prompt"]
    for key in ("image", "end"):
        if key in files:
            video_reference.still(files[key])
    if region is not None:
        region = assets.box(region)
    travel = item.get("travel")
    if travel is not None and (not region or type(travel) not in (int,float) or not 0 <= travel <= 1):
        raise ValueError("travel requires a region and a fraction from 0 to 1")
    direction = video_direction.prepare(prompt, style=item.get("style"), look=files.get("look"),
        pose=item.get("pose"), motion=item.get("motion"), camera=item.get("camera"))
    checks = video_checks.validate(item.get("checks", {}))
    group = video_checks.continuity_policy(item["continuity"], checks) if "continuity" in item else None
    anchors = strategy.validate_anchor(item.get("anchors", "auto"), direction, "end" in files)
    regions = video_regions.validate(item.get("motion_regions", []), direction, "end" in files)
    return Shot(name, direction, source, files, frames, seed, retries, region, travel, checks,
                takes, group, anchors, regions)


def parse(plan, root, fallback=None, *, region=None, travel=None, checks=None, takes=None, motion_regions=None):
    plan = plan.resolve()
    data = read(plan)
    defaults = data.get("defaults", {})
    if (set(data) - {"version","defaults","shots"} or data.get("version") != 1
            or not isinstance(defaults,dict) or set(defaults) - OPTIONS
            or not isinstance(data.get("shots"),list) or not data["shots"]):
        raise ValueError("Use a version 1 sequence with defaults and a nonempty shots array")
    if motion_regions is not None:
        defaults["motion_regions"] = motion_regions
    if takes is not None:
        defaults["takes"] = takes
    if checks:
        defaults["checks"] = checks
    if region is not None:
        defaults["region"] = region
    if travel is not None:
        defaults["travel"] = travel
    shots = {}
    groups = {}
    for item in data["shots"]:
        if not isinstance(item, dict):
            raise ValueError("Each shot must be a JSON object")
        shot = prepare({**defaults, **item}, plan.parent, root, fallback)
        if shot.name in shots:
            raise ValueError(f"Duplicate shot {shot.name}")
        if shot.continuity:
            key = shot.continuity["group"]
            names = shot.continuity["regions"]
            if groups.setdefault(key, names) != names:
                raise ValueError(f"Use matching region names in continuity group {key}")
        shots[shot.name] = shot
    return shots


def reference(shot, folder, renderer, pins, review_only=False):
    if "image" in shot.files:
        return shot.files["image"]
    draft = shot.source.get("keyframe")
    key = fingerprint(dict(prompt=draft, seed=shot.seed if draft else None, at=shot.source.get("at"),
                           model=pins.get("cinematic"),
                           video=assets.digest(shot.files["video"]) if not draft else None))
    cache = directory(folder / ".keyframes")
    target = cache / key
    if linked(target):
        raise ValueError("Linked keyframe folder")
    if not target.exists():
        if review_only:
            raise ValueError(f"Missing cached keyframe for {shot.name}. No new render started.")
        # Keep draft failure evidence without making it a valid cache entry.
        run = Path(tempfile.mkdtemp(prefix="draft-", dir=cache))
        png = video_keyframes.create(run / "result", video=shot.files.get("video"),
                at=shot.source.get("at"), prompt=draft, renderer=renderer, seed=shot.seed)
        write(png.parent / "digest.json", dict(sha256=assets.digest(png)))
        png.parent.rename(target)
        run.rmdir()
    path = target / "reference.png"
    if linked(path) or assets.digest(path) != read(target / "digest.json")["sha256"]:
        raise ValueError("Cached keyframe changed. Use a new output directory.")
    return path


def selection(cache):
    manifest = cache / "selected.json"
    if not manifest.is_file() or linked(manifest):
        return None
    record = read(manifest)
    path = cache / record["video"]
    if (Path(record["video"]).is_absolute() or ".." in Path(record["video"]).parts
            or not path.resolve().is_relative_to(cache.resolve()) or not path.is_file()
            or not record["review"]["passed"] or assets.digest(path) != record["sha256"]):
        return None
    return record


def pending_video(trial, shot, pin, seed, ref):
    """Reuse only the committed output of standalone(), never a worker scratch file."""
    work = trial / "work"
    render = work / "render"
    video = render / "generated.mp4"
    receipt = render / "generation.json"
    job = work / "job.json"
    names = ["job.json", "reference.png"]
    decision = trial / "strategy.json"
    if linked(decision):
        return None
    try:
        # Old completed jobs predate per-attempt controls.
        plan = read(decision) if decision.exists() else dict(
            version=1, anchor="end" if "end" in shot.files else "first")
        prompt, end = strategy.resolve(shot, ref, plan)
    except (ValueError, KeyError, TypeError, OSError):
        return None
    if end:
        names.append("end.png")
    paths = [trial, work, render, video, receipt, *(work / name for name in names)]
    if any(linked(path) for path in paths) or not video.is_file() or not receipt.is_file():
        return None
    try:
        data = read(receipt)
        spec = read(job)
        take = spec["take"]
        if (spec != data["job"] or spec["size"] != pin["size"] or spec["frames"] != shot.frames
                or spec["fps"] != "24" or take["role"] != "image-to-video"
                or take["prompt"] != prompt or take["seed"] != seed
                or take["bits"] != pin["bits"] or take["first"] != "reference.png"
                or take.get("hold_frame") != plan.get("hold_frame")
                or take.get("last") != ("end.png" if end else None)
                or data["model"]["name"] != pin["model"] or data["model"]["sha256"] != pin["sha256"]
                or data["inputs"] != local_cut.engine.fingerprint(work.resolve(), names)
                or data["output"] != {"generated.mp4": assets.digest(video)}):
            return None
    except (KeyError, TypeError, ValueError, OSError):
        return None
    return video, plan


def render_shot(shot, out, renderer, redo, review_only=False, vision=None, anchor=None, max_renders=None):
    pins = {"image-to-video": renderer.pin("image-to-video")}
    if "keyframe" in shot.source:
        pins["cinematic"] = renderer.pin("cinematic")
    # Timing and sampled memory can change after an equivalent rebenchmark.
    pins = {role: {k: v for k, v in pin.items() if k not in ("seconds", "peak_mib")}
            for role, pin in pins.items()}
    pin = pins["image-to-video"]
    initial_plan = strategy.plan(shot, pin)
    ref = reference(shot, out, renderer, pins, review_only)
    size = pins["image-to-video"]["size"]
    region = continuity.fitted_region(ref, shot.region, size) if shot.region else None
    # Catch a region cropped off the reference before paying for a take.
    for spec in shot.checks.get("regions", {}).values():
        continuity.fitted_region(ref, spec["box"], size)
    evidence = dict(version=1, shot=shot.describe(), reference=assets.digest(ref), pins=pins)
    if review_only and not (out / shot.name / fingerprint(evidence) / "inputs.json").is_file():
        raise ValueError(f"No matching inputs for {shot.name}. Use the original plan, source and options.")
    cache = directory(directory(out / shot.name) / fingerprint(evidence))
    if not review_only:
        write(cache / "inputs.json", evidence)
    # Review policies can change independently of the generation fingerprint.
    policy = dict(checks=shot.checks, vision=vision)
    if shot.continuity:
        policy["continuity"] = dict(shot.continuity, anchor=anchor)
    if shot.anchors != "auto":
        policy["anchors"] = shot.anchors
    if shot.motion_regions:
        policy["motion_regions"] = shot.motion_regions
    previous = selection(cache)
    compatible = (previous and previous.get("checks", {}) == shot.checks
                  and previous.get("anchors", "auto") == shot.anchors
                  and previous.get("motion_regions", []) == shot.motion_regions
                  and previous.get("vision") == vision
                  and previous.get("continuity") == policy.get("continuity"))
    attempts = []

    def success(record, status):
        return dict(status=status, video=(cache/record["video"]).relative_to(out).as_posix(),
                    seed=record["seed"], sha256=record["sha256"], attempts=attempts,
                    score=record.get("score"), passing_takes=record.get("passing_takes", 1),
                    continuity=record["review"].get("continuity"))

    if compatible and not redo and not review_only and previous.get("target", 1) >= shot.takes:
        return success(previous, "reused")

    prior = sorted((int(p.name.split("-")[1]), p) for p in cache.glob("attempt-*-*")
                   if p.name.split("-")[1].isdigit() and p.is_dir() and not linked(p))
    number = prior[-1][0]+1 if prior else 0
    eligible = []
    rejected = []

    def assess(trial, path, seed, plan):
        _, end = strategy.resolve(shot, ref, plan)
        if path is None:
            review = dict(passed=False, events={"low_motion": dict(first_frame=0, count=1)})
        else:
            original = path
            if shot.motion_regions:
                key = fingerprint(dict(raw=assets.digest(original), regions=shot.motion_regions,
                                       ref=evidence["reference"], version=1))
                path = video_regions.composite(original, ref, trial / f"regions-{key}.mp4",
                                               size, shot.motion_regions)
            review = continuity.examine(path, reference=ref, end=end,
                       region=region, travel=shot.travel, direction=shot.direction, checks=shot.checks,
                       continuity=policy.get("continuity"), expected=dict(size=size, frames=shot.frames))
            if shot.motion_regions:
                review["composite"] = dict(source=original.relative_to(trial).as_posix(),
                                           source_sha256=assets.digest(original), method="maskedmerge")
            if vision:
                video_semantics.evaluate(path, shot.direction["prompt"], review, vision)
        if review.get("vision"):
            print(shot.name, "vision", review["vision"]["verdict"], flush=True)
        if review["events"]:
            print(shot.name, "flagged", ", ".join(review["events"]), flush=True)
        if shot.anchors != "auto" and plan["anchor"] != shot.anchors:
            review["events"]["anchor_mode_mismatch"] = dict(first_frame=0, count=1)
            review["passed"] = False
        review["strategy"] = plan
        score = video_checks.score(review)
        review["score"] = score
        review["policy"] = policy
        write(trial / "review.json", review)
        attempts.append(dict(seed=seed, strategy=plan, events=list(review["events"]), score=score,
                             review=(trial/"review.json").relative_to(out).as_posix()))
        if review["passed"]:
            eligible.append(dict(seed=seed, **policy, review=review, sha256=assets.digest(path),
                                 score=score, video=path.relative_to(cache).as_posix()))
        elif path is not None:
            rejected.append(dict(seed=seed, passed=False, events=list(review["events"]),
                                 rank=video_checks.rejection_rank(review), sha256=assets.digest(path),
                                 review=attempts[-1]["review"], video=path.relative_to(out).as_posix()))
        return "vision_uncertain" in review["events"]

    # Re-evaluate existing verified media on policy changes, recovery and
    # explicit review. Disk contents alone are never evidence of a valid job.
    uncertain = False
    budget = shot.takes + shot.retries
    if prior and not redo:
        for index, trial in prior:
            seed = (shot.seed + index) % (2**31)
            saved = pending_video(trial, shot, pin, seed, ref)
            if saved is None:
                continue
            path, plan = saved
            print(f"Resuming review of {shot.name}, seed {seed}: {path}", flush=True)
            interrupted = not (trial / "review.json").exists()
            uncertain |= assess(trial, path, seed, plan)
            if interrupted or attempts[-1]["score"] is not None:
                budget -= 1
    if review_only and not attempts:
        raise ValueError(f"No verified render to review for {shot.name}. No new render started.")

    if max_renders is not None:
        budget = min(budget, max_renders)
    for index in range(number, number+budget):
        if review_only or uncertain or len(eligible) >= shot.takes:
            break
        seed = (shot.seed + index) % (2**31)
        trial = Path(tempfile.mkdtemp(prefix=f"attempt-{index:04}-", dir=cache))
        plan = (strategy.retry(shot, pin, attempts[-1]["strategy"], attempts[-1]["events"])
                if attempts else initial_plan)
        prompt, end = strategy.resolve(shot, ref, plan)
        if plan["corrections"]:
            print("Adjusting", ", ".join(plan["corrections"]), flush=True)
        controls = {}
        if "hold_frame" in plan:
            controls["hold_frame"] = plan["hold_frame"]
            print("Holding the reference at frame", plan["hold_frame"], flush=True)
        write(trial / "strategy.json", plan)
        print(f"Rendering {shot.name}, seed {seed}, anchor {plan['anchor']}", flush=True)
        try:
            path = renderer.draw(trial / "work", "image-to-video", prompt,
                                 reference=ref, end=end, frames=shot.frames, seed=seed, **controls)
        except local_cut.NoVisibleMotion:
            path = None
        uncertain = assess(trial, path, seed, plan)

    if eligible:
        record = max(eligible, key=lambda row: row["score"]["total"])
        record.update(passing_takes=len(eligible), target=min(shot.takes, len(eligible))
                      if review_only else shot.takes)
        write(cache / "selected.json", record)
        return success(record, "accepted")
    candidate = min(rejected, key=lambda row: row["rank"], default=None)
    if candidate:
        print(shot.name, "rejected preview for manual inspection", out / candidate["video"], flush=True)
    if compatible and redo:
        return dict(success(previous, "retained"), best_rejected=candidate)
    if previous and not redo:
        # Keep the media and old selection evidence. Never reuse a failed recheck.
        os.replace(cache / "selected.json", cache / "superseded.json")
    return dict(status="rejected", attempts=attempts, best_rejected=candidate)


def run(plan, out, renderer, root, *, fallback=None, redo=(), dry_run=False, region=None, travel=None,
        review_only=False, checks=None, vision=None, takes=None, motion_regions=None, max_renders=None):
    shots = parse(plan, root, fallback, region=region, travel=travel, checks=checks, takes=takes,
                  motion_regions=motion_regions)
    if max_renders is not None and (type(max_renders) is not int or max_renders < 1):
        raise ValueError("Use a positive --max-renders limit or --review-only")
    if set(redo) - shots.keys():
        raise ValueError("Unknown --redo shot")
    if dry_run:
        print(json.dumps([dict(**s.describe(), retries=s.retries, takes=s.takes,
                               checks=s.checks, vision=vision, continuity=s.continuity, anchors=s.anchors,
                               motion_regions=s.motion_regions)
                          for s in shots.values()], indent=2))
        return 0
    if review_only and not (out / "sequence.json").is_file():
        raise ValueError("Use an existing sequence directory with --review-only")
    vision = video_semantics.resolve(vision)
    out = directory(out.absolute())
    index = out / "sequence.json"
    if any(out.iterdir()) and (not index.is_file() or linked(index)
            or read(index).get("format") != "studio-sequence-v1"):
        raise ValueError("Use an empty directory or an existing studio sequence")
    report = dict(format="studio-sequence-v1", status="running", shots={})
    write(index, report)
    anchors = {}
    try:
        for name, shot in shots.items():
            group = shot.continuity and shot.continuity["group"]
            if group in anchors and anchors[group] is None:
                report["shots"][name] = dict(status="blocked", missing_anchor=group)
                print(name, "waiting for approved continuity anchor", group, flush=True)
                write(index, report)
                continue
            result = report["shots"][name] = render_shot(
                shot, out, renderer, name in redo, review_only, vision, anchors.get(group), max_renders)
            if group and group not in anchors:
                anchors[group] = (dict(shot=name, sha256=result["sha256"],
                                       signature=result["continuity"]["signature"])
                                  if "video" in result else None)
            write(index, report)
            if "video" in result:
                print(name, result["status"], out / result["video"], flush=True)
            else:
                print(name, "needs review", out / result["attempts"][-1]["review"], flush=True)
    except Exception as exc:
        report.update(status="interrupted", error=str(exc), interrupted_shot=name)
        write(index, report)
        raise
    passed = all(item["status"] in ("accepted","reused") for item in report["shots"].values())
    report.update(status="passed" if passed else "needs_review")
    write(index, report)
    print(index)
    return 0 if passed else 2
