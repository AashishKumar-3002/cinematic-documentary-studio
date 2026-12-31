"""Time-based gestures, expression tracks and local speech cues."""

import math
from tools.director import check

# near wrist x/y, far wrist x/y, body displacement x/y and head displacement x/y
GESTURES = {
    "punch": (157, -12, 38, -14, 25, 6, 8, 0),
    "block": (38, -72, 56, -59, -14, 5, -6, 3),
    "clap": (82, 30, 82, 30, 0, 3, 0, 4),
    "stretch": (38, -150, -38, -150, 0, -8, 0, -6),
    "carry": (78, 78, 51, 78, -9, 3, 0, 8),
    "dance": (113, -57, -91, 61, 24, 16, -14, 8),
    "flinch": (16, -55, -35, -53, -20, 24, -3, 9),
    "point": (150, -25, -42, 117, 16, 0, 7, -4),
    "salute": (80, -89, -21, 135, 3, 0, 2, -3),
    "shrug": (103, -6, -103, -6, 0, -6, 0, 11),
    "guard": (68, -43, 91, 0, -9, 11, 0, 5),
    "duck": (50, -36, -40, -50, 21, 47, 2, 13),
    "bow": (61, 112, -31, 125, 45, 29, 21, 20),
    "listen": (69, -55, -47, 111, 17, 3, 13, 0),
    "celebrate": (83, -128, -83, -128, 0, -9, 0, -5),
    "offer": (124, 52, 122, 63, 10, 6, 10, 0),
    "think": (42, -20, -18, 124, 2, 3, 3, 7),
    "push": (153, 28, 149, 37, 32, 12, 9, 4),
}
# eyelid openness, brow slant, mouth curvature, gaze y
FACES = {
    "neutral": (1, 0, 0, 0),
    "happy": (0.7, 1, 5, -1),
    "surprised": (1.3, 0, 0, -3),
    "angry": (0.55, -8, -4, 1),
    "worried": (0.87, 7, -4, 3),
    "tired": (0.33, 2, -2, 5),
    "focused": (0.65, -4, 0, 0),
}
# Rhubarb mouth shapes including closed/rest and extended F/V and L.
SHAPES = {
    "X": (17, 2),
    "A": (19, 2),
    "B": (22, 5),
    "C": (24, 10),
    "D": (20, 16),
    "E": (13, 11),
    "F": (8, 8),
    "G": (21, 5),
    "H": (16, 10),
}


def gesture(name, phase):
    if name not in GESTURES:
        return {}
    weight = min(1, min(phase, 1 - phase) * 4)
    weight = weight * weight * (3 - 2 * weight)
    rest = (54, 122, -50, 129, 0, 0, 0, 0)
    values = [a + (b - a) * weight for a, b in zip(rest, GESTURES[name])]
    return {key: values[i * 2 : i * 2 + 2] for i, key in enumerate(("hand", "back", "shift", "head"))}


def timeline(actor, n):
    marks = actor.get("gestures", [])
    check(isinstance(marks, list), "Use a list of [start,end,gesture] entries.")
    poses = [{} for _ in range(n)]
    last = -1
    for item in marks:
        check(
            isinstance(item, list)
            and len(item) == 3
            and isinstance(item[2], str)
            and item[2] in GESTURES
            and all(type(i) is int for i in item[:2])
            and last < item[0] < item[1] < n,
            "Invalid or overlapping gesture.",
        )
        a, last, name = item
        for i in range(a, last + 1):
            poses[i] = gesture(name, (i - a) / (last - a))
    check(isinstance(actor.get("blends", []), list), "Expected blends list.")
    for blend in actor.get("blends", []):
        check(
            isinstance(blend, list)
            and len(blend) == 4
            and all(type(x) is int for x in blend[:2])
            and last < blend[0] < blend[1] < n
            and all(isinstance(x, str) and x in GESTURES for x in blend[2:]),
            "Invalid blend.",
        )
        a, last, left, right = blend
        start, end = gesture(left, 0.5), gesture(right, 0.5)
        for i in range(a, last + 1):
            t = (i - a) / (last - a)
            u = t * t * (3 - 2 * t)
            poses[i] = {k: [x + (y - x) * u for x, y in zip(start[k], end[k])] for k in start}
    faces = actor.get("expressions", [[0, "neutral"]])
    last = -1
    check(isinstance(faces, list) and faces, "Use expression keys.")
    current = FACES["neutral"]
    changes = {}
    for entry in faces:
        check(
            isinstance(entry, list)
            and len(entry) == 2
            and type(entry[0]) is int
            and last < entry[0] < n
            and isinstance(entry[1], str)
            and entry[1] in FACES,
            "Invalid expression.",
        )
        last, label = entry
        changes[last] = FACES[label]
    start = target = current
    since = 0
    for t, pose in enumerate(poses):
        if t in changes:
            start, target, since = current, changes[t], t
        u = 1 if since == 0 else min(1, (t - since + 1) / 4)
        current = tuple(a + (b - a) * u for a, b in zip(start, target))
        pose["expression"] = current
    return poses


def visemes(data, n, fps):
    cues = data.get("mouthCues") if isinstance(data, dict) else None
    check(isinstance(cues, list) and cues, "Expected Rhubarb mouthCues.")
    result = ["X"] * n
    previous = 0
    for cue in cues:
        check(isinstance(cue, dict), "Expected a speech cue.")
        a, b, v = (cue.get(k) for k in ("start", "end", "value"))
        check(
            all(type(t) in (int, float) and math.isfinite(t) for t in (a, b))
            and previous <= a < b
            and isinstance(v, str)
            and v in SHAPES,
            "Invalid or overlapping speech cue.",
        )
        previous = b
        for i in range(max(0, math.ceil(a * float(fps) - 0.5)), min(n, math.ceil(b * float(fps) - 0.5))):
            result[i] = v
    return result
