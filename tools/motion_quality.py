"""Timing-preserving motion review. All reported frame indices start at zero."""

from fractions import Fraction
import json
import math
from tools import local_cut
from tools.studio_runtime import find_tool, frame_passthrough
from tools.director import check, rate


def cadence(source, requested):
    source = rate(source)
    if requested == "auto":
        factor = 1
        while factor * source < Fraction(24000, 1001) and factor < 16:
            factor *= 2
    else:
        factor = rate(requested) / source
        check(factor in (1, 2, 4, 8, 16), "Choose native FPS or a 2x, 4x, 8x or 16x multiple.")
        factor = int(factor)
    return rate(source * factor), factor


def thumbnail(path):
    from PIL import Image
    import numpy as np

    with Image.open(path) as frame:
        frame.thumbnail((384, 216), Image.Resampling.BILINEAR)
        return np.asarray(frame.convert("RGB"), dtype=np.float32)


def distance(a, b):
    import numpy as np

    return float(np.abs(a - b).mean())


def classify(a, b, style):
    import numpy as np

    change = np.abs(a - b).mean(axis=2)
    if change.mean() < 0.38 and (change > 10).mean() < 0.001:
        return "hold"
    if (change > 29).mean() > 0.54 or change.mean() > 51:
        return "cut"
    if style == "anime" and (change > 12).mean() < 0.004:
        return "limited"
    return "motion"


def artifacts(a, m, b):
    """Conservative proxies. Test only moving pixels for a double exposure."""
    import numpy as np

    ab = distance(a, b)
    am, bm = distance(a, m), distance(b, m)
    if min(am, bm) < 0.06 * ab:
        return "stuck"
    if abs(float(m.mean() - (a.mean() + b.mean()) / 2)) > max(6, 0.45 * ab):
        return "flash"
    if am + bm > max(3.2 * ab, ab + 7):
        return "outlier"
    moving = np.abs(a - b).mean(axis=2) > 25
    if moving.sum() > 24:
        midpoint = np.abs(m - (a + b) * 0.5).mean(axis=2)
        if (midpoint[moving] < 5).mean() > 0.67:
            return "double_exposure"

    def detail(frame):
        return float(np.abs(np.diff(frame, axis=1)).mean() + np.abs(np.diff(frame, axis=0)).mean())

    if detail(m) < 0.74 * min(detail(a), detail(b)):
        return "soft_edges"
    return None


def audit(paths, style, fps):
    events = {name: [] for name in ("cuts", "holds", "freezes", "flicker", "judder", "limited")}
    prev = older = None
    previous_delta = None
    run = 0
    for i, p in enumerate(paths):
        current = thumbnail(p)
        if prev is not None:
            kind = classify(prev, current, style)
            delta = distance(prev, current)
            if kind != "motion":
                events[{"cut": "cuts", "hold": "holds", "limited": "limited"}[kind]].append(i)
            run = run + 1 if kind == "hold" else 0
            if run == max(2, math.ceil(float(fps) / 2)):
                events["freezes"].append(i - run)
            if older is not None:
                if min(previous_delta, delta) > 7 and distance(older, current) < 0.3 * min(
                    previous_delta, delta
                ):
                    events["flicker"].append(i - 1)
                if (
                    kind == "motion"
                    and previous_delta > 0.6
                    and delta > 0.6
                    and max(previous_delta, delta) > 4 * min(previous_delta, delta)
                ):
                    events["judder"].append(i - 1)
            previous_delta = delta
        older, prev = prev, current
    return events


def probe(source):
    data = json.loads(
        local_cut.run("ffprobe", "-protocol_whitelist", "file", "-show_streams", "-of", "json", source)
    )
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    check(video and not video["width"] % 2 and not video["height"] % 2, "Use a video with even dimensions.")
    fps = rate(video["avg_frame_rate"])
    pts = local_cut.run(
        "ffprobe",
        "-protocol_whitelist",
        "file",
        "-select_streams",
        "v:0",
        "-show_entries",
        "frame=best_effort_timestamp",
        "-of",
        "json",
        source,
    )
    frames = json.loads(pts)["frames"]
    check(
        len(frames) > 1 and all("best_effort_timestamp" in f for f in frames),
        "Need two or more timestamped frames.",
    )
    ticks = Fraction(video["time_base"])
    first = int(frames[0]["best_effort_timestamp"])
    check(
        all(
            abs((int(f["best_effort_timestamp"]) - first) * ticks - i / fps) <= ticks
            for i, f in enumerate(frames)
        ),
        "Variable frame rate detected. Conform the clip to constant FPS first.",
    )
    if "duration_ts" in video:
        check(abs(int(video["duration_ts"]) * ticks - len(frames) / fps) <= ticks, "Irregular last exposure.")
    audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    if audio:
        check(
            abs(float(video.get("start_time", 0)) - float(audio.get("start_time", 0))) < 0.002,
            "Align audio and video starts before smoothing.",
        )
    return fps, len(frames), bool(audio)


