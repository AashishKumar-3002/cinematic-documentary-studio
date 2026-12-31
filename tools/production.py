"""Shared policy for hybrid production and the isolated inference runtime."""
import os
from pathlib import Path
import shutil

from tools.director import check


def flags(parser):
    parser.add_argument("--quality", choices=("preview", "production"), default="preview",
                        help="Production delivers a fitted full HD master with sound and motion review")
    parser.add_argument("--native", choices=("auto", "pinned"), default="auto",
                        help="Keep the measured inference dimensions even in production")
    parser.add_argument("--cadence", choices=("auto", "preserve"), default="auto",
                        help="Preserve deliberate held animation or repair regular repeated poses")
    parser.add_argument("--upscaler", choices=("auto", "lanczos", "realesrgan"), default="auto")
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
    args.sr = None
    if production and args.upscaler != "lanczos":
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
