"""Stream a local stereo mix one video frame at a time, with a peak-safe second pass."""
from contextlib import ExitStack
import math
import wave

import numpy as np

from tools import local_cut, video_batch as batch, video_characters as assets, video_score
from tools.director import check
from tools.video_registry import linked
from tools.video_speech import RATE, STEP, number


def effect(kind, frames, path, seed):
    """A small palette of non-musical foley. No external sample library."""
    check(kind in ("rain", "train", "click", "footstep", "shore", "wind"), "Unknown local effect")
    random = np.random.default_rng(seed)
    with wave.open(str(path), "wb") as wav:
        wav.setparams((2, 2, RATE, 0, "NONE", ""))
        previous = np.zeros((256,2))
        for frame in range(frames):
            noise = random.normal(size=(STEP,2))
            samples = np.arange(STEP)[:,None] + frame*STEP
            t = samples/RATE
            u = samples/(frames*STEP)
            if kind == "rain":
                drops = random.random((STEP,2)) < .00065
                hits = np.stack([np.convolve(d.astype(float), np.exp(-np.arange(120)/24))[:STEP]
                                 for d in drops.T], axis=1)
                sound = noise*(.118 + .42*hits)
            elif kind in ("footstep", "wind", "shore"):
                # Overlap the moving-average windows across video frames.
                joined = np.concatenate([previous, noise])
                previous = joined[-256:]
                sums = joined.cumsum(axis=0)
                def band(width):
                    return (sums[256:] - sums[256-width:-width])/math.sqrt(width)
                if kind == "footstep":
                    # A heel transient, low impact, then a softer scuff at toe roll.
                    thump = np.sin(2*np.pi*(118*t-100*t*t))*np.exp(-32*t)
                    sound = (.44*thump + .2*band(32)*np.exp(-40*t)
                             + .13*noise*np.exp(-150*t) + .06*band(5)*np.exp(-48*abs(t-.115)))
                elif kind == "wind":
                    sound = (.14*band(180)+.04*band(28))*(.7+.3*np.sin(t*3+seed))
                else:
                    swell = (.5+.5*np.sin(t*1.9+seed))**2
                    sound = (.11*band(66)+.055*band(6)+.018*noise)*(.42+.58*swell)
            elif kind == "click":
                sound = noise*(np.exp(-t*95)+.55*np.exp(-abs(t-.046)*170))*.28
            else:
                # Filtered rumble and wheel impacts passing from left to right.
                combined = np.concatenate([previous, noise])
                previous = combined[-256:]
                total = combined.cumsum(axis=0)
                rumble = (total[256:] - total[:-256])/16
                pulse = np.exp(-(t % .21)*48)
                sound = (.16*rumble+(.025+.14*pulse)*noise)*np.sin(np.pi*u)**2
                sound *= np.concatenate([1.2-.9*u,.3+.9*u], axis=1)
            wav.writeframesraw((np.clip(sound,-1,1)*32767).astype("<i2").tobytes())


def gain(db):
    return 10**(number(db,-60,6)/20)


def inspect(folder, rows):
    check(not linked(folder) and not linked(folder/"score.json"), "Linked performance folder or score")
    score = batch.read(folder/"score.json")
    total = rows[-1]["end"]
    check(score["version"] == 1 and score["timing"] == video_score.timing(rows),
          "Audio belongs to a different shot timeline")
    check(isinstance(score["stems"],list) and score["stems"], "Missing audio stems")
    for track in score["stems"]:
        start, count = track["start"], track["frames"]
        check(type(start) is int and type(count) is int and 0 <= start < start+count <= total
              and track["bus"] in ("music","ambience","dialogue","effect")
              and type(track["loop"]) is bool, "Invalid audio cue")
        path = local_cut.inside(folder, track["file"])
        check(path.parent == folder and not linked(path) and assets.digest(path) == track["sha256"],
              "Changed audio stem. Prepare a new score.")
        gain(track["db"])
    speech = [s for s in score["stems"] if s["bus"] == "dialogue"]
    check(len(speech) == len(score["lines"]), "Missing dialogue stem")
    for line, track in zip(score["lines"], speech):
        check(track["file"] == line["file"] and track["start"] == line["start"] and
              track["frames"] == line["end"]-line["start"] == len(line["shapes"]) and not track["loop"],
              "Mismatched dialogue timing")
    return score


