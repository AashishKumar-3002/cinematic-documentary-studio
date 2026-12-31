"""Wrap the existing cut room in an isolated, managed job directory."""
import json
from pathlib import Path
import sys

from tools import cut_room


def main(folder: Path):
    data = json.loads((folder / "media.json").read_text(encoding="utf8"))
    scenes = []
    for i, source in enumerate(data["inputs"]):
        # Imported files are already copied and verified by the worker.
        scene = cut_room.clip(folder, folder / source["file"], f"Input {i+1}", still=source["kind"] == "image")
        if data["trims"]:
            start, end = data["trims"][i]
            if not 0 <= start < end <= scene["frames"]:
                raise ValueError("Trim exceeds normalized input duration")
            scene.update(start=start, end=end)
        scenes.append(scene)
    result = folder / cut_room.render(folder, scenes)
    result.replace(folder / "generated.mp4")
    print("Verified conform:", folder / "generated.mp4")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
