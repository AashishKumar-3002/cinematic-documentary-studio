"""Frame-accurate 24 fps episode assembly with at most two input streams open."""

import json
import re
import subprocess
from contextlib import closing, contextmanager
from pathlib import Path

import numpy as np

from tools import local_cut
from tools.director import check
from tools.studio_runtime import find_tool, frame_passthrough
from tools.video_characters import digest
from tools.video_score import timestamp

SAMPLES = 2000


def timeline(parts):
    cursor = 0
    rows = []
    for i, part in enumerate(parts):
        overlap = part["dissolve"]
        length = part["frames"] - part["trim_in"] - part["trim_out"]
        outgoing = parts[i + 1]["dissolve"] if i + 1 < len(parts) else 0
        check(i or not overlap, "First scene cannot overlap")
        check(
            length > overlap + outgoing,
            "Transitions leave no clean frame in " + part["id"],
        )
        cursor -= overlap
        rows.append(
            dict(part, start=cursor, end=cursor + length - outgoing, moving=True)
        )
        cursor += length
    return rows


@contextmanager
def decode(row, size, audio):
    tool = find_tool("ffmpeg")
    cmd = [
        tool,
        "-v",
        "error",
        "-nostdin",
        "-xerror",
        "-threads",
        "1",
        "-filter_threads",
        "1",
        "-i",
        row["path"],
    ]
    start, stop = row["trim_in"], row["frames"] - row["trim_out"]
    if audio:
        if not row["audio"]:
            yield lambda: bytes(SAMPLES * 8)
            return
        block = SAMPLES * 8
        cmd += [
            "-map",
            "0:a:0",
            "-af",
            (
                f"aresample=48000,apad=whole_len={stop * SAMPLES},"
                f"atrim=start_sample={start * SAMPLES}:end_sample={stop * SAMPLES}"
            ),
            "-ar",
            "48000",
            "-ac",
            "2",
            "-f",
            "f32le",
            "-",
        ]
    else:
        w, h = size
        block = w * h * 3 // 2
        cmd += [
            "-map",
            "0:v:0",
            "-vf",
            (
                f"trim=start_frame={start}:end_frame={stop},"
                f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,"
                f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p"
            ),
            *frame_passthrough(tool),
            "-f",
            "rawvideo",
            "-",
        ]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:

        def take():
            chunk = proc.stdout.read(block)
            check(len(chunk) == block, "Short decode in " + row["id"])
            return chunk

        try:
            yield take
            check(
                not proc.stdout.read(1) and proc.wait() == 0,
                "Decode length mismatch in " + row["id"],
            )
        finally:
            if proc.poll() is None:
                proc.kill()


def blocks(rows, size, audio):
    """A decoder pauses at its outgoing dissolve until the next decoder opens."""
    from contextlib import ExitStack

    previous = None
    with ExitStack() as tail:
        for row in rows:
            with ExitStack() as current:
                take = current.enter_context(decode(row, size, audio))
                count = row["dissolve"]
                for i in range(count):
                    if audio:
                        a, b = (
                            np.frombuffer(x, dtype="<f4").reshape(-1, 2)
                            for x in (previous(), take())
                        )
                        weight = (
                            np.arange(SAMPLES, dtype=np.float32)[:, None]
                            + i * SAMPLES
                            + 0.5
                        ) / (count * SAMPLES)
                        yield (a + (b - a) * weight).astype("<f4").tobytes()
                    else:
                        a, b = (
                            np.frombuffer(x, dtype=np.uint8).astype(np.float32)
                            for x in (previous(), take())
                        )
                        yield (
                            np.rint(a + (b - a) * ((i + 1) / (count + 1)))
                            .astype(np.uint8)
                            .tobytes()
                        )
                tail.close()
                for _ in range(row["start"] + count, row["end"]):
                    yield take()
                previous = take
                tail.enter_context(current.pop_all())


