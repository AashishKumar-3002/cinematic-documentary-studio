"""Small pinned Real-ESRGAN models. No repository code is downloaded or executed."""
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from urllib.request import urlopen

from tools.director import check

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT/"generation/enhancement.lock.json").read_text(encoding="utf8"))


def family(style):
    return "anime" if style in ("anime", "illustration") else "general"


def destination(style):
    cache = Path(os.getenv("STUDIO_ENHANCE_ROOT", ROOT/".cache"/"enhancement")).expanduser()
    return cache / LOCK[family(style)]["file"]


def verified(data, spec):
    return len(data) == spec["bytes"] and hashlib.sha256(data).hexdigest() == spec["sha256"]


def weights(style, install=False):
    spec = LOCK[family(style)]
    path = destination(style)
    check(not path.is_symlink(), "Unexpected linked enhancement checkpoint")
    if path.exists():
        check(path.is_file() and path.stat().st_size == spec["bytes"],
              f"Invalid enhancement file length. Move {path} aside and install again.")
        data = path.read_bytes()
        check(verified(data, spec), f"Checksum mismatch. Move {path} aside and install again.")
        return data
    if not install:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    url = LOCK["release"] + spec["file"]
    print(f"Installing {spec['file']} ({spec['bytes']} bytes) from {url}", flush=True)
    with urlopen(url, timeout=90) as response:
        check(response.geturl().startswith("https://"), "Insecure model redirect")
        data = response.read(spec["bytes"]+1)
    check(verified(data,spec), "Incorrect model bytes. Installation cancelled.")
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        name = Path(tmp.name)
        tmp.write(data)
    try:
        os.replace(name, path)
    finally:
        name.unlink(missing_ok=True)
    return data
