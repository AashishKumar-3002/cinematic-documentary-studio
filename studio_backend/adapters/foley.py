"""Motion estimates for recorded effects. No synthetic sound generation."""
import re
import numpy as np
from studio_backend.contracts import SpatialOptions
from .perception import FPS


def trajectory(activity, text):
    def side(block):
        weights = block.mean(axis=(0, 1))
        if weights.sum() < 1:
            return 0.0, 0.0
        pan = np.average(np.linspace(-1, 1, len(weights)), weights=weights)
        return float(pan), float((block > 0).mean())
    n = max(1, len(activity)//3)
    left, a = side(activity[:n])
    right, b = side(activity[-n:])
    start, end = 1., 1.
    if re.search(r"approach|towards? (?:the )?camera|closer", text):
        start = 4.
    elif re.search(r"reced|depart|moves? away|shrinking", text):
        end = 4.
    elif min(a, b) > .005:
        end = float(np.clip(np.sqrt(a/b), 1, 3))
        start = float(np.clip(np.sqrt(b/a), 1, 3))
    return SpatialOptions(pan_start=left, pan_end=right, distance_start_m=start, distance_end_m=end)


def peaks(activity, kind):
    strength = activity.mean(axis=(1, 2))
    chosen = []
    for index in strength.argsort()[::-1]:
        if strength[index] <= .02:
            break
        if all(abs(index - other) >= 4 for other in chosen):
            chosen.append(int(index))
            if kind != "footsteps":
                break
    return sorted((i + 1)/FPS for i in chosen)


