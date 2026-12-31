"""Register trusted ComfyUI API exports from the owner CLI only."""
import argparse
import json
import os
from pathlib import Path
import re

from .adapters import comfy


def inventory(role):
    root = os.getenv("RUSHES_COMFY_WORKFLOWS")
    if not root:
        return []
    result = []
    for path in sorted(Path(root).glob("*.json")):
        try:
            if path.is_symlink() or path.stat().st_size > 2**20:
                continue
            quality = json.loads(path.read_bytes())["quality"]
            spec = dict(role=role, capability="video.animate" if role == "image-to-video" else "video.generate",
                        generation=dict(quality=quality))
            _, digest = comfy.manifest(path.stem, spec)
            result.append(dict(workflow=path.stem, quality=quality, sha256=digest, verified=False))
        except (ValueError, KeyError, TypeError, OSError, AttributeError):
            continue
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("graph", type=Path)
    parser.add_argument("--bind", action="append", required=True, help="parameter=node.field")
    parser.add_argument("--output", required=True)
    parser.add_argument("--role", action="append", required=True,
                        choices=["cinematic","preview","animation","image-to-video","sync-audio"])
    parser.add_argument("--quality", choices=["preview","production"], required=True)
    args = parser.parse_args()
    if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", args.name) or not os.getenv("RUSHES_COMFY_WORKFLOWS"):
        parser.error("Set RUSHES_COMFY_WORKFLOWS and use a lowercase workflow slug")
    graph = json.loads(args.graph.read_bytes())
    if not isinstance(graph, dict) or not graph or "nodes" in graph:
        parser.error("Use an API-format export")
    nodes = comfy.request("/object_info")
    for node in graph.values():
        if node["class_type"] not in nodes:
            parser.error("Missing ComfyUI node: " + node["class_type"])
    bindings = {}
    for assignment in args.bind:
        key, target = assignment.split("=", 1)
        node, field = target.split(".", 1)
        if key in bindings or isinstance(graph[node]["inputs"][field], list):
            parser.error("Bind each parameter once to a literal input")
        bindings[key] = [node, field]
    data = dict(graph=graph, bindings=bindings, output=args.output, quality=args.quality, roles=args.role)
    for role in args.role:
        comfy.validate(data, dict(role=role, generation=dict(quality=args.quality),
                                  capability="video.animate" if role == "image-to-video" else "video.generate"))
    raw = json.dumps(data).encode()
    if len(raw) > 2**20:
        parser.error("Workflow exceeds 1 MiB")
    root = Path(os.environ["RUSHES_COMFY_WORKFLOWS"])
    root.mkdir(parents=True, exist_ok=True)
    path = root / (args.name + ".json")
    with path.open("xb") as stream:
        stream.write(raw)
    print(path)


if __name__ == "__main__":
    main()
