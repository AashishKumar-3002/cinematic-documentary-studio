"""Shared policy for hybrid production and the isolated inference runtime."""
import os
from pathlib import Path
import shutil

from tools.director import check


def flags(parser):
    from tools import fidelity
    fidelity.flags(parser)
    parser.add_argument("--quality", choices=("preview", "production"), default="preview",
                        help="Production delivers a fitted full HD master with sound and motion review")
    parser.add_argument("--native", choices=("auto", "pinned", "benchmark"), default="auto",
                        help="Benchmark larger inference sizes or retain the pinned preview size")
    parser.add_argument("--cadence", choices=("auto", "preserve"), default="auto",
                        help="Preserve deliberate held animation or repair regular repeated poses")
    parser.add_argument("--upscaler", choices=("auto", "lanczos", "realesrgan", "neural", "regional"), default="auto")
    parser.add_argument("--walk-box", action="append", default=[], metavar="N=L,T,R,B",
                        help="Full-body normalized bounds for a profile tracking walk")
    parser.add_argument("--pose-model", type=Path, default=os.getenv("STUDIO_POSE_MODEL"),
                        help="Local MediaPipe pose landmarker for walk guidance and foot review")


def configure(args):
    production = args.quality == "production"
    check(not production or args.scale == 1, "Use --scale 2 only for preview exports")
    check(production or args.upscaler == "auto", "Choose --quality production to set an upscaler")
    args.auto_sound = args.audio == Path("auto") or (production and args.audio is None)
    if args.auto_sound or args.audio == Path("source"):
        args.audio = None
    check(production or not (args.install or args.compare or args.detail_box), "Use --quality production for enhancement")
    args.sr = None
    if production and args.upscaler in ("realesrgan","auto"):
        candidate = os.getenv("STUDIO_REALESRGAN") or "realesrgan-ncnn-vulkan"
        args.sr = shutil.which(candidate)
        check(args.upscaler != "realesrgan" or args.sr, "Install Real-ESRGAN NCNN or use --upscaler auto")
    if production and args.pose_model:
        args.pose_model = args.pose_model.expanduser().resolve()
        check(args.pose_model.is_file(), "Missing local pose model")


def geometry(size):
    """Contain square pixels, keep the complete composition including feet."""
    w, h = size
    target = (1920, 1080) if w >= h else (1080, 1920)
    return target, [f"scale={target[0]}:{target[1]}:flags=lanczos:"
                    "force_original_aspect_ratio=decrease:force_divisible_by=2",
                    f"pad={target[0]}:{target[1]}:(ow-iw)/2:(oh-ih)/2:black", "setsar=1"]


def native_size(pin, frames, live):
    """Conservative experimental tiers. Never mutate the role benchmark."""
    system, base = pin["system"], pin["size"]
    ram = system["memory_gib"]
    gpu = system.get("vram_mib") or 0
    spare = live.get("budget_mib", 0) - live.get("required_mib", 0)
    if frames > 81 or spare < 3072 or live.get("blockers"):
        return base
    if pin["backend"] == "mlx-native" and ram >= 16:
        target = [768, 448] if ram >= 24 and spare >= 6144 else [640, 384]
    elif (pin["backend"] == "ltx" and system["device"] == "cuda" and
          gpu >= 8192 and (live.get("cuda_free_mib") or 0) >= 6144 and ram >= 16):
        target = [512, 320]
    else:
        return base
    return target if all(x > y for x,y in zip(target, base)) else base


def candidates(pin, frames, live):
    """Largest first. A hardware limit is an upper bound, never benchmark evidence."""
    base = pin["size"]
    size = native_size(pin, frames, live)
    if size == base:
        return []
    options = [size]
    spare = live.get("budget_mib", 0) - live.get("required_mib", 0)
    if pin["backend"] == "mlx-native":
        if size == [640,384] and spare >= 4096 and frames <= 49:
            options.insert(0, [768,448])
        elif size == [768,448] and all(x > y for x,y in zip([640,384],base)):
            options.append([640,384])
    return options


def measured_size(renderer, pin, live):
    from tempfile import mkdtemp
    from tools import video_batch as batch
    from tools.video_registry import linked

    frames = renderer.production_frames
    sizes = candidates(pin, frames, live)
    targets = getattr(renderer, "face_targets", ())
    if targets:
        # A calibration is useful only when all required subjects fit the actual crop.
        from tools.face_sources import inspect_size
        def fits(size):
            try:
                for policy, original in targets:
                    inspect_size(policy,original,size)
            except ValueError:
                return False
            return True
        sizes = [size for size in sizes if fits(size)]
        if not sizes and not fits(pin["size"]):
            raise ValueError("No eligible size fits the required face detail. "
                             "Use closer framing or a higher-resolution source.")
    key = batch.fingerprint(dict(version=1, system=pin["system"], sha=pin["sha256"],
                                 base=pin["size"], max_frames=frames, role="image-to-video",
                                 bits=pin.get("bits"), precision=pin.get("precision")))
    cache = renderer.ready.ROOT / (".production-size-" + key + ".json")
    check(not linked(cache), "Linked production calibration")
    if cache.exists():
        record = batch.read(cache)
        if record.get("key")==key and record.get("size") in sizes and record.get("verified") is True:
            print("Using measured production size",record["size"],flush=True)
            return record["size"]
    if not renderer.calibrate:
        preferred = native_size(pin,frames,live)
        if not targets or fits(preferred):
            return preferred
        if fits(pin["size"]):
            return pin["size"]
        raise ValueError("Required face detail needs an eligible larger size. Use --native benchmark.")
    for size in sizes:
        from tools.ltx_resources import MemoryDeferred, memory_deadline
        deadline = renderer.deadline()
        probe = renderer.ready.execution_probe(pin["model"], "benchmark", False, deadline)
        renderer.ready.require_ready(probe)
        if size not in candidates(pin,frames,probe):
            continue
        trial = Path(mkdtemp(dir=renderer.folder,prefix="calibration-"))
        report = dict(probe,model=pin["model"],role="image-to-video",bits=pin["bits"],preview_size=size)
        print("Benchmarking production size",size,flush=True)
        try:
            with memory_deadline(deadline):
                renderer.ready.benchmark(report,trial)
        except MemoryDeferred:
            raise
        except ValueError as error:
            batch.write(trial/"report.json",dict(report,error=str(error)))
            print("Rejected",size,error,flush=True)
            continue
        receipt = batch.read(trial/report["render_subdir"]/"generation.json")
        check(receipt["model"]["sha256"]==pin["sha256"] and receipt["job"]["size"]==size
              and report["conditioning"]["verified"] and not report["visual"]["rejection"]
              and report["exit_code"]==0,"Production calibration evidence mismatch")
        batch.write(trial/"report.json",report)
        batch.write(cache,dict(key=key,verified=True,size=size,seconds=report["seconds"],
                               tested_frames=report["benchmark_frames"]))
        return size
    if targets and not fits(pin["size"]):
        raise ValueError("No verified size fits the required face detail. Try closer framing.")
    print("No larger size verified. Keeping measured role dimensions.",flush=True)
    return pin["size"]
