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
from tools import video_world, video_scene, video_guidance, video_regions, video_strategy as strategy
from tools.video_registry import linked

OPTIONS = {"track_walk", "clip", "continue_from", "guidance", "image", "video", "at", "keyframe", "character", "style", "look", "pose", "motion",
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


class Sequence(dict):
    """Ordered shots with optional state for the next episode."""
    world = None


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
    world: dict | None = None

    def describe(self):
        return dict(id=self.name, direction=self.direction, source=self.source, frames=self.frames,
                    seed=self.seed, region=self.region, travel=self.travel,
                    inputs={k: assets.digest(v) for k,v in self.files.items()})


def prepare(item, parent, root, fallback, world=None):
    name = assets.identifier(item.get("id"))
    if set(item) - OPTIONS - {"id", "prompt"}:
        raise ValueError(f"Unknown shot fields in {name}")
    if world:
        item = video_world.apply(item, world)
    prompt = item.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError(f"Missing prompt for {name}")
    frames, seed, retries = item.get("frames",25), item.get("seed",0), item.get("retries",1)
    imported = "clip" in item
    if imported:
        if type(frames) is not int or frames < 2:
            raise ValueError("Provide a clip length of at least two frames")
        if set(item) & {"video","image","character","keyframe","guidance","motion_regions","end","anchors"}:
            raise ValueError("Use clip without generation sources, masking or anchors")
    elif type(frames) is not int or frames < 9 or frames % 8 != 1:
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
    if imported:
        files["clip"] = input_path(parent, item["clip"])
        source["clip_size"] = video_scene.inspect_clip(files["clip"], frames)
        takes, retries = 1, 0
    if "continue_from" in item:
        if sources:
            raise ValueError("A continuation takes its opening image from the preceding shot")
        source["continue_from"] = assets.identifier(item["continue_from"])
    elif "match_from" in item:
        source["match_from"] = item["match_from"]
    elif "character" in item:
        data, files["image"] = assets.load(root, item["character"])
        source.update(character=data)
        region = item.get("region", data["region"])
        if data["description"]:
            prompt = data["description"] + ". " + prompt
    elif not imported and not sources and fallback:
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
    elif not imported and "image" not in files and not source.keys() & {"continue_from","match_from"}:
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
    checks = video_checks.validate(item.get("checks", {}), frames)
    group = video_checks.continuity_policy(item["continuity"], checks) if "continuity" in item else None
    anchors = strategy.validate_anchor(item.get("anchors", "auto"), direction, "end" in files)
    if "track_walk" in item:
        if item["track_walk"] is not True or direction.get("camera") != "track":
            raise ValueError("Use track_walk only for a lateral tracking shot")
        if not imported:
            direction["track_walk"] = True
    regions = video_regions.validate(item.get("motion_regions", []), direction, "end" in files)
    if "guidance" in item:
        config = item["guidance"]
        video_guidance.schedule(config, frames)
        if regions:
            raise ValueError("Use guidance without motion region compositing")
        if "video" in config:
            files["performance"] = input_path(parent, config["video"])
            local_cut.verify(files["performance"], 24, frames)
        elif direction.get("camera") != "locked":
            raise ValueError("Repeating the opening image requires a locked camera")
        source["guidance"] = config
    return Shot(name, direction, source, files, frames, seed, retries, region, travel, checks,
                takes, group, anchors, regions, world)


def parse(plan, root, fallback=None, *, region=None, travel=None, checks=None, takes=None, motion_regions=None):
    plan = plan.resolve()
    data = read(plan)
    defaults = data.get("defaults", {})
    if (set(data) - {"version","defaults","shots","world"} or data.get("version") != 1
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
    shots = Sequence()
    timeline = {}
    if "world" in data:
        order = [assets.identifier(i.get("id") if isinstance(i, dict) else None) for i in data["shots"]]
        timeline, shots.world = video_world.resolve(data["world"], order)
    groups = {}
    for item in data["shots"]:
        if not isinstance(item, dict):
            raise ValueError("Each shot must be a JSON object")
        shot = prepare({**defaults, **item}, plan.parent, root, fallback, timeline.get(item.get("id")) if timeline else None)
        if shot.name in shots:
            raise ValueError(f"Duplicate shot {shot.name}")
        parent = shot.source.get("continue_from")
        if parent and (not shots or next(reversed(shots)) != parent):
            raise ValueError(f"{shot.name} must continue the immediately preceding shot")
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
    keys = video_guidance.schedule(shot.source["guidance"], shot.frames) if "guidance" in shot.source else []
    names.extend(k["image"] for k in keys if k["image"] != "reference.png")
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
                or take.get("keyframes", []) != keys
                or take.get("hold_frame") != plan.get("hold_frame")
                or take.get("last") != ("end.png" if end else None)
                or data["model"]["name"] != pin["model"] or data["model"]["sha256"] != pin["sha256"]
                or data["inputs"] != local_cut.engine.fingerprint(work.resolve(), names)
                or data["output"] != {"generated.mp4": assets.digest(video)}):
            return None
    except (KeyError, TypeError, ValueError, OSError):
        return None
    return video, plan


def feedback_key(shot, pin, policy):
    # Exclude the seed, reference, shot ID and scene text. Only a compatible
    # setup and the same motion, pose and review contract can share settings.
    direction = {k: v for k, v in shot.direction.items() if k != "prompt"}
    return fingerprint(dict(version=1, pin=pin, frames=shot.frames, direction=direction,
                            policy=policy, travel=shot.travel, region=shot.region,
                            end="end" in shot.files))


def feedback(out, key, shot, pin, *, save=None):
    """A bounded index of verified selections. The index cannot supply prompt text."""
    folder = out / ".feedback"
    path = folder / (key + ".json")
    if linked(folder) or linked(path):
        return None
    try:
        entries = read(path).get("entries", []) if path.is_file() else []
    except (ValueError, OSError):
        entries = []
    valid = []
    for entry in entries[:8] if isinstance(entries, list) else []:
        try:
            name = assets.identifier(entry["shot"])
            cache_id = entry["cache"]
            if len(cache_id) != 32 or any(c not in "0123456789abcdef" for c in cache_id):
                continue
            cache = out / name / cache_id
            if linked(cache.parent) or linked(cache):
                continue
            record = selection(cache)
            if not record or record.get("feedback_key") != key or record["sha256"] != entry["sha256"]:
                continue
            plan = record["review"]["strategy"]
            if plan["anchor"] == "hold" and (pin.get("backend") not in strategy.DUAL
                                              or shot.direction.get("camera") != "locked"):
                continue
            if shot.anchors != "auto" and plan["anchor"] != shot.anchors:
                continue
            strategy.resolve(shot, "reference.png", plan)
            valid.append((record["score"]["total"], entry, plan))
        except (KeyError, OSError, ValueError, TypeError):
            continue
    if save:
        directory(folder)
        recent = [entry for _, entry, _ in valid if entry["cache"] != save["cache"]]
        write(path, dict(entries=[save, *recent[:7]]))
    elif valid:
        _, entry, plan = max(valid, key=lambda row: row[0])
        print("Reusing reviewed settings from", entry["shot"], flush=True)
        return plan.copy()
    return None


def render_shot(shot, out, renderer, redo, review_only=False, vision=None, anchor=None,
                max_renders=None, history=True, world=None):
    imported = "clip" in shot.files
    if imported and "image" not in shot.files:
        clip = shot.files["clip"]
        shot.files["image"] = video_scene.boundary(clip, assets.digest(clip), 0, out, review_only)
    pins = {"image-to-video": (dict(backend="clip", size=shot.source["clip_size"])
                               if imported else renderer.pin("image-to-video"))}
    if "keyframe" in shot.source:
        pins["cinematic"] = renderer.pin("cinematic")
    # Timing and sampled memory can change after an equivalent rebenchmark.
    pins = {role: {k: v for k, v in pin.items() if k not in ("seconds", "peak_mib")}
            for role, pin in pins.items()}
    pin = pins["image-to-video"]
    if "guidance" in shot.source and pin.get("backend") not in strategy.DUAL:
        raise ValueError("Interior guidance requires a native MLX or Diffusers LTX pin")
    initial_plan = strategy.plan(shot, pin)
    ref = reference(shot, out, renderer, pins, review_only)
    size = pins["image-to-video"]["size"]
    region = continuity.fitted_region(ref, shot.region, size) if shot.region else None
    if "faces" in shot.checks and not imported and not review_only:
        from tools import face_sources
        native = face_sources.inspect_size(shot.checks["faces"],video_reference.still(ref).size,size)
        print(shot.name,"projected face sizes (px)",[r["pixels"] for r in native],flush=True)
    # Catch a region cropped off the reference before paying for a take.
    fitted = {name: continuity.fitted_region(ref, spec["box"], size)
              for name, spec in shot.checks.get("regions", {}).items()}
    video_regions.protect_pose(size, shot.motion_regions, fitted, shot.checks.get("pose"))
    evidence = dict(version=1, shot=shot.describe(), reference=assets.digest(ref), pins=pins)
    if review_only and not (out / shot.name / fingerprint(evidence) / "inputs.json").is_file():
        raise ValueError(f"No matching inputs for {shot.name}. Use the original plan, source and options.")
    cache = directory(directory(out / shot.name) / fingerprint(evidence))
    if not review_only:
        write(cache / "inputs.json", evidence)
    # Review policies can change independently of the generation fingerprint.
    policy = dict(checks=shot.checks, vision=vision)
    if world:
        policy["world"] = world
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
                  and previous.get("world") == policy.get("world")
                  and previous.get("continuity") == policy.get("continuity"))
    attempts = []

    def success(record, status):
        return dict(status=status, video=(cache/record["video"]).relative_to(out).as_posix(),
                    seed=record["seed"], sha256=record["sha256"], attempts=attempts,
                    score=record.get("score"), passing_takes=record.get("passing_takes", 1),
                    continuity=record["review"].get("continuity"),
                    **(dict(world=record["review"]["world"], world_policy=fingerprint(world)) if world else {}))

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
                       continuity=policy.get("continuity"), world=world, expected=dict(size=size, frames=shot.frames))
            if shot.motion_regions:
                review["composite"] = dict(source=original.relative_to(trial).as_posix(),
                                           source_sha256=assets.digest(original), method="maskedmerge")
            if vision:
                video_semantics.evaluate(path, shot.direction["prompt"], review, vision)
        if shot.anchors != "auto" and plan["anchor"] != shot.anchors:
            review["events"]["anchor_mode_mismatch"] = dict(first_frame=0, count=1)
            review["passed"] = False
        if review.get("vision"):
            print(shot.name, "vision", review["vision"]["verdict"], flush=True)
        if review["events"]:
            print(shot.name, "flagged", ", ".join(review["events"]), flush=True)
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
    if imported:
        path = video_scene.snapshot(shot.files["clip"], evidence["shot"]["inputs"]["clip"], cache, review_only)
        assess(path.parent, path, shot.seed, initial_plan)
        budget = 0
    elif prior and not redo:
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

    # A composite passing checks does not establish that the raw generation
    # strategy worked. Never use those results for future generation.
    learn = (history and not imported and not review_only and not shot.motion_regions
             and "guidance" not in shot.source)
    key = feedback_key(shot, pin, policy) if learn else None
    if learn and not attempts:
        initial_plan = feedback(out, key, shot, pin) or initial_plan
    if max_renders is not None:
        remaining = max_renders
        if getattr(renderer, "persist_limit", False) is True:
            # Attempt directories with work are charged even if a worker died before review.
            # A deferred memory probe creates no work folder and consumes no render.
            remaining -= sum(1 for work in cache.parent.glob("*/attempt-*-*/work")
                             if work.is_dir() and not linked(work))
        budget = min(budget, max(0,remaining))
    for index in range(number, number+budget):
        if review_only or uncertain or len(eligible) >= shot.takes:
            break
        seed = (shot.seed + index) % (2**31)
        trial = Path(tempfile.mkdtemp(prefix=f"attempt-{index:04}-", dir=cache))
        plan = (strategy.retry(shot, pin, attempts[-1]["strategy"], attempts[-1]["events"])
                if attempts else initial_plan)
        prompt, end = strategy.resolve(shot, ref, plan)
        if plan.get("corrections"):
            print("Adjusting", ", ".join(plan["corrections"]), flush=True)
        controls = {}
        if "guidance" in shot.source:
            controls["guidance"] = (shot.source["guidance"], shot.files.get("performance"))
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
        learn = (learn and record["review"].get("vision", {}).get("verdict", "pass") == "pass"
                 and "corrections" in record["review"]["strategy"])
        record.update(passing_takes=len(eligible), target=min(shot.takes, len(eligible)),
                      feedback_key=key if learn else None)
        write(cache / "selected.json", record)
        if learn:
            try:
                feedback(out, key, shot, pin, save=dict(shot=shot.name, cache=cache.name,
                                                       sha256=record["sha256"]))
            except OSError as exc:
                print("Selected take saved. History unavailable.", exc, flush=True)
        return success(record, "accepted")
    candidate = min(rejected, key=lambda row: row["rank"], default=None)
    if candidate:
        print(shot.name, "rejected preview for manual inspection", out / candidate["video"], flush=True)
    if compatible and redo:
        return dict(success(previous, "retained"), best_rejected=candidate)
    if previous and not redo:
        # Keep the media and old selection evidence. Never reuse a failed recheck.
        os.replace(cache / "selected.json", cache / "superseded.json")
    if not attempts and getattr(renderer, "persist_limit", False) is True:
        return dict(status="blocked", reason="render_limit", attempts=[])
    return dict(status="rejected", attempts=attempts, best_rejected=candidate)


