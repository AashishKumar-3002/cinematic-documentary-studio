"""Compile shot-local audio cues to an editable, self-contained performance at 24 fps."""
import json
import wave

from tools import local_cut, story_plan, video_batch as batch, video_characters as assets, video_speech as speech
from tools.director import check
from tools.video_speech import FPS, number


def fields(item, names):
    check(isinstance(item, dict) and not item.keys() - set(names.split()), f"Use only these fields {names}")


def index(value):
    check(type(value) is int and value >= 0, "Expected a nonnegative frame number")
    return value


def timing(rows):
    return [{k: r[k] for k in ("id","start","end")} for r in rows]


def timestamp(frame):
    seconds, ms = divmod(round(frame*1000/FPS), 1000)
    minutes, sec = divmod(seconds, 60)
    hours, minute = divmod(minutes, 60)
    return f"{hours:02}:{minute:02}:{sec:02},{ms:03}"


def captions(lines):
    return "".join(f"{i}\n{timestamp(line['start'])} --> {timestamp(line['end'])}\n"
                   f"{line['speaker']}: {' '.join(line['text'].split())}\n\n"
                   for i, line in enumerate(lines, 1))


def stem(path, bus, start, frames, db, loop=False):
    return dict(file=path.name, sha256=assets.digest(path), bus=bus, start=start, frames=frames,
                db=number(db, -60, 6), loop=loop)


