"""Wrap the existing cut room in an isolated, managed job directory."""
import json
from pathlib import Path
import sys

from tools import cut_room
from studio_backend.finishing import timeline
from fractions import Fraction


def main(folder: Path):
    data = json.loads((folder / "media.json").read_text(encoding="utf8"))
    scenes = []
    boundaries = []
    cursor = 0
    for i, source in enumerate(data["inputs"]):
        # Imported files are already copied and verified by the worker.
        scene = cut_room.clip(folder, folder / source["file"], f"Input {i+1}", still=source["kind"] == "image")
        if data["trims"]:
            start, end = data["trims"][i]
            if not 0 <= start < end <= scene["frames"]:
                raise ValueError("Trim exceeds normalized input duration")
            scene.update(start=start, end=end)
        if i:
            boundaries.append(cursor)
        # Nested managed cuts remain exact when the conform kept the 24fps clock.
        # For other source rates the detector supplements the known clip joins.
        prior = source.get("picture_timeline")
        if prior and Fraction(prior["fps"]) == 24 and prior["frames"] == scene["frames"]:
            boundaries.extend(cursor+n-scene["start"] for n in prior["cuts"]
                              if scene["start"] < n < scene["end"])
        cursor += scene["end"]-scene["start"]
        scenes.append(scene)
    result = folder / cut_room.render(folder, scenes)
    output = folder / "generated.mp4"
    result.replace(output)
    record = timeline.record(cursor, 24, sorted(set(boundaries)), timeline.digest(output))
    (folder / "composition.json").write_text(json.dumps(dict(status="technical_pass",picture_timeline=record)),
                                             encoding="utf8")
    print("Verified conform:", folder / "generated.mp4")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
