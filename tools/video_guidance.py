"""Interior LTX image conditions. No compositing or changes to reviewed media."""
from tempfile import TemporaryDirectory
from pathlib import Path

from tools import local_cut, video_reference
from tools.studio_runtime import find_tool, frame_passthrough


def schedule(config, count):
    if not isinstance(config, dict) or set(config) - {"every", "strength", "video"}:
        raise ValueError("Use guidance with every, strength and an optional video")
    step, strength = config.get("every", 8), config.get("strength", .4)
    if type(step) is not int or not 0 < step < count-1 or step % 8:
        raise ValueError("Use a positive multiple of 8 before the last frame for guidance.every")
    if type(strength) not in (float, int) or not 0 < strength <= 1:
        raise ValueError("Use guidance.strength above 0 and at most 1")
    return [dict(frame=i, strength=strength,
                 image=f"guide-{i:06}.png" if "video" in config else "reference.png")
            for i in range(step, count-1, step)]


def prepare(config, video, folder, count, size):
    keys = schedule(config, count)
    if video is not None:
        # Decode once by frame number, avoiding time-based seeks or FPS conversion.
        step = keys[0]["frame"]
        with TemporaryDirectory(dir=folder) as tmp:
            local_cut.run("ffmpeg", "-nostdin", "-protocol_whitelist", "file", "-i", video,
                          "-map", "0:v:0", "-vf", f"select=gt(n,0)*not(mod(n,{step}))".replace(",", r"\,"),
                          *frame_passthrough(find_tool("ffmpeg")), "-frames:v", str(len(keys)),
                          "-start_number", "0", Path(tmp) / "%06d.png")
            for index, key in enumerate(keys):
                path = Path(tmp) / f"{index:06}.png"
                if not path.is_file():
                    raise ValueError(f"Missing guidance frame {key['frame']}")
                video_reference.still(path, size).save(folder / key["image"])
    return keys


def paths(take):
    if "keyframes" not in take:
        return []
    keys = take["keyframes"]
    if (not isinstance(keys, list) or not keys or "first" not in take
            or {"guide", "hold_frame"} & take.keys()):
        raise ValueError("Use interior keyframes with a first image and no other guide")
    previous = 0
    for key in keys:
        if (not isinstance(key, dict) or set(key) != {"frame", "image", "strength"}
                or type(key["frame"]) is not int or key["frame"] <= previous or key["frame"] % 8
                or type(key["strength"]) not in (int, float) or not 0 < key["strength"] <= 1
                or not isinstance(key["image"], str) or not key["image"].strip()):
            raise ValueError("Invalid or unordered interior keyframes")
        previous = key["frame"]
    return [k["image"] for k in keys]
