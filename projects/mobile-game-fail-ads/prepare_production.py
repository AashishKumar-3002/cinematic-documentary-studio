"""Generate continuous chapter drafts and align them to the approved narration."""
import argparse
from difflib import SequenceMatcher
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

P = Path(__file__).resolve().parent
ROOT = P.parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from studio_runtime import find_tool

os.environ["HF_HOME"] = str(ROOT / ".cache/huggingface")
os.environ["OMP_NUM_THREADS"] = "4"
os.environ["ORT_NUM_THREADS"] = "4"

MARKERS = ["Take the other gate.", "In twenty twenty-three,", "What does a cheaper install",
           "Now look at the failed puzzle", "Now there's another question",
           "Even from the advertiser's side", "Now come back to our two gates."]
NAMES = ["opening", "publisher", "economics", "viewer", "ruling", "business", "payoff"]


def story():
    text = (P / "narration-v2.txt").read_text(encoding="utf8").strip()
    starts = [text.index(marker) for marker in MARKERS] + [len(text)]
    takes, line_id = [], 1
    for i, name in enumerate(NAMES):
        section = text[starts[i]:starts[i + 1]].strip()
        lines = []
        for sentence in re.split(r"(?<=[.!?])\s+", section):
            lines.append(dict(id=line_id, text=sentence, spoken=sentence))
            line_id += 1
        takes.append(dict(take=name, text=section, lines=lines))
    result = dict(title="Why Mobile Game Ads Lose on Purpose", takes=takes,
                  approved_narration_sha256=hashlib.sha256(text.encode()).hexdigest())
    (P / "script.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    return result


def voice(data):
    import soundfile as sf
    from kokoro_onnx import Kokoro
    tts = Kokoro(str(ROOT / "models/kokoro-v1.0.onnx"), str(ROOT / "models/voices-v1.0.bin"))
    for take in data["takes"]:
        dest = P / "audio/takes" / (take["take"] + ".wav")
        dest.parent.mkdir(parents=True, exist_ok=True)
        text_hash = hashlib.sha256(take["text"].encode()).hexdigest()
        meta = dest.with_suffix(".json")
        if dest.exists() and meta.exists() and json.loads(meta.read_text())["text_sha256"] == text_hash:
            print("Cached " + take["take"], flush=True)
            continue
        samples, rate = tts.create(take["text"], voice="af_heart", lang="en-us", speed=.90,
                                   continuous=True, sentence_pause=.42, clause_pause=.13)
        sf.write(str(dest), samples, rate)
        meta.write_text(json.dumps(dict(voice="af_heart", speed=.90, continuous=True,
                                       text_sha256=text_hash, seconds=len(samples)/rate)), encoding="utf8")
        print(take["take"], round(len(samples)/rate, 2), "seconds", flush=True)


NUMBERS = {"five":"5", "ten":"10", "fifteen":"15", "twenty":"20", "fifty":"50",
           "sixty":"60", "hundred":"100", "one":"1", "two":"2", "three":"3"}


def norm(word):
    token = re.sub(r"[^a-z0-9]", "", word.lower())
    return NUMBERS.get(token, token)


def align(data):
    import numpy as np
    import soundfile as sf
    from faster_whisper import WhisperModel
    model = WhisperModel("base", device="cpu", compute_type="int8", cpu_threads=4,
                         download_root=str(ROOT / "models/whisper"), local_files_only=True)
    cursor = .22
    sample_rate = 24000
    parts = [np.zeros(round(cursor*sample_rate), dtype=np.float32)]
    segments, reports = [], []
    for take in data["takes"]:
        path = P / "audio/takes" / (take["take"] + ".wav")
        audio, rate = sf.read(str(path), dtype="float32")
        assert rate == sample_rate
        rec, _ = model.transcribe(str(path), language="en", word_timestamps=True,
                                  beam_size=5, vad_filter=False)
        words = [dict(word=w.word.strip(), start=w.start, end=w.end)
                 for segment in rec for w in segment.words or []]
        (path.with_suffix(".alignment.json")).write_text(json.dumps(words, indent=2), encoding="utf8")
        original_words = take["text"].split()
        matcher = SequenceMatcher(None, [norm(w) for w in original_words],
                                  [norm(w["word"]) for w in words], autojunk=False)
        matches = {}
        for match in matcher.get_matching_blocks():
            for j in range(match.size):
                matches[match.a + j] = words[match.b + j]
        offset = 0
        chapter_start = cursor
        for line in take["lines"]:
            tokens = line["spoken"].split()
            aligned = []
            for index, token in enumerate(tokens, offset):
                if index in matches:
                    word = matches[index]
                    start, end = word["start"], word["end"]
                    quality = "recognized"
                else:
                    # Interpolate only across the nearest recognized neighbors.
                    left = max((k for k in matches if k < index), default=None)
                    right = min((k for k in matches if k > index), default=None)
                    low = matches[left]["end"] if left is not None else 0
                    high = matches[right]["start"] if right is not None else len(audio)/rate
                    a = left if left is not None else -1
                    b = right if right is not None else len(original_words)
                    step = max(0, high-low)/max(1, b-a-1)
                    start, end = low+step*(index-a-1), low+step*(index-a)
                    quality = "interpolated"
                aligned.append(dict(word=token, start=round(chapter_start+start,3),
                                    end=round(chapter_start+end,3), alignment=quality))
            coverage = sum(w["alignment"]=="recognized" for w in aligned)/len(tokens)
            start = aligned[0]["start"]
            end = max(start+.06, aligned[-1]["end"])
            segments.append(dict(id=line["id"], scene=take["take"], caption=line["text"],
                                 vo=line["spoken"], start=start, end=end, words=aligned,
                                 alignment_coverage=round(coverage,3)))
            if coverage < .85:
                reports.append(dict(id=line["id"], text=line["text"], coverage=round(coverage,3)))
            offset += len(tokens)
        parts.extend([audio, np.zeros(round(.65*rate),dtype=np.float32)])
        cursor += len(audio)/rate + .65
        print("Aligned", take["take"], "through", round(cursor,2), flush=True)
    parts.append(np.zeros(round(1.2*sample_rate),dtype=np.float32))
    joined = np.concatenate(parts)
    sf.write(str(P / "audio/narration-draft.wav"), joined, sample_rate)
    subprocess.run([find_tool("ffmpeg"), "-y", "-v", "error", "-i", str(P / "audio/narration-draft.wav"),
                    "-af", "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000",
                    "-c:a", "aac", "-b:a", "192k", str(P / "audio/narration.m4a")], check=True)
    timing = dict(total_duration=len(joined)/sample_rate, lead_in=.22, tail_out=1.85,
                  voice="af_heart", status="draft-voice-awaiting-user-review",
                  alignment="Whisper base recognized words with flagged interpolation",
                  segments=segments)
    (P / "audio/timing.json").write_text(json.dumps(timing,indent=2),encoding="utf8")
    (P / "audio/alignment-review.json").write_text(json.dumps(reports,indent=2),encoding="utf8")
    print("Draft duration",round(timing["total_duration"],2),"seconds;",len(reports),"lines need alignment inspection")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["voice","align"])
    args = parser.parse_args()
    data = story()
    (voice if args.mode=="voice" else align)(data)
