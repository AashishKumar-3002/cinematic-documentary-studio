"""Screen-space character animation. Positive Y points down. All intervals include both ends."""

from bisect import bisect_right
import math
import re
import sys
import wave
from array import array

from tools.director import check, filled
from tools import performance


def sample(keys, t):
    if t <= keys[0][0]:
        return keys[0][1:]
    if t >= keys[-1][0]:
        return keys[-1][1:]
    right = bisect_right(keys, t, key=lambda key: key[0])
    a, b = keys[right - 1], keys[right]
    u = (t - a[0]) / (b[0] - a[0])
    u = u * u * (3 - 2 * u)
    return [x + (y - x) * u for x, y in zip(a[1:], b[1:])]


def validate_keys(keys, n, width, label):
    check(
        isinstance(keys, list)
        and keys
        and all(
            isinstance(k, list)
            and len(k) == width + 1
            and type(k[0]) is int
            and 0 <= k[0] < n
            and all(type(v) in (int, float) and math.isfinite(v) for v in k)
            for k in keys
        )
        and all(a[0] < b[0] for a, b in zip(keys, keys[1:])),
        f"Bad {label} keys.",
    )


def joint(a, b, upper, lower, bend):
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = math.hypot(dx, dy)
    check(
        d > 0 and abs(upper - lower) <= d <= upper + lower,
        f"Unreachable target at {b}, distance {d:.2f}, reach {upper + lower:.2f}.",
    )
    along = (upper**2 - lower**2 + d * d) / (2 * d)
    height = bend * math.sqrt(max(0, upper**2 - along**2))
    return [a[0] + (along * dx - height * dy) / d, a[1] + (along * dy + height * dx) / d]


def envelope(path, fps, n):
    """RMS mouth aperture from an isolated PCM voice track."""
    values = []
    try:
        with wave.open(str(path), "rb") as stream:
            check(stream.getsampwidth() == 2, "Use a 16-bit PCM WAV voice stem.")
            for i in range(n):
                end = round((i + 1) * stream.getframerate() / fps)
                data = array("h", stream.readframes(max(0, end - stream.tell())))
                if sys.byteorder != "little":
                    data.byteswap()
                rms = math.sqrt(sum(x * x for x in data) / max(1, len(data)))
                values.append(min(1, max(0, (rms - 100) / 4200)))
    except (wave.Error, EOFError) as exc:
        raise ValueError("Invalid voice WAV.") from exc
    return values


# Presets are normalized to the actor's scale and facing. Additional keyed channels override them.
def preset(name, t):
    p = t * math.tau
    if name == "wave":
        return {"hand": [94 + 34 * math.sin(3 * p), -74 + 8 * math.sin(p)]}
    if name == "nod":
        return {"head": [0, 12 * (1 - math.cos(p)) / 2], "eyes": [0, 5]}
    if name == "reach":
        return {"hand": [65 + 85 * t, 100 - 69 * t]}
    if name == "run":
        return {
            "hand": [55 + 70 * math.cos(p), 64],
            "back": [23 - 80 * math.cos(p), 68],
            "shift": [14, -8 * math.sin(p) ** 2],
        }
    if name == "walk":
        return {
            "hand": [17 + 47 * math.cos(p), 132],
            "back": [-27 - 47 * math.cos(p), 132],
            "shift": [0, 4 * math.sin(2 * p)],
        }
    return performance.gesture(name, t)


def footstep(t, side, stride):
    # Stance foot remains at one world coordinate until toe-off.
    cycle = t + (0.5 if side == "far" else 0)
    u = cycle % 1
    lift = max(0, (u - 0.5) * 2)
    return [
        stride * (math.floor(cycle) + lift * lift * (3 - 2 * lift) - (0.5 if side == "far" else 0)),
        -24 * math.sin(math.pi * lift),
    ]


