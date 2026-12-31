"""Data-only model location registry shared by the CLI and shot renderer."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re


def root_entries(root):
    """Only the studio cache and explicit opt-in locations. No home or app scanning."""
    extra = os.environ.get("STUDIO_MODEL_DIRS", "").split(os.pathsep)
    return list(dict.fromkeys([root, *(Path(s).expanduser().resolve() for s in extra if s)]))


def linked(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def children(base):
    return [p for p in sorted(base.iterdir()) if not p.name.startswith(".")
            and not linked(p) and p.is_dir()]


def kind(path):
    if (path / "model_index.json").is_file():
        return "diffusers"
    if (path / "studio-source.json").is_file() and (path / "split_model.json").is_file():
        return "mlx-native"
    if ((path / "phosphene_quant_manifest.json").is_file() or
            ((path / "transformer-distilled.safetensors").is_file()
             and (path / "connector.safetensors").is_file())):
        return "mlx"
    return None


def scan(base):
    """Check only the supplied bundle or its direct children, never walk home drives."""
    if not base.is_dir():
        return []
    if kind(base):
        return [base]
    return [p for p in children(base) if kind(p)]


def catalog(root):
    paths = {}
    for base in root_entries(root):
        for path in scan(base):
            paths[path] = re.sub(r"[^A-Za-z0-9._-]+", "-", path.name).strip("-._") or "model"
    frequencies = Counter(paths.values())
    names = {}
    for path, stem in paths.items():
        name = stem
        if stem == "auto" or (frequencies[stem] > 1 and path.parent != root):
            name += "-" + hashlib.sha256(os.fsencode(path)).hexdigest()[:12]
        if name in names:
            raise ValueError("Ambiguous model ID: " + name)
        names[name] = path
    return names


def locate(root, name):
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", name):
        raise ValueError("Use a registered model name")
    return catalog(root).get(name, root / name)


def encoder_candidate(path):
    return all((path / filename).is_file() for filename in
               ("config.json", "tokenizer_config.json", "tokenizer.json", "model.safetensors.index.json"))


def encoder_for(directory):
    candidates = [p for p in children(directory.parent) if p != directory and encoder_candidate(p)
                  and not kind(p)]
    if len(candidates) != 1:
        raise ValueError("Expected one sibling encoder. Keep the matching indexed encoder beside the video bundle.")
    return candidates[0]


def encoder_files(path):
    filename = "model.safetensors.index.json"
    data = json.loads((path / filename).read_text(encoding="utf8"))
    weights = data.get("weight_map") if isinstance(data, dict) else None
    if not isinstance(weights, dict) or not weights:
        raise ValueError("Encoder index lacks a weight_map")
    for filename in weights.values():
        if (not isinstance(filename, str) or not re.fullmatch(r"[\w.-]+\.safetensors", filename)):
            raise ValueError("Unsafe encoder shard name")
    return sorted(set(weights.values()))
