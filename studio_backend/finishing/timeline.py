"""Hash-bound, frame-clock edit boundaries shared by managed and exported takes."""
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def record(frames, fps, cuts, sha256):
    if isinstance(frames, str) and frames.isdigit():
        frames = int(frames)
    rate = Fraction(fps)
    if type(frames) is not int or frames < 1 or rate <= 0:
        raise ValueError("Invalid picture timeline clock")
    if not isinstance(cuts, list) or any(type(n) is not int or not 0 < n < frames for n in cuts):
        raise ValueError("Invalid picture timeline boundaries")
    if cuts != sorted(set(cuts)):
        raise ValueError("Picture timeline boundaries must be unique and sorted")
    return dict(version=1, frames=frames, fps=str(rate), cuts=cuts, sha256=sha256)


def verify(data, source, sha256):
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("Unsupported picture timeline")
    try:
        result = record(data["frames"], data["fps"], data["cuts"], data["sha256"])
    except (KeyError, TypeError, ZeroDivisionError) as exc:
        raise ValueError("Malformed picture timeline") from exc
    if (result["sha256"] != sha256 or result["frames"] != int(source["frames"])
            or Fraction(result["fps"]) != Fraction(source["fps"])):
        raise ValueError("Picture timeline does not match the video hash or frame clock")
    return result


def sidecar(path):
    return Path(path).with_suffix(".timeline.json")


def load(path, source, sha256):
    file = sidecar(path)
    if not file.is_file():
        return None
    return verify(json.loads(file.read_text(encoding="utf8")), source, sha256)


def write(path, data):
    sidecar(path).write_text(json.dumps(data, indent=2), encoding="utf8")


def rows_cuts(rows, frames):
    """First frame of each hard edit. A dissolve is intentionally not a cut."""
    if not rows or rows[0]["start"] != 0 or rows[-1]["end"] != frames:
        raise ValueError("Edit rows do not cover the picture timeline")
    result = []
    for prev, row in zip(rows, rows[1:]):
        if prev["end"] != row["start"]:
            raise ValueError("Non-contiguous edit rows")
        if not row.get("overlap") and not row.get("dissolve") and row.get("transition") != "dissolve":
            result.append(row["start"])
    # Episode rows can carry their own verified scene shot boundaries.
    # Exclude source cuts trimmed away or covered by an intentional dissolve.
    for row in rows:
        for n in row.get("shot_cuts", []):
            if type(n) is not int or not 0 < n < row["frames"]:
                raise ValueError("Invalid nested shot boundary")
            position = row["start"] + n - row.get("trim_in", 0)
            if row["start"] + row.get("dissolve", 0) < position < row["end"]:
                result.append(position)
    return sorted(set(result))


def remap(data, frames, fps, sha256):
    ratio = Fraction(fps) / Fraction(data["fps"])
    cuts = sorted({math.ceil(n * ratio) for n in data["cuts"] if 0 < math.ceil(n * ratio) < frames})
    return record(frames, fps, cuts, sha256)
