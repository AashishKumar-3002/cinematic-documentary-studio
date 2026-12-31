"""Bounded moving-region sharpness evidence; not semantic object detection."""
import subprocess
import numpy as np
from tools.studio_runtime import find_tool


def compare(previous, current, tile=24):
    """Use frame differences to locate changing regions, edge spread to measure blur.

    Contrast normalization avoids confusing a dim or uniformly colored tile with
    a blurry one. A static textured background is only a reference, not a subject
    segmentation mask. Cuts, camera moves and flat scenes may be inconclusive.
    """
    a, b = previous.astype(np.float32), current.astype(np.float32)
    h, w = b.shape
    moving, still = [], []
    for y in range(0, h-tile+1, tile):
        for x in range(0, w-tile+1, tile):
            p = b[y:y+tile, x:x+tile]
            q = a[y:y+tile, x:x+tile]
            delta = float(np.abs(p-q).mean())
            # Gradient strength versus second difference (edge spread).
            dx = np.diff(p, axis=1)
            dy = np.diff(p, axis=0)
            gradient = float(np.abs(dx).mean() + np.abs(dy).mean())
            if gradient < 1.5 or float(p.std()) < 5:
                continue
            curvature = float(np.abs(np.diff(dx, axis=1)).mean() +
                              np.abs(np.diff(dy, axis=0)).mean())
            score = curvature / gradient
            if delta >= 5:
                moving.append(score)
            elif delta <= 2:
                still.append(score)
    return moving, still


def inspect(path, width=416, height=240, sample_fps=6):
    """Stream a small decoded proxy; persistent blur is a review signal, not proof."""
    count = width * height
    cmd = [find_tool("ffmpeg"), "-v", "error", "-xerror", "-nostdin", "-i", str(path),
           "-map", "0:v:0", "-vf", f"fps={sample_fps},scale={width}:{height}:force_original_aspect_ratio=decrease:flags=area,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,format=gray",
           "-f", "rawvideo", "-"]
    frames = pairs = flagged = 0
    moving_sum = still_sum = 0.0
    previous = None
    first_sample = None
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        try:
            while raw := proc.stdout.read(count):
                if len(raw) != count:
                    raise ValueError("Incomplete sharpness decode")
                current = np.frombuffer(raw, dtype=np.uint8).reshape(height,width)
                if previous is not None:
                    moving, still = compare(previous, current)
                    if len(moving) >= 4 and len(still) >= 4:
                        pairs += 1
                        # Lower quartile localizes recurring soft edges rather than
                        # averaging away the moving subject with a sharp background.
                        m, s = float(np.quantile(moving,.25)), float(np.quantile(still,.5))
                        moving_sum += m
                        still_sum += s
                        if m < 1.15 and m < .80 * s:
                            flagged += 1
                            if first_sample is None:
                                first_sample = frames
                previous = current
                frames += 1
            if proc.wait() or frames == 0:
                raise ValueError("Sharpness inspection could not decode video")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    verdict = "inconclusive" if pairs < 3 else (
        "possible_moving_region_blur" if flagged >= 3 and flagged / pairs >= .5 else "no_persistent_signal")
    return dict(verdict=verdict, samples=frames, comparable_pairs=pairs, flagged_pairs=flagged,
                first_sample=first_sample, sample_fps=sample_fps,
                moving_edge_score=round(moving_sum / pairs,4) if pairs else None,
                reference_edge_score=round(still_sum / pairs,4) if pairs else None,
                limitation="Motion regions are not semantic subjects; deliberate blur, cuts and camera motion require visual review.")