def block(reader, loop):
    data = reader.readframes(STEP)
    channels = reader.getnchannels()
    size = STEP*channels*2
    if loop and len(data) < size:
        reader.rewind()
        head = reader.readframes((size-len(data))//(channels*2))
        check(head, "Empty loop")
        if len(data)+len(head) < size:
            need = size-len(data)
            reader.setpos((need//(channels*2)) % reader.getnframes())
            head = (head*(1+need//len(head)))[:need]
        data += head
    return np.frombuffer(data.ljust(size,b"\0"), dtype="<i2").reshape(STEP,channels)/32768.


def play(folder, track):
    voice = track["bus"] == "dialogue"
    with wave.open(str(folder/track["file"]), "rb") as reader:
        check(reader.getframerate() == RATE and reader.getsampwidth() == 2 and
              reader.getnchannels() == (1 if voice else 2) and reader.getnframes(), "Invalid stem format")
        scale = gain(track["db"])
        if voice:
            check((reader.getnframes()+STEP-1)//STEP == track["frames"], "Dialogue duration changed")
            data = np.frombuffer(reader.readframes(reader.getnframes()), dtype="<i2").astype(float)/32768.
            active = data[np.abs(data) > .005]
            check(len(active), "Dialogue is too quiet")
            scale *= min(.14/math.sqrt(np.mean(active**2)), .87/np.max(np.abs(data)))
            reader.rewind()
        length = track["frames"]*STEP
        if not track["loop"]:
            length = min(length, reader.getnframes())
        fade = min(length/2, 120 if voice or track["bus"] == "effect" else 4800)
        for frame in range(track["frames"]):
            audio = block(reader,track["loop"])
            offset = frame*STEP + np.arange(STEP)
            envelope = np.clip(np.minimum(offset, length-1-offset)/fade,0,1)
            yield audio * (scale*envelope[:,None])


def mix(folder, rows, stage, result, source=None):
    folder = folder.absolute()
    score = inspect(folder, rows)
    duck = gain(number(score["duck_db"],-40,0))
    count = rows[-1]["end"]
    pending = {}
    for track in score["stems"]:
        pending.setdefault(track["start"],[]).append(track)
    active = []
    peak, level, ducked = 0., 1., 0
    raw = stage/"bus.f32"
    with ExitStack() as stack:
        src = stack.enter_context(source.open("rb")) if source and score["source_db"] is not None else None
        out = stack.enter_context(raw.open("wb"))
        for frame in range(count):
            for track in pending.get(frame, []):
                reader = play(folder, track)
                stack.callback(reader.close)
                active.append((track, reader))
            bed = np.zeros((STEP,2))
            if src:
                bed += np.frombuffer(src.read(STEP*4),dtype="<i2").reshape(STEP,2)*gain(score["source_db"])/32768
            voice = np.zeros_like(bed)
            for track, reader in active:
                if track["bus"] == "dialogue":
                    voice += next(reader)
                else:
                    bed += next(reader)
                if frame+1 == track["start"]+track["frames"]:
                    reader.close()
            active = [(t,r) for t,r in active if frame+1 < t["start"]+t["frames"]]
            speaking = np.max(np.abs(voice)) > .008
            target = duck if speaking else 1.
            ducked += int(speaking and duck < 1)
            volume = target + (level-target)*np.exp(-np.arange(STEP)/(480 if speaking else 12000))
            level = volume[-1]
            data = voice + bed*volume[:,None]
            peak = max(peak,float(np.abs(data).max()))
            out.write(data.astype("<f4").tobytes())
    check(peak > .0001, "Silent mix")
    scale = min(1., .88/peak)
    path = stage/"directed.pcm"
    with raw.open("rb") as src, path.open("wb") as out:
        while chunk := src.read(1024*1024):
            out.write((np.frombuffer(chunk,dtype="<f4")*(scale*32767)).round().astype("<i2").tobytes())
    raw.unlink()
    check(path.stat().st_size == count*STEP*4, "Mix length mismatch")
    check(inspect(folder, rows) == score, "Score changed while mixing")
    if score["lines"]:
        (result/"captions.srt").write_text(video_score.captions(score["lines"]),encoding="utf8")
    batch.write(result/"mix.json",dict(score=batch.fingerprint(score), samples=count*STEP, rate=RATE,
                peak_before_aac=round(peak*scale,5), master_gain=scale, ducked_frames=ducked,
                source_included=source is not None and score["source_db"] is not None, tracks=score["stems"], lines=score["lines"]))
    return path
