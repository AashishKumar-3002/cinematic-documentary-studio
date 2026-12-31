"""Local reference workflows. Run through video.py so all adapters use the same environment."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from tools import ltx_pin, local_video_ai, video_catalog, video_keyframes, video_reference
from tools.ltx_resources import MemoryDeferred, memory_deadline


class Renderer:
    """Resolve per-role pins, benchmarking installed candidates only when needed."""
    def __init__(self, ready, folder, bits, wait, *, review_only=False):
        self.ready = ready
        self.folder = folder
        self.bits = bits
        self.wait = wait
        self.review_only = review_only
        self.pins = {}
        self.production_frames = 0
        self.calibrate = False

    def deadline(self):
        return time.monotonic() + self.wait if self.wait else None

    def pin(self, role):
        if role in self.pins:
            return self.pins[role]
        root = self.ready.ROOT
        try:
            ltx_pin.resolve(root, dict(role=role, bits=self.bits))
        except (ValueError, OSError, KeyError):
            if self.review_only:
                raise ValueError(f"Missing matching {role} pin. Review only skips benchmarks.") from None
            import psutil
            system = ltx_pin.runtime()
            hardware = dict(system, ram_mib=psutil.virtual_memory().total >> 20)
            ranked = video_catalog.rank(video_catalog.load(), hardware, role, self.bits)
            self.folder.mkdir(parents=True, exist_ok=True)
            trial = Path(tempfile.mkdtemp(dir=self.folder, prefix="benchmark-" + role + "-"))
            report = dict(role=role, recommendations=ranked, hardware=system)
            try:
                self.ready.auto(report, trial, False, True, self.deadline(), role, self.bits)
            finally:
                (trial / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
        pin = json.loads(ltx_pin.pin_path(root, role=role).read_text(encoding="utf8"))
        if role == "image-to-video" and self.production_frames:
            from tools.production import candidates, measured_size
            from tools import video_batch
            from tools.video_registry import linked
            key = video_batch.fingerprint(dict(model=pin["sha256"], system=pin["system"],
                                               base=pin["size"], frames=self.production_frames))
            path = self.folder / ("production-" + key + ".json")
            if linked(path):
                raise ValueError("Linked production size receipt")
            if path.exists():
                # Recover the original generation cache independently of current pressure.
                size = video_batch.read(path)["size"]
                allowed = candidates(pin, self.production_frames, dict(budget_mib=65536,cuda_free_mib=65536))
                if size != pin["size"] and size not in allowed:
                    raise ValueError("Invalid saved production size")
            elif self.review_only:
                raise ValueError("Missing production size receipt for review")
            else:
                live = self.ready.execution_probe(pin["model"], "generate", False, self.deadline())
                self.ready.require_ready(live)
                size = measured_size(self,pin,live)
                video_batch.write(path, dict(size=size))
            pin = dict(pin, benchmark_size=pin["size"], size=size)
            print("Production inference", size, "benchmark", pin["benchmark_size"], flush=True)
        self.pins[role] = pin
        return pin

    def draw(self, folder, role, prompt, *, seed, reference=None, frames=None, end=None, hold_frame=None,
             guidance=None):
        if self.review_only:
            raise ValueError("Review only cannot generate a missing draft or shot")
        pin = self.pin(role)
        deadline = self.deadline()
        row = self.ready.execution_probe(pin["model"], "generate", pin["size"] == [256,160], deadline)
        self.ready.require_ready(row)
        folder.mkdir(parents=True, exist_ok=False)
        take = dict(route="ltx", role=role, prompt=prompt, seed=seed, bits=pin["bits"])
        if reference:
            video_reference.still(reference, pin["size"]).save(folder / "reference.png")
            take["first"] = "reference.png"
        if hold_frame is not None:
            take["hold_frame"] = hold_frame
        if end:
            video_reference.still(end, pin["size"]).save(folder / "end.png")
            take["last"] = "end.png"
        if guidance is not None:
            from tools import video_guidance
            take["keyframes"] = video_guidance.prepare(*guidance, folder, frames, pin["size"])
        job = folder / "job.json"
        job.write_text(json.dumps(dict(size=pin["size"], fps="24", frames=frames or pin["frames"],
                                       take=take), indent=2), encoding="utf8")
        with memory_deadline(deadline):
            result = local_video_ai.standalone(job, folder / "render")
        return Path(result["video"])


def runtime_options(parser):
    parser.add_argument("--bits", type=int, choices=(4, 8, 16), default=0)
    parser.add_argument("--wait", type=int, default=0, metavar="SECONDS")
    parser.add_argument("--out", type=Path, required=True)


def main(ready, argv):
    parser = argparse.ArgumentParser(prog="video.py")
    commands = parser.add_subparsers(dest="command", required=True)
    keyframe = commands.add_parser("keyframe", help="Create a PNG from a video or local text-to-video draft")
    source = keyframe.add_mutually_exclusive_group(required=True)
    source.add_argument("--video", type=Path)
    source.add_argument("--prompt")
    keyframe.add_argument("--at", type=float, help="Use this exact time in seconds instead of ranking frames")
    keyframe.add_argument("--seed", type=int, default=0)
    keyframe.add_argument("--role", choices=("cinematic", "animation", "preview"), default="cinematic")
    from tools import video_direction
    video_direction.flags(keyframe)
    runtime_options(keyframe)
    character = commands.add_parser("character", help="Manage local reference images")
    actions = character.add_subparsers(dest="action", required=True)
    add = actions.add_parser("add")
    add.add_argument("id")
    add.add_argument("image", type=Path)
    add.add_argument("--description", default="")
    add.add_argument("--region", nargs=4, type=float, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    actions.add_parser("list")
    review = commands.add_parser("review", help="Check one continuous shot locally")
    review.add_argument("video", type=Path)
    review.add_argument("--prompt", help="Intended shot for local vision review")
    review.add_argument("--image", type=Path)
    review.add_argument("--end-image", type=Path)
    review.add_argument("--region", type=float, nargs=4)
    review.add_argument("--travel", type=float, help="Maximum horizontal or vertical displacement as a frame fraction")
    review.add_argument("--camera", choices=sorted(video_direction.CAMERAS))
    review.add_argument("--look", type=Path)
    sequence = commands.add_parser("sequence", help="Render a resumable local shot plan")
    sequence.add_argument("plan", type=Path)
    sequence.add_argument("--lossless-edit",action="store_true")
    sequence.add_argument("--production-size", action="store_true")
    sequence.add_argument("--calibrate-size", action="store_true")
    fallback = sequence.add_mutually_exclusive_group()
    fallback.add_argument("--image", type=Path, help="First frame for shots without a source")
    fallback.add_argument("--video", type=Path, help="Pick a keyframe for shots without a source")
    sequence.add_argument("--at", type=float, help="Select this time from --video, in seconds")
    sequence.add_argument("--region", type=float, nargs=4, help="Default region in the selected reference")
    sequence.add_argument("--travel", type=float, help="Default movement limit for that region")
    sequence.add_argument("--motion-region", action="append", nargs=4, type=float,
                          metavar=("LEFT","TOP","RIGHT","BOTTOM"),
                          help="Keep generated motion inside this output box. Repeat for multiple areas.")
    sequence.add_argument("--no-history", action="store_true",
                          help="Do not read or save successful settings across shots")
    sequence.add_argument("--max-renders", type=int, help="Limit new takes per shot in this invocation")
    sequence.add_argument("--persist-limit", action="store_true",
                          help="Count previous attempts toward the per-shot render limit on resume")
    sequence.add_argument("--takes", type=int, help="Target passing takes per shot, default 1")
    sequence.add_argument("--redo", action="append", default=[], metavar="SHOT")
    sequence.add_argument("--review-only", action="store_true",
                          help="Finish interrupted reviews without benchmarking, rendering or retrying")
    sequence.add_argument("--dry-run", action="store_true", help="Validate inputs and print resolved directions")
    for command in (review, sequence):
        command.add_argument("--vision", choices=("advisory", "required"),
                             help="Compare ordered frames with the prompt using local Ollama")
        command.add_argument("--checks", type=Path, help="JSON review policy with named regions")
    sequence.add_argument("--assemble", type=Path, metavar="FOLDER",
                          help="Export passing shots to a fresh folder, retaining available audio")
    sequence.add_argument("--audio", type=Path, metavar="FOLDER",
                          help="Use prepared dialogue and tracks from direct with --assemble")
    runtime_options(sequence)
    args = parser.parse_args(argv)
    if getattr(args, "wait", 0) < 0:
        parser.error("--wait must be nonnegative")
    ready.ROOT.mkdir(parents=True, exist_ok=True)
    os.environ.update(STUDIO_LTX_ROOT=str(ready.ROOT), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    try:
        checks = {}
        if getattr(args, "checks", None):
            from tools.video_batch import read
            checks = read(args.checks)
        if args.command == "review":
            from tools.video_continuity import examine
            from tools import video_semantics
            if args.vision and not (args.prompt or "").strip():
                raise ValueError("--vision requires --prompt for standalone review")
            vision = video_semantics.resolve(args.vision)
            direction = video_direction.prepare(args.prompt or "review", camera=args.camera, look=args.look)
            result = examine(args.video, reference=args.image, end=args.end_image,
                             region=args.region, direction=direction, travel=args.travel, checks=checks)
            if vision:
                video_semantics.evaluate(args.video, direction["prompt"], result, vision)
            print(json.dumps(result, indent=2))
            return 0 if result["passed"] else 2
        if args.command == "character":
            from tools import video_characters as assets
            if args.action == "add":
                result = assets.register(ready.ROOT, args.id, args.image, args.description, args.region)
            else:
                result = assets.list_all(ready.ROOT)
            print(json.dumps(result, indent=2))
            return 0
        renderer = Renderer(ready, args.out, args.bits, args.wait,
                            review_only=getattr(args, "review_only", False))
        if args.command == "sequence":
            from tools.video_batch import run
            renderer.persist_limit = args.persist_limit
            os.environ["STUDIO_BENCHMARK_EVIDENCE"] = "1"
            if args.review_only and (args.redo or args.dry_run):
                parser.error("--review-only cannot be combined with --redo or --dry-run")
            if args.at is not None and not args.video:
                parser.error("--at requires --video")
            source = ("video", args.video, args.at) if args.video else (
                ("image", args.image, None) if args.image else None)
            if args.assemble and not args.dry_run and (args.assemble.exists() or args.assemble.resolve() == args.out.resolve()):
                raise ValueError("Choose a new, separate folder for --assemble")
            renderer.calibrate = args.calibrate_size
            if (args.production_size or args.calibrate_size) and not args.dry_run:
                from tools import video_batch
                planned = video_batch.parse(args.plan, ready.ROOT, source)
                if not any("clip" in s.files for s in planned.values()):
                    renderer.production_frames = max(s.frames for s in planned.values())
                    renderer.face_targets = [
                        (s.checks["faces"], video_reference.still(s.files["image"]).size)
                        for s in planned.values() if s.checks.get("faces") and "image" in s.files
                    ]
            if args.audio:
                if not args.assemble or not args.audio.is_dir():
                    raise ValueError("Use --audio with a prepared audio folder and --assemble")
                # Catch timing or asset changes before loading the video model.
                from tools import story_plan, video_batch, video_mix
                planned = video_batch.parse(args.plan, ready.ROOT, source)
                layout = dict(shots=[dict(id=s.name, frames=s.frames, follow="continue_from" in s.source)
                                     for s in planned.values()])
                story_plan.timing(layout)
                video_mix.inspect(args.audio.absolute(), layout["shots"])
            status = run(args.plan, args.out, renderer, ready.ROOT, fallback=source,
                       redo=args.redo, dry_run=args.dry_run, region=args.region, travel=args.travel,
                       review_only=args.review_only, checks=checks, vision=args.vision, takes=args.takes,
                       motion_regions=args.motion_region, max_renders=args.max_renders,
                       history=not args.no_history)
            if status == 0 and args.assemble and not args.dry_run:
                from tools.video_assembly import assemble
                return assemble(args.out, args.assemble, audio=args.audio, lossless=args.lossless_edit)
            return status
        if args.style or args.look:
            if not args.prompt:
                raise ValueError("Style and palette options require a prompt draft")
            args.prompt = video_direction.prepare(args.prompt, style=args.style, look=args.look)["prompt"]
        path = video_keyframes.create(args.out, video=args.video, at=args.at, prompt=args.prompt,
                                      renderer=renderer, role=args.role, seed=args.seed)
        print(path.resolve())
        return 0
    except MemoryDeferred as exc:
        print(exc, file=sys.stderr)
        return 75
    except (ValueError, TypeError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print(exc, file=sys.stderr)
        return 1
