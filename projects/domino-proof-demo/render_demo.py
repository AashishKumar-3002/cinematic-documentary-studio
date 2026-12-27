"""Render an original vertical puzzle workprint with local narration and sound."""
from difflib import SequenceMatcher
from functools import lru_cache
import json
import math
from pathlib import Path
import re
import subprocess

from faster_whisper import WhisperModel
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import soundfile as sf

PROJECT = Path(__file__).resolve().parent
ROOT = PROJECT.parents[1]
OUT = PROJECT / "out"
FPS = 30
W, H = 720, 1280
PAPER, MINT, GOLD, INK = "#f8e9ce", "#92e2d2", "#ffae74", "#122327"


def tokens(text):
    return re.findall(r"[a-z]+(?:'[a-z]+)?", text.lower())


def normalize(text):
    aliases = {"62": "sixty two", "31": "thirty one", "30": "thirty", "32": "thirty two", "2": "two"}
    return tokens(re.sub(r"\b(?:62|31|30|32|2)\b", lambda m: aliases[m[0]], text))


def align(lines, voice):
    model = WhisperModel("tiny.en", device="cpu", compute_type="int8", local_files_only=True,
                         download_root=str(ROOT / "models/whisper"))
    utterances, _ = model.transcribe(str(voice), word_timestamps=True, beam_size=2)
    heard, times = [], []
    for segment in utterances:
        for word in segment.words:
            parts = normalize(word.word)
            heard.extend(parts)
            times.extend([(word.start, word.end)] * len(parts))
    expected = normalize(" ".join(lines))
    matches = {a + i: times[b + i] for a, b, size in
               SequenceMatcher(None, expected, heard, autojunk=False).get_matching_blocks()
               for i in range(size)}
    spans = []
    offset = 0
    for line in lines:
        count = len(normalize(line))
        group = [matches[i] for i in range(offset, offset + count) if i in matches]
        if not group:
            raise ValueError(f"No spoken timing match: {line}")
        spans.append((group[0][0], group[-1][1]))
        offset += count
    return spans, matches, expected


def smooth(value):
    x = max(0., min(1., value))
    return x * x * (3 - 2 * x)


@lru_cache
def font(size, style):
    names = {"mono": "consolab.ttf", "hero": "georgiab.ttf", "body": "segoeuib.ttf"}
    try:
        return ImageFont.truetype(names[style], size)
    except OSError:
        return ImageFont.truetype("DejaVuSans-Bold.ttf", size)


def label(draw, xy, text, size, fill=PAPER, style="body", anchor="mm"):
    draw.text(xy, text, font=font(size, style), fill=fill, anchor=anchor)


CAPTIONS = [
    "Cut two opposite corners\noff a chessboard.",
    "Sixty-two squares left.",
    "Thirty-one dominoes should fit.",
    "Right?",
    "Look at the colors.",
    "Both missing corners are light.",
    "Turn a domino any way you like.",
    "It still covers one light square\nand one dark square.",
    "But this board has thirty light\nsquares and thirty-two dark ones.",
    "Two dark squares will always\nbe left over.",
    "The numbers fit.",
    "The colors don't.",
]