def picture(rows, size, path):
    cmd = [
        find_tool("ffmpeg"),
        "-v",
        "error",
        "-nostdin",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "yuv420p",
        "-s",
        f"{size[0]}x{size[1]}",
        "-r",
        "24",
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "15",
        "-threads",
        "4",
        str(path),
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        try:
            with closing(blocks(rows, size, False)) as stream:
                for frame in stream:
                    proc.stdin.write(frame)
            proc.stdin.close()
            check(proc.wait() == 0, "Episode encoder failed")
        finally:
            if proc.poll() is None:
                proc.kill()


def chapters(rows, path):
    starts = [
        r for i, r in enumerate(rows) if not i or r["chapter"] != rows[i - 1]["chapter"]
    ]
    lines = [";FFMETADATA1"]
    for row, end in zip(
        starts, [s["start"] for s in starts[1:]] + [rows[-1]["end"]], strict=True
    ):
        title = re.sub(
            r"([\\=;#])", r"\\\1", " ".join(row["chapter_title"].splitlines())
        )
        lines.extend(
            [
                "[CHAPTER]",
                "TIMEBASE=1/24",
                f"START={row['start']}",
                f"END={end}",
                f"title={title}",
            ]
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf8")
    return starts


def captions(rows, path):
    cues = []

    def frame(value):
        h, m, s, ms = map(int, re.split("[:,]", value))
        return round(((h * 3600 + m * 60 + s) * 1000 + ms) * 24 / 1000)

    for row in rows:
        if not row["captions"]:
            continue
        srt = Path(row["path"]).with_name("captions.srt")
        check(digest(srt) == row["captions"], "Changed scene captions")
        for part in re.split(r"\n\s*\n", srt.read_text(encoding="utf8").strip()):
            _, times, text = part.split("\n", 2)
            a, b = times.split(" --> ")
            offset = row["start"] - row["trim_in"]
            first = max(row["start"], frame(a) + offset)
            last = min(
                row["start"] + row["frames"] - row["trim_in"] - row["trim_out"],
                frame(b) + offset,
            )
            if first < last:
                cues.append((first, last, text))
    if cues:
        path.write_text(
            "".join(
                f"{i}\n{timestamp(a)} --> {timestamp(b)}\n{text}\n\n"
                for i, (a, b, text) in enumerate(sorted(cues), 1)
            ),
            encoding="utf8",
        )
    return len(cues)


def assemble(rows, bed, stage, final):
    size = tuple(rows[0]["size"])
    video, pcm, meta = stage / "picture.mp4", stage / "mix.f32", stage / "chapters.txt"
    output = final / "master.mp4"
    picture(rows, size, video)
    markers = chapters(rows, meta)
    inputs = ["-nostdin", "-i", video, "-f", "ffmetadata", "-i", meta]
    args = ["-map", "0:v", "-map_chapters", "1", "-c:v", "copy"]
    sound = bool(bed or any(r["audio"] for r in rows))
    if sound:
        with pcm.open("wb") as dest, closing(blocks(rows, size, True)) as stream:
            for frame in stream:
                dest.write(frame)
        check(pcm.stat().st_size == rows[-1]["end"] * SAMPLES * 8, "Bad PCM length")
        audio_input = ["-f", "f32le", "-ar", "48000", "-ac", "2", "-i", pcm]
        if bed:
            check(
                digest(Path(bed["path"])) == bed["sha256"], "Continuous audio changed"
            )
            audio_input += [
                "-stream_loop",
                "-1",
                "-protocol_whitelist",
                "file",
                "-i",
                bed["path"],
            ]
            args += [
                "-filter_complex",
                (
                    f"[3:a:0]aresample=48000,volume={bed['db']}dB[bed];"
                    "[2:a][bed]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.91:level=false:latency=1[mix]"
                ),
                "-map",
                "[mix]",
            ]
        else:
            args += ["-map", "2:a"]
        inputs.extend(audio_input)
        args += ["-c:a", "aac", "-b:a", "192k"]
    local_cut.run("ffmpeg", *inputs, *args, "-movflags", "+faststart", output)
    actual = json.loads(
        local_cut.run("ffprobe", "-show_chapters", "-of", "json", output)
    )["chapters"]
    check(
        len(actual) == len(markers)
        and all(
            abs(float(m["start_time"]) * 24 - r["start"]) < 0.05
            for m, r in zip(actual, markers, strict=True)
        ),
        "Chapter timing mismatch",
    )
    return size, sound, captions(rows, final / "captions.srt")
