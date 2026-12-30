"""Streaming visual checks for one continuous shot, with zero-based frame evidence."""
from contextlib import contextmanager
from fractions import Fraction
import json
from pathlib import Path
import subprocess

import numpy as np

from tools import video_world, video_checks, video_reference as ref
from tools.studio_runtime import find_tool, frame_passthrough
from tools.video_characters import box
from tools.video_direction import colour_error, colour_profile


@contextmanager
def decode(video):
    ffmpeg = find_tool("ffmpeg")
    cmd = [ffmpeg, "-nostdin", "-v", "error", "-i", str(Path(video).resolve()),
           "-map", "0:v:0", *frame_passthrough(ffmpeg), "-vf", "scale=96:54:flags=area",
           "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as process:
        try:
            yield process.stdout
        finally:
            process.stdout.close()
        if process.wait():
            raise ValueError("Could not decode the complete video")


def frames(stream):
    length = 96 * 54 * 3
    while True:
        raw = stream.read(length)
        if not raw:
            return
        if len(raw) != length:
            raise ValueError("Truncated review frame")
        yield np.frombuffer(raw, dtype=np.uint8).reshape(54,96,3).astype(np.float32)


def track(template, rgb, x, y, radius):
    """Small local search against the original crop. Never adapt to a drifting identity."""
    h, w = template.shape[:2]
    best = (float("inf"), 0, x, y)
    for v in range(max(0, y-radius), min(54-h, y+radius)+1):
        for u in range(max(0, x-radius), min(96-w, x+radius)+1):
            error = float(np.abs(template[::2,::2] - rgb[v:v+h:2,u:u+w:2]).mean())
            best = min(best, (error, abs(u-x)+abs(v-y), u, v))
    return best[0], best[2], best[3]


def camera_shift(first, rgb):
    # Demand agreement from multiple textured borders. A passing object at
    # one edge alone is insufficient evidence that the camera moved.
    offsets = []
    for x, y in ((6,6), (41,6), (78,6), (6,36), (41,36), (78,36)):
        block = first[y:y+12, x:x+12]
        if block.mean(axis=2).std() < 12:
            continue
        error, u, v = track(block, rgb, x, y, 5)
        initial = np.abs(block - rgb[y:y+12,x:x+12]).mean()
        if error < 20 and error < initial * .6:
            offsets.append((u-x,v-y))
    for dx, dy in offsets:
        if max(abs(dx), abs(dy)) >= 3 and sum(
                abs(a-dx) <= 1 and abs(b-dy) <= 1 for a,b in offsets) >= 3:
            return [dx, dy]
    return None


def fitted_region(path, region, size):
    """Map normalized coordinates through the same centred crop as the worker."""
    w, h = ref.still(path).size
    scale = max(size[0]/w, size[1]/h)
    ratios = (w*scale/size[0], h*scale/size[1])
    return box([min(1., max(0., .5 + (value - .5) * ratios[i%2]))
                for i, value in enumerate(box(region))])


def examine(video, *, reference=None, end=None, region=None, direction=None, expected=None,
            travel=None, checks=None, continuity=None, world=None):
    """Report signal-level failures. Review the original video for performance and intent."""
    direction = direction or {}
    info = json.loads(subprocess.check_output([find_tool("ffprobe"), "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,avg_frame_rate", "-of", "json", str(Path(video).resolve())]))
    if not info.get("streams"):
        raise ValueError("No video stream")
    stream = info["streams"][0]
    size = (stream["width"], stream["height"])
    fps = Fraction(stream["avg_frame_rate"])
    if fps <= 0 or (expected and (fps != 24 or size != tuple(expected["size"]))):
        raise ValueError("Unexpected shot size or frame rate")
    initial = ref.thumbnail(ref.still(reference, size)) if reference else None
    checks = video_checks.validate({} if checks is None else checks)
    if reference and checks.get("regions"):
        checks = dict(checks, regions={
            name: dict(spec, box=fitted_region(reference, spec["box"], size))
            for name, spec in checks["regions"].items()})
    appearance = video_checks.Appearance(continuity) if continuity else None
    features = video_world.Review(world) if world else None
    events = {}
    result = dict(size=size, fps=str(fps), events=events, subject_region=region)
    if travel is not None and (region is None or type(travel) not in (float,int) or not 0 <= travel <= 1):
        raise ValueError("A travel limit requires a region and a fraction from 0 to 1")
    if region is not None:
        left, top, right, bottom = box(region)
        x, y = round(96*left), round(54*top)
        origin = x, y
        result["max_travel"] = 0.
        outside = 0
    previous = None
    walk_offsets = []
    last_walk_frame = None
    count = run = drift = colour_run = blank = 0
    max_change = max_subject = max_colour = 0.
    profile = direction.get("colour_profile")

    def flag(reason, i):
        entry = events.setdefault(reason, dict(first_frame=i, count=0))
        entry["count"] += 1

    with decode(video) as stream:
        for i, rgb in enumerate(frames(stream)):
            count += 1
            if i == 0:
                first = rgb
                if initial is not None:
                    result["conditioning"] = ref.compare(initial, first)
                    if not result["conditioning"]["verified"]:
                        flag("first_frame_mismatch", 0)
                else:
                    initial = first
                tracks = video_checks.Tracks(checks, initial, flag, fps=fps)
                if tracks.report:
                    result["regions"] = tracks.report
                    result["pose"] = tracks.pose
                if profile is None:
                    profile = colour_profile(initial)
                if region is not None:
                    subject = initial[y:round(54*bottom), x:round(96*right)]
            else:
                delta = float(np.abs(rgb - previous).mean())
                max_change = max(max_change, delta)
                run = run + 1 if delta < .25 else 0
                if run >= max(4, round(float(fps)*.4)):
                    flag("frozen_run", i)
                if abs(float(rgb.mean() - previous.mean())) > 32:
                    flag("luma_jump", i)
                if delta > 55:
                    flag("abrupt_change", i)
                if last_walk_frame is not None and i%4==0:
                    from tools.production_motion import ground
                    offset = ground(last_walk_frame,rgb)
                    if offset is not None:
                        walk_offsets.append(offset)
                if direction.get("camera") == "locked" and (i % 4 == 0 or i == 1):
                    shift = camera_shift(first, rgb)
                    if shift:
                        flag("camera_drift", i)
                        result["border_shift"] = shift
            blank = blank + 1 if rgb.mean(axis=2).std() < 3 else 0
            if blank >= 2:
                flag("low_contrast", i)
            colour = colour_error(profile, rgb)
            max_colour = max(max_colour, colour)
            colour_run = colour_run + 1 if colour > 45 else 0
            if colour_run >= 3:
                flag("palette_drift", i)
            if region is not None:
                distance, x, y = track(subject, rgb, x, y, 3)
                movement = max(abs(x-origin[0])/96, abs(y-origin[1])/54)
                result["max_travel"] = max(result["max_travel"], round(movement, 4))
                outside = outside + 1 if travel is not None and movement > travel else 0
                if outside >= 3:
                    flag("subject_travel", i)
                max_subject = max(max_subject, distance)
                drift = drift + 1 if distance > 42 else 0
                if drift >= 3:
                    flag("subject_drift", i)
            tracks.update(rgb, i, track)
            if appearance:
                appearance.update(rgb, tracks, i)
            if features:
                features.update(rgb, tracks, i)
            if direction.get("track_walk") and i%4==0:
                last_walk_frame = rgb
            previous = rgb
    video_checks.validate(checks, count)
    if count < 2 or (expected and count != expected["frames"]):
        raise ValueError(f"Unexpected frame count {count}")
    if "faces" in checks:
        from tools.face_fidelity import audit_take
        audit_take(Path(video),reference,size,count,checks["faces"],result)
    if appearance:
        result["continuity"] = appearance.report()
    if features:
        result["world"] = features.report()
    if end:
        result["end_conditioning"] = ref.compare(ref.thumbnail(ref.still(end, size)), previous)
        if not result["end_conditioning"]["verified"]:
            flag("end_frame_mismatch", count-1)
    if direction.get("track_walk"):
        result["tracking_samples"] = len(walk_offsets)
        if len(walk_offsets)>=max(4,(count-1)//4*.75) and all(x==0 for x in walk_offsets):
            flag("tracking_static",0)
    if max_change < .5:
        flag("low_motion", 0)
    result.update(frames=count, max_delta=round(max_change, 2), max_colour_error=round(max_colour, 2),
                  max_subject_error=round(max_subject, 2) if region is not None else None,
                  passed=not events)
    return result