def run(plan, out, renderer, root, *, fallback=None, redo=(), dry_run=False, region=None, travel=None,
        review_only=False, checks=None, vision=None, takes=None, motion_regions=None, max_renders=None, history=True):
    shots = parse(plan, root, fallback, region=region, travel=travel, checks=checks, takes=takes,
                  motion_regions=motion_regions)
    if max_renders is not None and (type(max_renders) is not int or max_renders < 1):
        raise ValueError("Use a positive --max-renders limit or --review-only")
    if set(redo) - shots.keys():
        raise ValueError("Unknown --redo shot")
    if dry_run:
        print(json.dumps([dict(**s.describe(), retries=s.retries, takes=s.takes,
                               checks=s.checks, vision=vision, world=s.world, continuity=s.continuity, anchors=s.anchors,
                               motion_regions=s.motion_regions, history=history, max_renders=max_renders)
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
    report = dict(format="studio-sequence-v1", status="running", order=list(shots), shots={})
    write(index, report)
    anchors = {}
    ledger = video_world.Ledger(shots)
    try:
        for name, shot in shots.items():
            world = ledger.policy(shot)
            missing = ledger.missing(shot, world)
            if missing:
                report["shots"][name] = dict(status="blocked", missing_features=missing)
                print(name, "waiting for world references", missing, flush=True)
                write(index, report)
                continue
            parent = shot.source.get("continue_from")
            match = shot.source.get("match_from")
            dependency = parent or match
            if dependency:
                prior = report["shots"][dependency]
                if prior["status"] not in ("accepted", "reused"):
                    report["shots"][name] = dict(status="blocked", missing_predecessor=dependency)
                    print(name, "waiting for accepted predecessor", dependency, flush=True)
                    write(index, report)
                    continue
                path = local_cut.inside(out.resolve(), prior["video"])
                shot.source["previous_sha256"] = prior["sha256"]
                shot.files["image"] = video_scene.boundary(path, prior["sha256"], shots[dependency].frames-1, out, review_only)
            group = shot.continuity and shot.continuity["group"]
            if group in anchors and anchors[group] is None:
                report["shots"][name] = dict(status="blocked", missing_anchor=group)
                print(name, "waiting for approved continuity anchor", group, flush=True)
                write(index, report)
                continue
            result = report["shots"][name] = render_shot(
                shot, out, renderer, name in redo, review_only, vision, anchors.get(group), max_renders, history, world)
            ledger.record(shot, world, result)
            if parent:
                result["continue_from"] = parent
            if match:
                result["match_from"] = match
            if shot.world:
                result["visible"] = shot.world["visible"]
            if group and group not in anchors:
                anchors[group] = (dict(shot=name, sha256=result["sha256"],
                                       signature=result["continuity"]["signature"])
                                  if "video" in result else None)
            write(index, report)
            if "video" in result:
                print(name, result["status"], out / result["video"], flush=True)
            elif result.get("reason") == "render_limit":
                print(name, "render limit reached with no usable take", flush=True)
            else:
                print(name, "needs review", out / result["attempts"][-1]["review"], flush=True)
    except Exception as exc:
        report.update(status="interrupted", error=str(exc), interrupted_shot=name)
        write(index, report)
        raise
    passed = all(item["status"] in ("accepted","reused") for item in report["shots"].values())
    if passed and shots.world:
        report["world_file"] = f"world-{fingerprint(shots.world)}.json"
        target = out / report["world_file"]
        if linked(target) or (target.exists() and read(target) != shots.world):
            raise ValueError("Changed or linked world snapshot")
        if not target.exists():
            write(target, shots.world)
        print("Next episode world", target, flush=True)
    report.update(status="passed" if passed else "needs_review")
    write(index, report)
    print(index)
    return 0 if passed else 2
