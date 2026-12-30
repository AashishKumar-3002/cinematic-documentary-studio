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
    if ("video" in getattr(shot, "source", {}).get("guidance", {})
            or any("path" in p for p in shot.checks.get("pose", []))):
        return "first"
    if (shot.anchors == "auto" and supported and shot.direction.get("camera") == "locked"
            and (shot.checks.get("pose") or shot.travel == 0)):
        return "hold"
    return "first"


def plan(shot, pin, events=()):
    cues = corrections(events)
    if any("path" in p for p in shot.checks.get("pose", [])):
        cues = [key for key in cues if key not in ("pose", "connected")]
        cues.append("path")
    elif any(pair.get("coupled") for pair in shot.checks.get("pose", [])) and "connected" not in cues:
        cues.append("connected")
    result = dict(version=1, anchor=choose(shot, pin), corrections=cues)
    if "pose" in cues:
        # Preserve how the prompt was built even if the current review boxes change.
        result["pose_pairs"] = [[p["part"], p["anchor"]] for p in shot.checks.get("pose", [])[:3]]
    return result


def resolve(shot, ref, strategy):
    mode = strategy["anchor"]
    if (strategy.get("version") != 1 or mode not in ("end", "hold", "first")
            or (mode == "end") != ("end" in shot.files)):
        raise ValueError("Inconsistent take strategy")
    if "hold_frame" in strategy:
        index = strategy["hold_frame"]
        if (mode != "hold" or type(index) is not int or index % 8 or not 0 < index < shot.frames-1):
            raise ValueError("Invalid intermediate pose anchor")
    end = ref if mode == "hold" else shot.files.get("end")
    return corrected_prompt(shot, strategy.get("corrections", []), strategy.get("pose_pairs", [])), end


# Only known event categories become instructions. Never copy a vision model's
# free-form text, or append a previous correction to the original prompt.
CUES = {
    "face": "Keep each subject's eye spacing, profile and facial contours consistent. "
            "Animate natural blinks and speech without reshaping the face.",
    "tracking": "Dolly sideways at walking speed. Keep the walker centred as the background visibly scrolls past.",
    "world": "Keep the specified faces, proportions, wardrobe, props and setting consistent "
             "as the subjects move naturally. Preserve the requested changes of pose and expression.",
    "path": "Follow the directed movement smoothly, with natural joint articulation and follow-through.",
    "pose": "Maintain the depicted pose from the first frame throughout the shot.",
    "framing": "The camera stays fixed. Keep background edges aligned throughout.",
    "appearance": "Match the reference subject's silhouette, features, materials and colours throughout.",
    "light": "Hold consistent exposure, light direction and colours, with readable contrast.",
    "smooth": "Show one continuous action with gradual changes between frames.",
    "connected": "The body moves as a whole. Small shifts in the torso carry through the shoulders, "
                 "elbows and relaxed wrists. Preserve the overall pose with subtle follow-through.",
    "motion": "Make the requested action clearly visible and continuous through the middle of the shot.",
    "intent": "Perform only the specified action. Keep all other details consistent with the reference.",
    "start": "Begin exactly in the supplied opening composition.",
    "end": "Ease into the supplied final composition and settle there.",
}
EVENTS = {
    "face_drift":"face", "face_feature_loss":"face", "face_untracked":"face", "face_overlap":"face",
    "tracking_static": "tracking",
    "world_drift": "world", "region_travel": "pose", "subject_travel": "pose", "pose_change": "pose",
    "camera_drift": "framing", "region_drift": "appearance", "subject_drift": "appearance",
    "continuity_drift": "appearance", "luma_jump": "light", "palette_drift": "light",
    "low_contrast": "light", "abrupt_change": "smooth", "frozen_run": "motion",
    "stuck_region": "connected", "low_motion": "motion", "vision_revise": "intent", "first_frame_mismatch": "start",
    "end_frame_mismatch": "end",
}


def corrections(events):
    return sorted({EVENTS[e.split(":")[0]] for e in events if e.split(":")[0] in EVENTS})


def corrected_prompt(shot, cues, pairs):
    from tools.video_characters import identifier
    if not isinstance(pairs, list) or len(pairs) > 3:
        raise ValueError("Invalid saved pose pairs")
    if (not isinstance(cues, list) or len(cues) > len(CUES)
            or any(not isinstance(key, str) or key not in CUES for key in cues)):
        raise ValueError("Unexpected correction in take strategy")
    parts = [shot.direction["prompt"]]
    for key in cues:
        if key == "framing" and shot.direction.get("camera") != "locked":
            continue
        if key == "pose":
            for pair in pairs:
                if not isinstance(pair, list) or len(pair) != 2:
                    raise ValueError("Invalid saved pose pair")
                part, anchor = (identifier(name).replace("-", " ").replace("_", " ") for name in pair)
                parts.append(f"Keep the {part} in its original position relative to the {anchor}.")
            if not pairs:
                parts.append(CUES[key])
        else:
            parts.append(CUES[key])
    return " ".join(parts)


def retry(shot, pin, previous, events):
    """Change conditioning in response to observed failures without changing the pin."""
    result = plan(shot, pin, events)
    cues = result["corrections"]
    if not events:
        return previous.copy()
    if ("path" in cues or "guidance" in getattr(shot, "source", {}) or shot.anchors != "auto"
            or "end" in shot.files or pin.get("backend") not in DUAL):
        return result
    if "motion" in cues or any(e.startswith("stuck_region:") for e in events):
        # Back off one level before changing a frozen take's seed.
        result["anchor"] = "hold" if previous.get("hold_frame") else "first"
    elif shot.direction.get("camera") == "locked" and set(cues) & {"pose", "framing", "appearance"}:
        result["anchor"] = "hold"
        if previous["anchor"] == "hold" and shot.frames >= 17:
            result["hold_frame"] = ((shot.frames-1)//16)*8
    return result
