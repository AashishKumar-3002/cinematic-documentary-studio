"""Render the rigid BoneDry clip through Jolteon and cut a five-second proof."""

import json
from pathlib import Path
import shutil
import struct
import subprocess


SOURCE = Path(__file__).resolve().parent
FPS = 24


def packed_pose(clips, frame):
    """Bake an exact frame from BoneDry's rigid TRS tracks into a static GLB."""
    size, tag = struct.unpack_from("<I4s", clips, 12)
    if tag != b"JSON" or clips[:8] != b"glTF\x02\x00\x00\x00":
        raise ValueError("Expected a glTF 2.0 binary from BoneDry")
    asset = json.loads(clips[20:20 + size])
    binary = clips[20 + size:]
    clip, = asset.pop("animations")
    for channel in clip["channels"]:
        target = channel["target"]
        sampler = clip["samplers"][channel["sampler"]]
        accessor = asset["accessors"][sampler["output"]]
        view = asset["bufferViews"][accessor["bufferView"]]
        width = {"translation": 3, "rotation": 4, "scale": 3}[target["path"]]
        if accessor["componentType"] != 5126 or frame >= accessor["count"]:
            raise ValueError("Unexpected BoneDry sample layout")
        stride = view.get("byteStride", width * 4)
        offset = 8 + view.get("byteOffset", 0) + accessor.get("byteOffset", 0) + stride * frame
        values = struct.unpack_from(f"<{width}f", binary, offset)
        asset["nodes"][target["node"]][target["path"]] = values
    encoded = json.dumps(asset, separators=(",", ":")).encode()
    encoded += b" " * (-len(encoded) % 4)
    header = struct.pack("<4sIII4s", b"glTF", 2, 20 + len(encoded) + len(binary),
                         len(encoded), b"JSON")
    return header + encoded + binary


def run_render(workspace, output):
    jolteon = workspace / ".cache" / "forma" / "jolteon-build" / "release" / "jolteon"

    clips = (output / "glance.glb").read_bytes()
    shot = (SOURCE / "shot.jolt").read_text()
    before = "\n".join(line for line in shot.splitlines() if not line.startswith("ghost_"))

    def render_pose(frame, reveal, destination):
        (output / "pose.glb").write_bytes(packed_pose(clips, frame))
        (output / "active.jolt").write_text(shot if reveal else before, encoding="utf-8")
        result = subprocess.run([jolteon, "eval", "active.jolt", "--backend", "cpu",
                                 "--out", destination], cwd=output, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stderr or result.stdout)

    render_pose(0, False, "before.png")
    for frame in range(1, 31):
        render_pose(frame, False, f"turn-{frame:02}.png")
    render_pose(30, True, "reveal.png")

    frames = (["before.png"] * 24 + [f"turn-{frame:02}.png" for frame in range(1, 31)] +
              ["turn-30.png"] * 12 + ["reveal.png"] * 54)
    for index, frame in enumerate(frames):
        shutil.copyfile(output / frame, output / f"frame-{index:03}.png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS),
                    "-i", "frame-%03d.png", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", "setup-proof.mp4"], cwd=output, check=True)


if __name__ == "__main__":
    workspace = SOURCE.parents[2]
    run_render(workspace, workspace / ".cache" / "empty-seat" / "forma")