def actor_pose(actor, t, n, scale, face, audio, cues):
    phase = t / max(1, n - 1)
    phase *= actor.get("cycles", 1)
    defaults = preset(actor.get("motion"), phase) | cues

    def track(key, fallback, when=t):
        return sample(actor[key], when) if key in actor else defaults.get(key, fallback)

    x, ground = actor["origin"]
    dx, dy = track("shift", [0, 0])
    if actor.get("acting") and "shift" not in actor:
        lid, brow, curve, gaze = cues["expression"]
        dx += -brow * 0.8 - (lid - 1) * 24
        dy += (1 - lid) * 7 + gaze
    walk = actor.get("motion") in ("walk", "run")
    x += face * scale * phase * 96 if walk else 0

    def local(offset, anchor=None):
        ox, oy = anchor or (x, ground)
        return [ox + face * scale * offset[0], oy + scale * offset[1]]

    hip = local(track("pelvis", [dx * 0.45, -110 + dy]))
    shoulder = local(track("chest", [dx, -194 + dy]))
    head = local(track("head", [0, 0]), local([0, -75], shoulder))
    joints = dict(hip=hip, shoulder=shoulder, head=head)
    for side, sign in (("near", 1), ("far", -1)):
        shift = footstep(phase, side, 96) if walk else [0, 0]
        base = [x - face * scale * phase * 96, ground] if walk else [x, ground]
        ankle = local(track(side + "Foot", [sign * 24 + shift[0], shift[1]]), base)
        parent = local([sign * 14, 0], hip)
        joints[side + "Hip"] = parent
        joints[side + "Foot"] = ankle
        joints[side + "Knee"] = joint(parent, ankle, 66 * scale, 65 * scale, -face)
    joints["hand"] = local(track("hand", [54, 122]), shoulder)
    joints["back"] = local(track("back", [-50, 129]), shoulder)
    blink = min([1] + [abs(t - b) / 2 for b in actor.get("blink", [])])
    lid, brow, curve, gaze = cues["expression"]
    return {
        "curve": track("curve", [curve])[0],
        "curl": track("curl", [1])[0],
        "joints": joints,
        "scale": scale,
        "face": face,
        "blink": blink * track("lid", [lid])[0],
        "eyes": track("eyes", [2, gaze]),
        "mouth": audio[t] if audio else track("mouth", [0])[0],
        "brow": track("brow", [brow])[0],
    }


def solve(scene, cast, n, voices=None, *, fps=24):
    check(isinstance(scene, dict) and isinstance(cast, dict), "Use scene and cast objects.")
    actors, props = scene.get("actors"), scene.get("props", {})
    check(
        isinstance(actors, dict) and actors and isinstance(props, dict), "Declare actors and optional props."
    )
    frames = [{"actors": {}, "props": {}} for _ in range(n)]
    for name, actor in actors.items():
        check(isinstance(actor, dict) and isinstance(cast.get(name), dict), f"Unknown character {name}.")
        check(
            all(
                isinstance(cast[name].get(k, "#ffffff"), str)
                and re.fullmatch(r"#[0-9a-fA-F]{6}", cast[name].get(k, "#ffffff"))
                for k in ("shell", "shade", "light")
            ),
            "Use six-digit hex character colors.",
        )
        scale, face = cast[name].get("scale", 1), actor.get("face", 1)
        check(type(scale) in (int, float) and 0.1 <= scale <= 6 and face in (-1, 1), "Invalid scale or face.")
        check(
            actor.get("motion", "idle")
            in ("idle", "nod", "walk", "run", "wave", "reach", *performance.GESTURES),
            "Unknown motion.",
        )
        check(isinstance(actor.get("origin"), list), "Missing actor origin.")
        validate_keys([[0, *actor["origin"]]], n, 2, "origin")
        for key in (
            "shift",
            "head",
            "eyes",
            "hand",
            "back",
            "mouth",
            "lid",
            "curve",
            "curl",
            "brow",
            "pelvis",
            "chest",
            "nearFoot",
            "farFoot",
        ):
            if key in actor:
                validate_keys(
                    actor[key], n, 1 if key in ("mouth", "brow", "curve", "lid", "curl") else 2, key
                )
        check(
            isinstance(actor.get("blink", []), list)
            and all(type(v) is int and 0 <= v < n for v in actor.get("blink", [])),
            "Invalid blink.",
        )
        for key in ("lid", "curl"):
            check(all(0 <= v[1] <= 1 for v in actor.get(key, [])), "Expected 0 to 1 for " + key)
        check(type(actor.get("acting", False)) is bool, "Use a boolean acting switch.")
        cycles = actor.get("cycles", 1)
        check(
            type(cycles) is int
            and 1 <= cycles <= n
            and (cycles == 1 or actor.get("motion") in ("walk", "run")),
            "Invalid gait cycles.",
        )
        check(
            "lookAt" not in actor
            or (filled(actor["lookAt"]) and actor["lookAt"] in actors and actor["lookAt"] != name),
            "Unknown gaze target.",
        )
        schedule = performance.timeline(actor, n)
        for t, f in enumerate(frames):
            f["actors"][name] = actor_pose(actor, t, n, scale, face, (voices or {}).get(name), schedule[t])
    occupied = set()
    for key, prop in props.items():
        check(isinstance(prop, dict), "Expected a prop object.")
        validate_keys(prop.get("path"), n, 2, "prop")
        for t, f in enumerate(frames):
            f["props"][key] = sample(prop["path"], t)
        held = set()
        check(isinstance(prop.get("grips", []), list), "Expected a list of grips.")
        for grip in prop.get("grips", []):
            check(isinstance(grip, dict), "Expected a grip.")
            name, a, b = grip.get("actor"), grip.get("from"), grip.get("to")
            hand = grip.get("hand", "hand")
            check(
                filled(name)
                and name in actors
                and hand in ("hand", "back")
                and type(a) is int
                and type(b) is int
                and 0 <= a <= b < n,
                "Invalid grip owner or interval.",
            )
            offset = grip.get("offset", [0, 0])
            check(isinstance(offset, list), "Use a grip offset.")
            validate_keys([[0, *offset]], n, 2, "offset")
            blend = grip.get("blend", 6)
            check(type(blend) is int and blend >= 0, "Invalid approach time.")
            for t in range(max(0, a - max(1, blend) + 1), min(n, b + blend) if blend else b + 1):
                check((name, hand, t) not in occupied, f"Conflicting grips for {name} at frame {t}.")
                occupied.add((name, hand, t))
                k = min(b, max(t, a))
                weight = 1 - abs(k - t) / max(1, blend)
                weight = weight**2 * (3 - 2 * weight)
                wrist = frames[t]["actors"][name]["joints"][hand]
                for i in (0, 1):
                    target = frames[k]["props"][key][i] + offset[i]
                    wrist[i] += weight * (target - wrist[i])
                if a <= t <= b:
                    held.add(t)
        for t in range(1, n):
            if not prop.get("free") and frames[t]["props"][key] != frames[t - 1]["props"][key]:
                check(t in held and t - 1 in held, f"Unheld movement of {key} at frame {t}.")
    for t, f in enumerate(frames):
        for name, p in f["actors"].items():
            j, s = p["joints"], p["scale"]
            for part, hand in (("elbow", "hand"), ("rear", "back")):
                try:
                    j[part] = joint(j["shoulder"], j[hand], 83 * s, 80 * s, p["face"])
                except ValueError as e:
                    raise ValueError(f"{name} {hand} frame {t}: {e}") from e
            actor = actors[name]
            if "lookAt" in actor and "eyes" not in actor:
                target = f["actors"][actor["lookAt"]]["joints"]["head"]
                delta = [x - y for x, y in zip(target, j["head"])]
                p["eyes"] = [
                    delta[0] * p["face"] * 7 / max(1, math.hypot(*delta)),
                    delta[1] * 6 / max(1, math.hypot(*delta)),
                ]
            previous = frames[max(0, t - 1)]["actors"][name]
            displacement = previous["joints"]["head"][0] - j["head"][0]
            lag = previous.get("lag", 0)
            speed = 0.72 * previous.get("speed", 0) - 0.21 * lag + 0.45 * displacement
            p["speed"] = speed
            p["lag"] = min(26 * s, max(-26 * s, lag + speed))
    from tools import body_dynamics
    for name, actor in actors.items():
        if {"plants", "fingers", "wind"} & actor.keys():
            body_dynamics.animate(actor, [frame["actors"][name] for frame in frames], float(fps))
    body_dynamics.constraints(scene, frames)
    return frames


