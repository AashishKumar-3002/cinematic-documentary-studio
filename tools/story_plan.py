"""Compile chronological source beats to the ordinary v1 sequence format."""
from pathlib import Path
import re

from tools import director, performance, video_direction
from tools.director import check

ROOT = Path(__file__).resolve().parents[1]
GESTURES = ("idle", *performance.GESTURES)
SIZES = ("wide", "full", "medium", "medium-close", "close", "insert")
STYLE = {"ad":"commercial", "marketing":"commercial", "anime":"anime", "animation":"illustration",
         "explainer":"illustration", "documentary":"documentary", "training":"documentary"}


def split_story(text):
    """Keep text and punctuation, with an explicit line mode for scripts and dialogue."""
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    check(lines, "Give the director at least one action.")
    if len(lines) == 1:
        line = lines[0]
        # Don't break an initial, decimal or an abbreviation like Dr. Lin.
        pattern = r'(?<=[.!?।。！？])["”’]?\s+|,\s+(?=then\b)'
        parts, start = [], 0
        for m in re.finditer(pattern, line, re.I):
            end = m.start() + len(m.group().rstrip())
            if re.search(r"\b(?:[A-Z]|Dr|Mr|Mrs|Ms|Prof|Sr|Jr|e\.g|i\.e)\.$", line[:end]):
                continue
            prefix = line[:end]
            if prefix.count('"')%2 or prefix.count('“') > prefix.count('”'):
                continue
            parts.append(line[start:end])
            start = m.end()
        lines = [*parts, line[start:]]
    return lines


def suggest(text, index, total, studio):
    words = text.casefold()
    gesture = "idle"
    for verb in performance.GESTURES:
        stem = verb[:-1] if verb.endswith("e") else verb
        if re.search(r"\b(?:"+verb+r"(?:s|es)?|"+stem+r"(?:ed|ing))\b", words):
            gesture = verb
            break
    if re.search(r"\b(no|not|never|without|doesn't|don't)\b", words):
        gesture = "idle"
    if re.search(r"\b(runs?|walks?|crosses|chases?|sprints?|drives?|races?)\b", words):
        size, camera = "full", "track"
    elif re.search(r"\b(detail|dial|switch|screen|label|button|insert)\b", words):
        size, camera = "insert", "locked"
    elif re.search(r"\b(reali[sz]es?|eyes|whispers?|flinch\w*|notices?|gasps?)\b", words):
        size, camera = "medium-close", "push-in"
    elif index == 0:
        size, camera = ("medium", "push-in") if studio == "ad" else ("wide", "push-in")
    elif index == total-1:
        size, camera = "medium", "pull-back"
    elif gesture in ("duck","dance","stretch","celebrate"):
        size, camera = "full", "locked"
    else:
        size, camera = "medium", "locked"
    for cue, framing in (("close-up","close"),("wide shot","wide"),("full shot","full")):
        if cue in words:
            size = framing
    for move in sorted(video_direction.CAMERAS):
        pattern = r"\bcamera track(?:s|ing)?\b" if move=="track" else r"\b"+move.replace("-", "[- ]")+r"\b"
        if re.search(pattern, words):
            camera = move
            break
    if re.search(r"\b(?:static camera|tripod|locked|fixed camera)\b",words):
        camera = "locked"
    follow = bool(index and re.match(r"^(then|still|continuing|without a cut)\b",words)
                  and not re.search(r"\b(cut|later|elsewhere|close-up|wide shot)\b",words))
    expression = {"flinch":"surprised","think":"worried","celebrate":"happy","listen":"focused",
                  "point":"focused","salute":"happy","guard":"angry"}.get(gesture,"neutral")
    return dict(size=size, camera=camera, gesture=gesture, expression=expression, follow=follow)


