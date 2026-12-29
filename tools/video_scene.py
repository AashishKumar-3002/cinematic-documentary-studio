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