def load_take(folder, take, count, fps):
    from tools.director import read
    from tools.local_cut import inside

    scene, cast = [read(inside(folder, take[k])) for k in ("src", "cast")]
    voices = {k: envelope(inside(folder, v), fps, count) for k, v in take.get("voices", {}).items()}
    check(
        isinstance(scene, dict)
        and isinstance(scene.get("actors"), dict)
        and voices.keys() <= scene["actors"].keys(),
        "Check scene and voice actor IDs.",
    )
    check(
        take.get("skins", {}).keys() <= scene["actors"].keys()
        and take.get("objects", {}).keys() <= scene.get("props", {}).keys(),
        "Skin and object IDs must match the scene.",
    )
    frames = solve(scene, cast, count, voices, fps=fps)
    for name, path in take.get("speech", {}).items():
        check(name in scene["actors"], "Unknown speaker.")
        for f, shape in zip(frames, performance.visemes(read(inside(folder, path)), count, fps)):
            f["actors"][name]["viseme"] = shape
            f["actors"][name]["mouth"] = (performance.SHAPES[shape][1] - 2) / 14
    return frames, cast


def bake(folder, take, count, fps, size, blender, temp):
    import json
    from pathlib import Path

    from tools.shot_engines import invoke

    frames, cast = load_take(folder, take, count, fps)
    source = temp / "poses.json"
    source.write_text(json.dumps(dict(frames=frames, cast=cast, fps=float(fps), size=size)), encoding="utf8")
    output = temp / "rig.blend"
    invoke(
        [
            blender,
            "-b",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "-P",
            Path(__file__).with_name("character_blender.py"),
            "--",
            source,
            output,
        ],
        temp,
    )
    check(output.is_file(), "Blender did not write a rig.")
    return output
