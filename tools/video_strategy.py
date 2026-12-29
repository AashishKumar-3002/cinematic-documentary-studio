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


def plan(shot, pin, events=()):
    return dict(version=1, anchor=choose(shot, pin), corrections=corrections(events))


def resolve(shot, ref, strategy):
    mode = strategy["anchor"]
    if (strategy.get("version") != 1 or mode not in ("end", "hold", "first")
            or (mode == "end") != ("end" in shot.files)):
        raise ValueError("Inconsistent take strategy")
    end = ref if mode == "hold" else shot.files.get("end")
    return corrected_prompt(shot, strategy.get("corrections", [])), end


# Only known event categories become instructions. Never copy a vision model's
# free-form text, or append a previous correction to the original prompt.
CUES = {
    "pose": "Maintain the depicted pose from the first frame throughout the shot.",
    "framing": "The camera stays fixed. Keep background edges aligned throughout.",
    "appearance": "Match the reference subject's silhouette, features, materials and colours throughout.",
    "light": "Hold consistent exposure, light direction and colours, with readable contrast.",
    "smooth": "Show one continuous action with gradual changes between frames.",
    "motion": "Make the requested action clearly visible and continuous through the middle of the shot.",
    "intent": "Perform only the specified action. Keep all other details consistent with the reference.",
    "start": "Begin exactly in the supplied opening composition.",
    "end": "Ease into the supplied final composition and settle there.",
}
EVENTS = {
    "region_travel": "pose", "subject_travel": "pose", "pose_change": "pose",
    "camera_drift": "framing", "region_drift": "appearance", "subject_drift": "appearance",
    "continuity_drift": "appearance", "luma_jump": "light", "palette_drift": "light",
    "low_contrast": "light", "abrupt_change": "smooth", "frozen_run": "motion",
    "low_motion": "motion", "vision_revise": "intent", "first_frame_mismatch": "start",
    "end_frame_mismatch": "end",
}


def corrections(events):
    return sorted({EVENTS[e.split(":")[0]] for e in events if e.split(":")[0] in EVENTS})


def corrected_prompt(shot, cues):
    if (not isinstance(cues, list) or len(cues) > len(CUES)
            or any(not isinstance(key, str) or key not in CUES for key in cues)):
        raise ValueError("Unexpected correction in take strategy")
    parts = [shot.direction["prompt"]]
    for key in cues:
        if key == "framing" and shot.direction.get("camera") != "locked":
            continue
        if key == "pose":
            for pair in shot.checks.get("pose", [])[:3]:
                part, anchor = (pair[k].replace("-", " ").replace("_", " ") for k in ("part", "anchor"))
                parts.append(f"Keep the {part} in its original position relative to the {anchor}.")
            if not shot.checks.get("pose"):
                parts.append(CUES[key])
        else:
            parts.append(CUES[key])
    return " ".join(parts)
