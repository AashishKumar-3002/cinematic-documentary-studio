"""Generate missing frames between ordered local key drawings."""

import hashlib
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from tools import local_cut, shot_engines
from tools.director import check, rate


def fingerprint(paths):
    digest = hashlib.sha256()
    for path in paths:
        with path.open("rb") as f:
            digest.update(
                hashlib.file_digest(f, "sha256").digest()
                if hasattr(hashlib, "file_digest")
                else hashlib.sha256(f.read()).digest()
            )
    return digest.hexdigest()


def plan(hardware, mode, binary):
    if mode == "flow":
        return "flow"
    if not binary:
        check(mode == "auto", "Install rife-ncnn-vulkan or select auto.")
        return "flow"
    if mode != "auto":
        return mode
    return "gpu" if any((g.get("free_mb") or 0) >= 2048 for g in hardware["gpu"]) else "cpu"


def flow(a, b, dest):
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise ValueError("Install OpenCV and NumPy for the optical flow fallback.") from exc
    from PIL import Image

    with Image.open(a) as left, Image.open(b) as right:
        frames = [np.asarray(i.convert("RGB")) for i in (left, right)]
    gray = [cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for f in frames]
    y, x = np.indices(gray[0].shape, dtype=np.float32)
    warped = []
    for i in (0, 1):
        field = cv2.calcOpticalFlowFarneback(gray[i], gray[1 - i], None, 0.5, 4, 19, 4, 7, 1.5, 0)
        warped.append(
            cv2.remap(
                frames[i],
                x - 0.5 * field[:, :, 0],
                y - 0.5 * field[:, :, 1],
                cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_REPLICATE,
            )
        )
    Image.fromarray(cv2.addWeighted(warped[0], 0.5, warped[1], 0.5, 0)).save(dest)


def generate(root, args, temp, target):
    from PIL import Image

    started = time.perf_counter()
    fps = rate(args.fps)
    count = (len(args.keys) - 1) * args.factor + 1
    timed = bool(getattr(args, "source_fps", None))
    check(count >= 2 and all(k.is_file() for k in args.keys), "Supply at least two key images.")
    binary = shutil.which("rife-ncnn-vulkan")
    device = plan(shot_engines.hardware(root), args.engine, binary)
    cache = root / ".cache" / "motion-midpoints"
    cache.mkdir(parents=True, exist_ok=True)
    sequence = temp / "sequence"
    sequence.mkdir()

    def path(i):
        return sequence / f"{i:08d}.png"

    size = None
    for index, key in enumerate(args.keys):
        with Image.open(key) as source:
            size = size or source.size
            check(
                size == source.size and all(v % 2 == 0 for v in size),
                "Keyframes need identical even dimensions.",
            )
            source.convert("RGB").save(path(index * args.factor))
    report = dict(requested=args.engine, initial=device, generated={}, hits=0, fallbacks=[])
    versions = {}

    def midpoint(a, b, out, engine):
        if engine not in versions:
            if engine == "flow":
                try:
                    import cv2
                except ImportError as exc:
                    raise ValueError("Install OpenCV for optical flow.") from exc
                versions[engine] = "flow-v1-" + cv2.__version__
            else:
                exe = Path(binary).resolve()
                model = exe.parent / args.weights
                files = sorted(f for f in model.glob("*") if f.is_file())
                check(files, "Missing RIFE weights " + args.weights)
                versions[engine] = engine + args.weights + fingerprint([exe, *files])
        key = hashlib.sha256((versions[engine] + fingerprint([a, b])).encode()).hexdigest()
        entry = cache / (key + ".png")

        def valid(p):
            try:
                with Image.open(p) as image:
                    image.load()
                    return image.size == size and image.format == "PNG"
            except OSError:
                return False

        if not args.fresh and valid(entry):
            shutil.copyfile(entry, out)
            report["hits"] += 1
            return
        if engine == "flow":
            flow(a, b, out)
        else:
            exe = Path(binary).resolve()
            shot_engines.invoke(
                [
                    exe,
                    "-m",
                    args.weights,
                    "-g",
                    "-1" if engine == "cpu" else "0",
                    "-0",
                    a.resolve(),
                    "-1",
                    b.resolve(),
                    "-o",
                    out.resolve(),
                ],
                exe.parent,
            )
        check(valid(out), "Invalid generated frame.")
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as f:
            staged = Path(f.name)
        try:
            shutil.copyfile(out, staged)
            os.replace(staged, entry)
        finally:
            staged.unlink(missing_ok=True)
        report["generated"][engine] = report["generated"].get(engine, 0) + 1

    if timed:
        from tools import motion_quality as qa

        try:
            import numpy
        except ImportError as exc:
            raise ValueError("Install numpy for motion review.") from exc
        report["before"] = qa.audit(args.keys, args.style, rate(args.source_fps))
        report["rejected"] = {}
        protected = set(report["before"]["cuts"] + report["before"]["holds"] + report["before"]["limited"])
        for flash in report["before"]["flicker"]:
            protected.update((flash, flash + 1))
        if args.style == "anime":
            protected.update(i + 1 for i in report["before"]["holds"])
    step = args.factor
    while step > 1:
        for i in range(0, count - 1, step):
            output = path(i + step // 2)
            if timed and i // args.factor + 1 in protected:
                shutil.copyfile(path(i), output)
                continue
            while True:
                try:
                    midpoint(path(i), path(i + step), output, device)
                    break
                except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
                    if args.engine != "auto" or device == "flow":
                        raise ValueError(str(exc)) from exc
                    report["fallbacks"].append(str(exc)[-300:])
                    output.unlink(missing_ok=True)
                    device = "cpu" if device == "gpu" else "flow"
            if timed:
                why = qa.artifacts(qa.thumbnail(path(i)), qa.thumbnail(output), qa.thumbnail(path(i + step)))
                if why:
                    protected.add(i // args.factor + 1)
                    report["rejected"][str(i // args.factor)] = why
        step //= 2
    if timed:
        # Replace the entire failed interval. Its other descendants may depend on a bad midpoint.
        for idx in report["rejected"]:
            base = int(idx) * args.factor
            for offset in range(1, args.factor):
                shutil.copyfile(path(base), path(base + offset))
        report["local_holds"] = {}
        if args.style == "anime" and args.factor > 1:
            for i in range(len(args.keys) - 1):
                if i + 1 in protected:
                    continue
                pixels = qa.protect_switch(
                    args.keys, i, [path(i * args.factor + j) for j in range(1, args.factor)]
                )
                if pixels:
                    report["local_holds"][str(i)] = pixels
        for tail in range(1, args.factor):
            shutil.copyfile(path(count - 1), path(count - 1 + tail))
        count += args.factor - 1
        report["after"] = qa.audit((path(i) for i in range(count)), args.style, fps)
        report["source_frames"] = len(args.keys)
        report["factor"] = args.factor
    local_cut.run(
        "ffmpeg",
        "-framerate",
        str(fps),
        "-i",
        sequence / "%08d.png",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "16",
        target,
    )
    report.update(local_cut.verify(target, fps, count, not timed))
    report.update(seconds=round(time.perf_counter() - started, 3), final=device, weights=args.weights)
    return report