def picture(t, spans, cues, background):
    frame = background.copy()
    d = ImageDraw.Draw(frame)
    label(d, (80, 113), "MATHEMATICAL PUZZLE", 23, MINT, "mono", "lm")
    d.line((80, 140, 640, 140), fill="#48706e", width=2)
    if t >= cues["left over"]:
        title = ("The colors", "give it away.")
    elif t >= cues["one light"]:
        title = ("One of each.",)
    else:
        title = ("Can you cover", "this board?")
    for i, line in enumerate(title):
        label(d, (360, 220 + 67 * i), line, 58, PAPER, "hero")

    x, y, cell = 92, 356, 67
    d.rounded_rectangle((x-16, y-16, x+552, y+552), 16, fill="#213b3d", outline="#557574", width=2)
    cut = smooth((t - cues["opposite corners"]) / .42)
    pair = t >= cues["turn a domino"]
    counts = t >= cues["thirty light"]
    result = t >= cues["left over"]
    for row in range(8):
        for col in range(8):
            bx, by = x + col * cell, y + row * cell
            light = (row + col) % 2 == 0
            missing = (row, col) in {(0, 0), (7, 7)}
            bright = "#e2c8a2" if light else "#547a77"
            if counts and not missing:
                bright = ("#efd8b0" if light else "#42605d")
                if t >= cues["thirty two dark"] and not light:
                    bright = "#67a59d"
            if missing and cut:
                shift = int((col * 2 / 7 - 1) * 28 * cut)
                d.rounded_rectangle((bx+2, by+2, bx+64, by+64), 5, fill="#172e31", outline=GOLD, width=2)
                d.line((bx+17, by+17, bx+50, by+50), fill=GOLD, width=3)
                d.line((bx+50, by+17, bx+17, by+50), fill=GOLD, width=3)
                if cut < .97:
                    px = bx + shift
                    d.rounded_rectangle((px+2, by+2-int(36*cut), px+64, by+64-int(36*cut)), 5, fill=bright)
            else:
                d.rounded_rectangle((bx+2, by+2, bx+64, by+64), 5, fill=bright)
    if pair and not counts:
        vertical = t >= cues["one light"]
        bx, by = x + 3*cell, y + 3*cell
        dx, dy = (cell, 2*cell) if vertical else (2*cell, cell)
        d.rounded_rectangle((bx+3, by+3, bx+dx-3, by+dy-3), 13, outline=GOLD, width=7)
        for i in range(2):
            cx = bx + cell/2 + (0 if vertical else i*cell)
            cy = by + cell/2 + (i*cell if vertical else 0)
            d.ellipse((cx-6, cy-6, cx+6, cy+6), fill=INK if i == 0 else PAPER)
    if counts:
        label(d, (243, 942), "30 LIGHT", 35, PAPER, "mono")
        if t >= cues["thirty two dark"]:
            label(d, (484, 942), "32 DARK", 35, MINT, "mono")
    elif t >= cues["one light"]:
        label(d, (360, 942), "1 LIGHT + 1 DARK", 34, GOLD, "mono")
    elif t >= cues["sixty two"]:
        label(d, (360, 942), "62 SQUARES" if t < cues["thirty one"] else "31 DOMINOES?", 34, MINT, "mono")
    if result:
        label(d, (360, 1000), "2 DARK SQUARES LEFT OVER", 27, GOLD, "mono")
    for i, (start, _) in enumerate(spans):
        stop = spans[i+1][0] if i+1 < len(spans) else float("inf")
        if start <= t < stop:
            d.rounded_rectangle((74, 1050, 646, 1159), 18, fill="#102429", outline="#3a6161", width=2)
            for j, line in enumerate(CAPTIONS[i].splitlines()):
                label(d, (360, 1104 + (j-.5)*36 if "\n" in CAPTIONS[i] else 1104), line, 28)
            break
    return frame


def srt_time(seconds):
    ms = round(seconds * 1000)
    return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"


def main():
    OUT.mkdir(exist_ok=True)
    voice = PROJECT / "audio/voice.wav"
    samples, sr = sf.read(voice)
    spans, matches, words = align(CAPTIONS, voice)
    anchors = ["opposite corners", "sixty two", "thirty one", "turn a domino",
               "one light", "thirty light", "thirty two dark", "left over"]
    cues = {}
    for anchor in anchors:
        parts = tokens(anchor)
        index = next(i for i in range(len(words)) if words[i:i+len(parts)] == parts)
        cues[anchor] = next(matches[j][0] for j in range(index, index+len(parts)) if j in matches)
    duration = len(samples) / sr + 1.1
    print(f"Aligned {len(matches)}/{len(words)} words; {duration:.2f}s", flush=True)
    (PROJECT / "timing.json").write_text(json.dumps({"captions": spans, "anchors": cues}, indent=2))
    audio = np.pad(samples * .84, (0, round(1.1 * sr)))
    for anchor, hz in [("opposite corners", 170), ("turn a domino", 245),
                       ("one light", 330), ("thirty two dark", 210), ("left over", 135)]:
        n = np.arange(int(.20 * sr)) / sr
        k = int(cues[anchor] * sr)
        audio[k:k+len(n)] += .055 * np.sin(2*np.pi*hz*n) * np.exp(-24*n) * np.minimum(n*420, 1)
    mixed = PROJECT / "audio/mix.wav"
    sf.write(mixed, audio, sr)
    bg = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(bg)
    for y in range(H):
        d.line((0, y, W, y), fill=(15 + y//240, 27 + y//100, 31 + y//88))
    for x in range(25, W, 25):
        for y in range(25, H, 25):
            d.point((x, y), fill="#40605f")
    video = OUT / "the-two-missing-squares.mp4"
    ffmpeg = ROOT / "tools/bin/ffmpeg.exe"
    frame_count = math.ceil(duration * FPS)
    with subprocess.Popen([str(ffmpeg), "-hide_banner", "-loglevel", "error", "-y",
                           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-i", str(mixed), "-c:v", "libx264",
                           "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-movflags", "+faststart", str(video)],
                          stdin=subprocess.PIPE) as process:
        for i in range(frame_count):
            process.stdin.write(picture(i / FPS, spans, cues, bg).tobytes())
        process.stdin.close()
        if process.wait():
            raise RuntimeError("Video encode failed")
    for name, time in [("opening", .5), ("reveal", cues["left over"]+.5)]:
        picture(time, spans, cues, bg).resize((360, 640)).save(OUT / f"{name}.jpg", quality=92)
    (OUT / "the-two-missing-squares.srt").write_text("\n".join(
        f"{i+1}\n{srt_time(a)} --> {srt_time(max(a+.2,b))}\n{text}\n"
        for i, ((a,b), text) in enumerate(zip(spans,CAPTIONS))), encoding="utf-8")
    print(video)


if __name__ == "__main__":
    main()