def compile_story(text, *, studio=None, style=None, context="", transition="auto", frames=None,
                  seed=42, model=None):
    studios, craft = director.library(ROOT)
    studio = studio or {"anime":"anime","documentary":"documentary","commercial":"ad",
                        "illustration":"animation"}.get(style,"cinema")
    check(studio in studios, "Unknown studio. Run python studio.py bible to list recipes.")
    recipe = studios[studio]
    style = style or STYLE.get(studio,"cinematic")
    check(style in video_direction.styles(), "Unknown video style")
    check(transition in ("auto","cuts","follow"), "Choose auto, cuts or follow")
    check(frames is None or (type(frames) is int and frames >= 9 and frames % 8 == 1),
          "Use 8k+1 frames per shot, minimum 9")
    check(type(seed) is int and 0 <= seed < 2**31, "Use a nonnegative 31-bit seed")
    beats = split_story(text)
    planner = "rules"
    if model:
        from tools.story_model import propose
        choices, planner = propose(beats, recipe, context, model)
    else:
        choices = [suggest(beat,i,len(beats),studio) for i,beat in enumerate(beats)]
    rows = []
    antecedent = ""
    for i,(beat,choice) in enumerate(zip(beats,choices,strict=True)):
        follow = bool(i and (transition == "follow" or (transition == "auto" and choice["follow"])))
        size = rows[-1]["size"] if follow else choice["size"]
        tempo = recipe["defaults"]["tempo"]
        duration = 25 if tempo in ("urgent","brisk") or size == "insert" else 41
        if len(beat.split()) > 14 or tempo in ("slow-burn","lyrical"):
            duration = 49
        acting = "reaction" if size in ("medium-close","close") else (
            "contact" if choice["gesture"] in ("carry","push","offer","clap") else "objective")
        # Keep the user's words intact. Supply a nearby antecedent as context
        # only when the new shot would otherwise start with an isolated pronoun.
        pronoun = re.match(r"^(?:then[,]?\s+)?(?:he|she|it|they|his|her|its|their)\b", beat, re.I)
        previous = antecedent if pronoun and not follow and not context.strip() else ""
        if not pronoun:
            antecedent = beat
        cue = craft["acting"][acting]
        if choice["gesture"] != "idle":
            cue = (f"Play one {choice['gesture']} gesture. Let the shoulders lead and the wrists follow. "
                   f"Settle into a {choice['expression']} expression.")
        rows.append(dict(choice, size=size, follow=follow, id=f"shot-{i+1:03}", action=beat,
                         previous=previous,
                         framing=craft["size"][size], performance=cue,
                         frames=frames or duration, seed=(seed+i) % 2**31))
    board = dict(version=1, studio=studio, style=style, context=context.strip(), planner=planner,
                fps=24, proof=recipe["proof"], tempo=recipe["defaults"]["tempo"], shots=rows)
    timing(board)
    return board


def timing(board):
    cursor = 0
    for row in board["shots"]:
        skip = int(row["follow"])
        row.update(start=cursor, end=cursor+row["frames"]-skip)
        cursor = row["end"]
    board["frames"] = cursor


def sequence(board):
    shots = []
    for row in board["shots"]:
        context = board["context"]
        if row["previous"]:
            context = ("Keep the subject and setting from this earlier beat without repeating the action: "
                       + row["previous"])
        prompt = " ".join(p for p in (context, row["size"].replace("-", " ").capitalize()+" shot.",
                                      row["action"], row.get("photography") if "clip" not in row else "") if p)
        shot = dict(id=row["id"], prompt=prompt, frames=row["frames"], seed=row["seed"],
                    camera=row["camera"], style=board["style"], retries=0)
        if row["follow"]:
            shot["continue_from"] = shots[-1]["id"]
        if "clip" in row:
            shot["clip"] = row["clip"]
        else:
            if "image" in row:
                shot["image"] = row["image"]
            elif not row["follow"]:
                shot["keyframe"] = prompt+" Show the instant just before the main action begins."
            if row["gesture"] != "idle":
                shot["motion"] = row["performance"]
            elif row["size"] in ("close","medium-close") and board["studio"] in ("drama","anime","cinema"):
                shot["motion"] = row["performance"]
            elif row["follow"]:
                shot["motion"] = "Continue the movement from the preceding frame without resetting the pose."
        shots.append(shot)
    return dict(version=1, shots=shots)
