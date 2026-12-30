"""Deterministic local scene cues for the existing voice, ambience and effects mixer."""
import re

from tools.production_motion import contacts


def direction(board):
    tracks = []
    for row in board["shots"]:
        text = row["action"].casefold()
        count = row["end"]-row["start"]
        if re.search(r"\b(silent|silence|soundless)\b",text):
            continue
        for kind,pattern,db in (
            ("rain", r"rain(?:s|y|ing|fall)?|downpour|drizzle", -14),
            ("shore", r"sea|ocean|harbou?r|waves|shore|surf", -14),
            ("wind", r"wind(?:y)?|breeze|gusts?", -19),
            ("train", r"trains?|locomotive", -11),
        ):
            if re.search(r"\b(?:"+pattern+r")\b", text):
                tracks.append(dict(shot=row["id"],bus="ambience",effect=kind,db=db))
        for at in contacts(row):
            tracks.append(dict(shot=row["id"],bus="effect",effect="footstep",at=at,
                               frames=min(7,count-at),db=-5))
    return dict(version=1, source_db=0, tracks=tracks)
