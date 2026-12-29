"""Deterministic shot controls. Generation decisions never relax review limits."""

DUAL = {"ltx", "mlx-native"}


def validate_anchor(mode, direction, explicit):
    if mode not in ("auto", "first", "hold"):
        raise ValueError("anchors must be auto, first or hold")
    if explicit and mode != "auto":
        raise ValueError("Use either an explicit end image or an anchor override")
    if mode == "hold" and direction.get("camera") != "locked":
        raise ValueError("Holding the reference requires a locked camera")
    return mode


def choose(shot, pin):
    supported = pin.get("backend") in DUAL
    if "end" in shot.files or shot.anchors == "hold":
        if not supported:
            raise ValueError("This pinned renderer does not support a final image")
        return "end" if "end" in shot.files else "hold"
    if (shot.anchors == "auto" and supported and shot.direction.get("camera") == "locked"
            and (shot.checks.get("pose") or shot.travel == 0)):
        return "hold"
    return "first"


def plan(shot, pin):
    return dict(version=1, anchor=choose(shot, pin))


def resolve(shot, ref, strategy):
    mode = strategy["anchor"]
    if (strategy.get("version") != 1 or mode not in ("end", "hold", "first")
            or (mode == "end") != ("end" in shot.files)):
        raise ValueError("Inconsistent take strategy")
    end = ref if mode == "hold" else shot.files.get("end")
    return shot.direction["prompt"], end
