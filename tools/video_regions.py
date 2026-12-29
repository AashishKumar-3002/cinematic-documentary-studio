"""Optional locked-camera composite. The original inference output stays intact."""
import os
from pathlib import Path
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFilter

from tools import video_reference
from tools.studio_runtime import find_tool, frame_passthrough
from tools.video_characters import box


def validate(regions, direction, explicit_end):
    if not isinstance(regions, list) or len(regions) > 16:
        raise ValueError("Use up to 16 motion regions")
    if regions and (direction.get("camera") != "locked" or explicit_end):
        raise ValueError("Motion regions require a locked camera without a different end image")
    return [box(r) for r in regions]


def matte_for(size, regions):
    """Normalized output coordinates. White retains the fitted reference."""
    width, height = size
    mask = Image.new("L", size, 255)
    draw = ImageDraw.Draw(mask)
    for left, top, right, bottom in regions:
        draw.rectangle((round(left*width), round(top*height),
                        round(right*width)-1, round(bottom*height)-1), fill=0)
    return mask.filter(ImageFilter.GaussianBlur(max(1, min(size)/64)))


def protect_pose(size, regions, fitted, pairs):
    """Do not let a still overlay manufacture a pass on a pose constraint."""
    if not regions or not pairs:
        return
    mask = matte_for(size, regions)
    for pair in pairs:
        a, b = pair["part"], pair["anchor"]
        # Include the sleeve / connecting limb as well as both tracked boxes.
        bounds = [round(op(fitted[a][i], fitted[b][i]) * size[i % 2])
                  for i, op in enumerate((min, min, max, max))]
        if mask.crop(bounds).getextrema()[1] > 2:
            raise ValueError(f"Motion mask freezes part of {a}:{b}. Remove motion_regions "
                             "or keep both regions and the area between them in motion.")


def composite(source, reference, target, size, regions):
    mask = matte_for(size, regions)
    ffmpeg = find_tool("ffmpeg")
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        base, matte = Path(tmp)/"base.png", Path(tmp)/"mask.png"
        video_reference.still(reference, size).save(base)
        mask.convert("RGB").save(matte)
        dest = Path(tmp)/"composite.mp4"
        # RGB planes share a matte. The two still inputs repeat their final
        # frame until the primary stream ends. Keep original audio packets.
        graph = ("[0:v:0]format=gbrp[clip];[1:v]format=gbrp[base];[2:v]format=gbrp[mask];"
                 "[clip][base][mask]maskedmerge,format=yuv420p[out]")
        subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-filter_complex_threads", "1",
                        "-i", str(source.resolve()), "-i", str(base), "-i", str(matte),
                        "-filter_complex", graph, "-map", "[out]", "-map", "0:a?",
                        *frame_passthrough(ffmpeg), "-c:v", "libx264", "-crf", "15",
                        "-c:a", "copy", "-movflags", "+faststart", str(dest)], check=True)
        os.replace(dest, target)
    return target
