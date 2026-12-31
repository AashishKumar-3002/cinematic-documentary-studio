"""Opt-in photographic direction. Keep the script intact and annotate only generated shots."""
import re

LENSES = {"wide":24,"full":35,"medium":50,"medium-close":65,"close":85,"insert":100}


def optics(shot, studio):
    text = shot["action"].casefold()
    mm = re.search(r"\b([1-9]\d{1,2})\s*mm\b", text)
    angle = next((cue for cue in ("overhead","low angle","high angle","eye level")
                  if cue in text.replace("-"," ")), "eye level")
    if angle == "eye level" and re.search(r"\b(aerial|flyover|bird.s.eye)\b",text):
        angle = "high angle"
    focal = int(mm[1]) if mm else LENSES[shot["size"]]
    if not mm and studio in ("ad","marketing") and shot["size"] == "medium":
        focal = 70
    deep = studio in ("documentary","training") or focal < 36 or "deep focus" in text
    focus = "deep focus" if deep else "selective focus on the subject"
    return dict(mm=focal, angle=angle, focus=focus)


def direct(board):
    from tools.cine_light import motivation, RIGS
    previous = None
    key = None
    for row in board["shots"]:
        view = previous.copy() if row["follow"] else optics(row,board["studio"])
        row["optics"] = previous = view
        row["photography"] = f'{view["mm"]} mm equivalent, {view["angle"]}, {view["focus"]}.'
        if not row["follow"]:
            key = motivation(row["action"], board["studio"], key or motivation(board["context"],board["studio"]))
        row["light"] = key
        row["photography"] += " " + RIGS[key][0] + "."
