"""Portrait-safe contact sheets for source review, without editing source frames."""
from pathlib import Path


def contact_sheet(folder: Path, frames: list[dict], destination: Path | None = None) -> Path:
    from PIL import Image, ImageDraw, ImageOps
    if not frames:
        raise ValueError('No sampled frames to review.')
    portrait = False
    for item in frames:
        with Image.open(folder / item['file']) as im:
            portrait |= im.height > im.width
    width, height = (360, 680) if portrait else (640, 390)
    columns = min(3, len(frames))
    sheet = Image.new('RGB', (columns * width, ((len(frames) + columns - 1) // columns) * height), '#101b20')
    draw = ImageDraw.Draw(sheet)
    for i, item in enumerate(frames):
        with Image.open(folder / item['file']) as im:
            thumb = ImageOps.contain(im.convert('RGB'), (width - 12, height - 38))
        x = i % columns * width + (width - thumb.width) // 2
        y = i // columns * height + 28
        sheet.paste(thumb, (x, y))
        draw.text((i % columns * width + 10, i // columns * height + 7), f"{float(item['seconds']):.2f}s", fill='white')
    result = destination or folder / 'contact-sheet.jpg'
    sheet.save(result)
    return result
