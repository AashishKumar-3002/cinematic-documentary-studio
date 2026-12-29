"""Exact frame handoffs between adjacent, reviewed shots."""
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import local_cut, video_characters as assets
from tools.video_registry import linked


def boundary(path, sha, index, root, review_only):
    """Select the decoded ordinal, independent of keyframe location or seek rounding."""
    from tools.video_batch import directory, read, write
    if assets.digest(path) != sha:
        raise ValueError("Source changed before frame handoff")
    folder = directory(root / ".handoffs") / f"{sha}-{index}"
    image, receipt = folder / "reference.png", folder / "frame.json"
    if any(linked(p) for p in (folder, image, receipt)):
        raise ValueError("Linked frame handoff")
    if not folder.exists():
        if review_only:
            raise ValueError("Missing cached handoff. Re-run the original sequence.")
        with TemporaryDirectory(dir=folder.parent) as tmp:
            stage = Path(tmp) / "result"
            stage.mkdir()
            png = stage / image.name
            local_cut.run("ffmpeg", "-nostdin", "-protocol_whitelist", "file", "-i", path,
                          "-map", "0:v:0", "-vf", f"select=eq(n\\,{index})", "-frames:v", "1", png)
            if not png.is_file() or assets.digest(path) != sha:
                raise ValueError("Missing frame or changed source during handoff")
            write(stage / receipt.name, dict(source=sha, frame=index, sha256=assets.digest(png)))
            stage.rename(folder)
    if read(receipt) != dict(source=sha, frame=index, sha256=assets.digest(image)):
        raise ValueError("Cached handoff changed. Use a new output directory.")
    return image


def inspect_clip(path, count):
    import json
    if path.suffix.lower() not in (".mp4", ".mov", ".mkv"):
        raise ValueError("Use a local MP4, MOV or MKV clip")
    local_cut.verify(path, 24, count)
    raw = local_cut.run("ffprobe", "-select_streams", "v:0", "-show_streams", "-of", "json", path)
    stream = json.loads(raw)["streams"][0]
    if (stream["avg_frame_rate"] != "24/1" or stream.get("sample_aspect_ratio", "1:1") not in ("1:1", "N/A")
            or any(meta.get("rotation") for meta in stream.get("side_data_list", []))):
        raise ValueError("Normalize footage to upright square pixels at 24 fps")
    size = [stream["width"], stream["height"]]
    if min(size) < 32 or any(n % 2 for n in size):
        raise ValueError("Use even dimensions of at least 32 pixels")
    return size


def snapshot(source, sha, cache, review_only):
    """Keep immutable reviewed media in the sequence, including its original audio."""
    from tools.video_batch import directory
    import shutil
    trial = directory(cache / "footage")
    copy = trial / ("clip" + source.suffix.lower())
    if linked(copy):
        raise ValueError("Linked footage copy")
    if not copy.exists() and not review_only:
        with TemporaryDirectory(dir=trial) as tmp:
            staged = Path(tmp) / copy.name
            shutil.copyfile(source, staged)
            if assets.digest(staged) != sha:
                raise ValueError("Clip changed during import")
            staged.rename(copy)
    if not copy.is_file() or assets.digest(copy) != sha:
        raise ValueError("Missing or changed footage copy. Use a new output directory.")
    return copy
