"""Translate reusable visual direction into prompts and measurable reference cues."""
import json
from pathlib import Path


STYLES = Path(__file__).resolve().parents[1] / "generation/styles.json"


def styles():
    result = json.loads(STYLES.read_text(encoding="utf8"))
    if not isinstance(result, dict) or not all(isinstance(v, str) and v.strip() for v in result.values()):
        raise ValueError("Expected named style descriptions")
    return result


def palette(image):
    """A small set of shared scene colours, ordered by area."""
    indexed = image.resize((96, 54)).quantize(colors=5)
    values = indexed.getpalette()
    return ["#%02x%02x%02x" % tuple(values[i*3:i*3+3])
            for count, i in sorted(indexed.getcolors(), reverse=True) if count > 52]


def colour_profile(rgb):
    # Per-channel quantiles give a compact, position-independent colour signature.
    import numpy as np
    return np.percentile(rgb, [10, 25, 50, 75, 90], axis=(0, 1))


def colour_error(profile, rgb):
    import numpy as np
    return float(np.mean(np.abs(np.asarray(profile) - colour_profile(rgb))))


CAMERAS = {
    "orbit": "Arc around the subject, keeping it centred as the background shifts in perspective.",
    "crane": "Rise smoothly on a crane and tilt down to retain the subject.",
    "handheld": "Restrained handheld breathing and small weight shifts. Keep the horizon steady.",
    "locked": "Fixed tripod shot. Keep the background, viewpoint and framing stationary.",
    "pan-left": "The camera pans smoothly to the left at a constant rate.",
    "pan-right": "The camera pans smoothly to the right at a constant rate.",
    "push-in": "A slow dolly toward the subject with natural parallax.",
    "pull-back": "The camera gradually dollies away to reveal the setting.",
    "track": "Track the subject at a steady distance, keeping it in frame.",
}


def prepare(prompt, *, style=None, look=None, camera=None, motion=None, pose=None):
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Provide a shot description")
    parts = [prompt.strip()]
    result = {}
    if style is not None:
        profiles = styles()
        if not isinstance(style, str) or style not in profiles:
            raise ValueError("Unknown style. Choose " + ", ".join(profiles))
        parts.append(profiles[style])
        result["style"] = style
    if look:
        from tools.video_reference import still, thumbnail
        image = still(look)
        result["palette"] = palette(image)
        result["colour_profile"] = colour_profile(thumbnail(image)).tolist()
        parts.append("Keep this colour palette throughout the shot: " + ", ".join(result["palette"]) + ".")
    if camera is not None:
        if not isinstance(camera, str) or camera not in CAMERAS:
            raise ValueError("Unknown camera direction")
        parts.append(CAMERAS[camera])
        result["camera"] = camera
    for key, label, instruction in (("pose", "Starting pose", pose), ("motion", "Action", motion)):
        if instruction is not None:
            if not isinstance(instruction, str) or not instruction.strip():
                raise ValueError("Provide a nonempty " + key)
            result[key] = instruction.strip()
            parts.append(f"{label}: {instruction.strip()}")
    result["prompt"] = " ".join(parts)
    return result


def flags(parser):
    parser.add_argument("--style", choices=sorted(styles()), help="Shared rendering style")
    parser.add_argument("--look", type=Path, help="Use a still as a colour palette, separately from the pose")