def smooth(root, args, temp, target):
    from tools import keyframes

    try:
        import numpy
    except ImportError as exc:
        raise ValueError("Install NumPy for motion analysis.") from exc
    check(args.source.is_file(), "Input video missing.")
    original, n, sound = probe(args.source)
    fps, args.factor = cadence(original, args.fps)
    folder = temp / "input"
    folder.mkdir()
    local_cut.run(
        "ffmpeg",
        "-protocol_whitelist",
        "file",
        "-i",
        args.source,
        "-map",
        "0:v:0",
        *frame_passthrough(find_tool("ffmpeg")),
        "-start_number",
        "0",
        folder / "%08d.png",
    )
    args.keys = sorted(folder.glob("*.png"))
    check(len(args.keys) == n, "Decoded frame count differs from timestamps.")
    if args.factor == 1:
        events = audit(args.keys, args.style, original)
        local_cut.run(
            "ffmpeg",
            "-protocol_whitelist",
            "file",
            "-i",
            args.source,
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-c",
            "copy",
            target,
        )
        actual, count, _ = probe(target)
        check(actual == original and n == count, "Remux changed video timing.")
        return dict(
            before=events,
            after=events,
            frames=n,
            fps=str(original),
            duration=str(n / original),
            final="copy",
            audio=sound,
        )
    args.source_fps = original
    args.fps = str(fps)
    args.weights = "rife-v4.6"
    args.fresh = getattr(args, "fresh", False)
    video = temp / "silent.mp4" if sound else target
    report = keyframes.generate(root, args, temp, video)
    if sound:
        local_cut.run(
            "ffmpeg",
            "-i",
            video,
            "-protocol_whitelist",
            "file",
            "-i",
            args.source,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-af",
            "apad",
            "-t",
            str(float(n / original)),
            target,
        )
        local_cut.verify(target, fps, n * args.factor, sound=True)
    actual, count, _ = probe(target)
    check(actual == fps and count / actual == n / original, "Timing drift detected.")
    report.update(duration=str(n / original), source_fps=str(original), audio=sound)
    return report


def protect_switch(paths, index, generated):
    """Hold local step changes (e.g. a blinking lamp) amid continuous movement."""
    import numpy as np
    from PIL import Image, ImageFilter

    if index < 1 or index + 2 >= len(paths):
        return 0
    a, b = thumbnail(paths[index]), thumbnail(paths[index + 1])

    def delta(x, y):
        return np.abs(x - y).mean(axis=2)

    unstable = np.maximum(delta(thumbnail(paths[index - 1]), a), delta(b, thumbnail(paths[index + 2]))) > 12
    nearby = Image.fromarray(unstable.astype("uint8") * 255).filter(ImageFilter.MaxFilter(13))
    switch = (delta(a, b) > 38) & (np.asarray(nearby) == 0)
    mask = Image.fromarray(switch.astype("uint8") * 255).filter(ImageFilter.MinFilter(5))
    if not mask.getbbox():
        return 0
    with Image.open(paths[index]) as f:
        left = f.convert("RGB")
    mask = mask.filter(ImageFilter.MaxFilter(11)).resize(left.size).filter(ImageFilter.GaussianBlur(1))
    for path in generated:
        with Image.open(path) as f:
            im = f.convert("RGB")
        im.paste(left, (0, 0), mask)
        im.save(path)
    return int((np.asarray(mask) > 127).sum())


def compare(args, target):
    first, n, _ = probe(args.source)
    second, m, _ = probe(args.candidate)
    check(n / first == m / second, "Compare clips with identical duration.")
    check(second >= first, "Supply the lower frame rate first.")
    local_cut.run(
        "ffmpeg",
        "-protocol_whitelist",
        "file",
        "-i",
        args.source,
        "-protocol_whitelist",
        "file",
        "-i",
        args.candidate,
        "-filter_complex",
        f"[0:v]setpts=PTS-STARTPTS,fps={second}:round=up,setsar=1[left];[1:v]setpts=PTS-STARTPTS,setsar=1[right];[left][right]hstack=inputs=2[v]",
        "-map",
        "[v]",
        "-frames:v",
        str(m),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "15",
        target,
    )
    return local_cut.verify(target, second, m)
