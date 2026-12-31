"""Immutable local character references. Asset bytes never go in a project plan."""
import hashlib
import json
from pathlib import Path
import re
import tempfile

from tools.video_registry import linked


def identifier(name):
    if (not isinstance(name, str) or not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", name)
            or re.fullmatch("(con|prn|aux|nul|com[0-9]|lpt[0-9])", name)):
        raise ValueError("Use a portable lowercase ID with letters, numbers, underscores or dashes")
    return name


def box(values):
    if (not isinstance(values, (list, tuple)) or len(values) != 4
            or not all(type(n) in (int, float) and 0 <= n <= 1 for n in values)
            or values[2] - values[0] < .05 or values[3] - values[1] < .05):
        raise ValueError("Use normalized left top right bottom with width and height at least 0.05")
    return list(values)


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def library(root):
    path = root / ".characters"
    if linked(path):
        raise ValueError("Character library must not be a link")
    return path


def load(root, name):
    path = library(root) / identifier(name)
    image, manifest = path / "reference.png", path / "character.json"
    if any(linked(p) for p in (path, image, manifest)) or not manifest.is_file() or not image.is_file():
        raise ValueError(f"Missing or linked character {name}")
    data = json.loads(manifest.read_text(encoding="utf8"))
    if (data.get("id") != name or data.get("version") != 1 or
            not isinstance(data.get("description"), str) or data.get("sha256") != digest(image)):
        raise ValueError(f"Changed or invalid character {name}. Register a new ID.")
    if data.get("region") is not None:
        box(data["region"])
    return data, image


def register(root, name, source, description="", region=None):
    from tools.video_reference import still
    base = library(root)
    target = base / identifier(name)
    if target.exists() or linked(target):
        raise ValueError("Character already registered. Use a new ID for another version.")
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base, prefix=".adding-") as scratch:
        stage = Path(scratch) / name
        stage.mkdir()
        image = stage / "reference.png"
        still(source).save(image)
        data = dict(version=1, id=name, description=description.strip(), sha256=digest(image),
                    region=box(region) if region is not None else None)
        (stage / "character.json").write_text(json.dumps(data, indent=2), encoding="utf8")
        stage.rename(target)
    return data


def list_all(root):
    base = library(root)
    if not base.is_dir():
        return []
    return [load(root, p.name)[0] for p in sorted(base.iterdir())
            if p.is_dir() and not p.name.startswith(".")]