def dialogue(spec, root, folder, board, fixed):
    voices = spec.get("voices", {})
    check(isinstance(voices, dict), "Map each speaker to local voice settings")
    for name, voice in voices.items():
        assets.identifier(name)
        fields(voice, "engine name pitch speed speaker language")
    lead = spec.get("lead", next(iter(voices), None))
    check(lead is None or lead in voices, "Unknown lead speaker")
    sync = spec.get("sync", "auto")
    check(sync in ("auto","rhubarb","estimated","phonemes"), "Invalid mouth cue mode")
    rows = {r["id"]:r for r in board["shots"]}
    lines = spec.get("lines", [])
    check(isinstance(lines, list), "Use an array of lines")
    from tools import neural_voice
    speakers = {assets.identifier(v.get("speaker")) for v in lines if isinstance(v,dict) and "recording" not in v}
    check(speakers <= voices.keys(), "Unknown speaker or shot")
    voices, pins = neural_voice.cast(voices,spec,speakers)
    if pins:
        batch.write(folder/"cast.json",dict(lead=lead,voices=voices,voice_lock={**spec.get("voice_lock",{}), **pins}))
    for i, line in enumerate(lines):
        fields(line, "shot speaker text at emotion recording cues db delivery")
        speaker = assets.identifier(line.get("speaker"))
        check(speaker in voices and line.get("shot") in rows, "Unknown speaker or shot")
        if "delivery" in line:
            check(voices[speaker].get("engine") == "qwen" and "recording" not in line and
                  isinstance(line["delivery"],str) and line["delivery"].strip(),
                  "Custom delivery instructions require Qwen CustomVoice")
        row = rows[line["shot"]]
        on_screen = speaker == lead
        if on_screen and "world" in row:
            check(speaker in row["world"]["visible"], f"{speaker} must be visible for lip sync")
        cues = row.setdefault("dialogue", [])
        previous = cues[-1]["end"] if cues else 0
        at = index(line.get("at", previous + 3))
        check(at >= previous, f"Overlapping dialogue in {row['id']}")
        path = folder/f"line-{i+1:03}.wav"
        engine, method, shapes = speech.prepare(root, voices[speaker], line, path, sync)
        end = at + len(shapes)
        if end > row["end"] - row["start"] and (fixed or "clip" in row):
            raise ValueError(f"Dialogue needs {end} retained frames in {row['id']}. Shorten it or extend the shot.")
        if not fixed and "clip" not in row:
            # Leave breathing room. Continuations lose their shared first frame in the edit.
            needed = end + 3 + int(row["follow"])
            row["frames"] = max(row["frames"], 1 + 8*((needed+6)//8))
        cues.append(dict(speaker=speaker, text=line["text"], emotion=line.get("emotion","neutral"),
                         start=at, end=end, lead=on_screen, engine=engine, sync=method,
                         shapes=shapes, file=path.name, db=number(line.get("db",0),-30,6)))
    story_plan.timing(board)
    stems, result = [], []
    for row in board["shots"]:
        for line in row.get("dialogue", []):
            line["start"] += row["start"]
            line["end"] += row["start"]
            stems.append(stem(folder/line["file"], "dialogue", line["start"],
                              line["end"]-line["start"], line["db"]))
            result.append(dict(line, shot=row["id"]))
    return result, stems


def narration(board, texts, voice_name):
    """Only the requested text goes to speech. An offscreen voice has no lead actor."""
    voice = {"name":voice_name} if voice_name else {}
    lines = [dict(shot=row["id"],speaker="narrator",text=text)
             for row,text in zip(board["shots"],texts,strict=True) if text!="-"]
    return dict(version=1,lead=None,voices={"narrator":voice},lines=lines,source_db=-8,sync="estimated")


def prepare(path, folder, board, *, fixed=False, auto_effects=False):
    from tools import video_mix
    spec = json.loads(path.read_text(encoding="utf-8-sig"))
    fields(spec,"version voices lead sync lines tracks source_db duck_db cast voice_lock")
    if "cast" in spec:
        check("voices" not in spec and "voice_lock" not in spec,"Choose a cast file or inline voices")
        cast = batch.read(speech.asset(path.resolve().parent,spec["cast"],{".json"}))
        fields(cast,"voices voice_lock lead")
        spec = {**cast,**spec}
    check(type(spec.get("version")) is int and spec["version"] == 1, "Expected audio version 1")
    folder.mkdir()
    root = path.resolve().parent
    lines, stems = dialogue(spec, root, folder, board, fixed)
    rows = {r["id"]:r for r in board["shots"]}
    if auto_effects:
        # A spoken line can lengthen a generated shot. Place effects on the final timeline.
        from tools import production_sound
        spec["tracks"] = production_sound.direction(board)["tracks"]
        batch.write(path,spec)
    tracks = spec.get("tracks", [])
    check(isinstance(tracks,list), "Use an array of audio tracks")
    for i, track in enumerate(tracks):
        fields(track, "bus shot at frames file effect db loop")
        bus = track.get("bus")
        check(bus in ("music","ambience","effect"), "Choose a music, ambience or effect bus")
        row = rows[track["shot"]] if "shot" in track else dict(start=0,end=board["frames"])
        start = row["start"] + index(track.get("at",0))
        frames = index(track.get("frames", row["end"] - start))
        check(start < row["end"] and frames and start+frames <= board["frames"], "Track outside edit")
        loop = track.get("loop",False)
        check(type(loop) is bool and len(track.keys() & {"file","effect"}) == 1, "Choose a file or effect")
        target = folder/f"track-{i+1:03}.wav"
        if "file" in track:
            sound = speech.asset(root, track["file"])
            local_cut.run("ffmpeg", "-nostdin", "-protocol_whitelist", "file", "-i", sound,
                          "-map", "0:a:0", "-ar", str(speech.RATE), "-ac", "2", "-c:a", "pcm_s16le",
                          "-t", str(frames/FPS), target)
            with wave.open(str(target), "rb") as reader:
                check(any(any(chunk) for chunk in iter(lambda: reader.readframes(8192), b"")),
                      "Empty or silent audio track")
        else:
            check(bus != "music" and not loop, "Provide local music files. Effects have a fixed duration.")
            video_mix.effect(track["effect"], frames, target, seed=i)
        stems.append(stem(target, bus, start, frames, track.get("db",-12 if bus=="effect" else -20), loop))
    check(stems, "Include at least one line or track")
    source = spec.get("source_db", None if lines else 0)
    score = dict(version=1, timing=timing(board["shots"]), lines=lines, stems=stems,
                 source_db=None if source is None else number(source,-60,6),
                 duck_db=number(spec.get("duck_db",-10),-40,0))
    batch.write(folder/"score.json", score)
    if lines:
        (folder/"captions.srt").write_text(captions(lines), encoding="utf8")
    return score


def direct_motion(board, plan):
    for row, shot in zip(board["shots"], plan["shots"], strict=True):
        if "clip" in shot:
            continue
        for line in row.get("dialogue", []):
            if line["lead"]:
                start = (line["start"] - row["start"] + int(row["follow"]))/FPS
                stop = start + len(line["shapes"])/FPS
                cue = (f"From {start:.2f} to {stop:.2f} seconds, {line['speaker']} says "
                       f"“{line['text']}” with a {line['emotion']} expression and natural mouth motion.")
                shot["motion"] = (shot.get("motion","") + " " + cue).strip()
