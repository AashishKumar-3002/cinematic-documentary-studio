"""Turn authored shots into a contiguous plan on the recorded draft voice."""
import csv
import json
from pathlib import Path
import re

P = Path(__file__).resolve().parent
timing = json.loads((P / "audio/timing.json").read_text(encoding="utf8"))
segments = timing["segments"]
with (P / "shot-plan.tsv").open(encoding="utf8", newline="") as stream:
    plans = list(csv.DictReader(stream, delimiter="\t"))
assert len(plans) == len(segments) == 86

mapping = {
    "opening": ("C001 C002 C009", "A001 A003"),
    "publisher": ("C002 C003 C004", "A003 A004"),
    "economics": ("C005 C006 C007", "A005 A008"),
    "viewer": ("C008 C009", "A001 A006"),
    "ruling": ("C010 C011 C012", "A007"),
    "business": ("C007 C013", "A008"),
    "payoff": ("C001 C009 C014", "A001"),
}
delivery = {
    "opening": "Engaged observer; mild disbelief at the left gate; let the defeat land",
    "publisher": "Precise and curious; emphasize attribution; leave the reduction clear",
    "economics": "Conversational explanation; distinguish each quantity and denominator",
    "viewer": "Reflective; invite recognition; retain conditional language",
    "ruling": "Calm documentary delivery; distinguish advertiser response and decision",
    "business": "Measured; move from acquisition toward remaining costs and outcomes",
    "payoff": "Warm resolution; confident correct choice; quiet final invitation",
}
fields = ["start_seconds","end_seconds","shot_id","spoken_line","voice_direction","claim_ids",
          "asset_ids","picture_or_broll","framing","screen_text","animation","transition","sound",
          "visual_purpose","word_anchor"]
rows, beats, uncertainties = [], [], []
for i, (plan, segment) in enumerate(zip(plans, segments)):
    assert int(plan["line"]) == segment["id"]
    anchor = re.sub(r"[^a-z0-9]", "", plan["anchor"].lower())
    matching = [w for w in segment["words"] if re.sub(r"[^a-z0-9]", "", w["word"].lower()) == anchor]
    assert matching, (segment["id"], anchor)
    word = matching[0]
    claims, assets = mapping[segment["scene"]]
    start = 0 if i == 0 else segment["start"]
    end = segments[i+1]["start"] if i+1 < len(segments) else timing["total_duration"]
    assert end > start
    if word["alignment"] != "recognized":
        uncertainties.append({"line":segment["id"],"anchor":anchor,"time":word["start"]})
    rows.append([round(start,3),round(end,3),"S"+str(segment["id"]).zfill(3),segment["vo"],
                 delivery[segment["scene"]],claims,assets,plan["picture"],
                 "One readable focal area; open to comparison when the explanation needs both",
                 "Labels only for named quantities, source context and necessary qualifiers",
                 plan["action"],"Cut or restrained guided move at this spoken change",
                 plan["sound"],plan["purpose"],anchor+" @ "+str(word["start"])+"s ("+word["alignment"]+")"])
    beats.append([segment["id"],plan["anchor"],claims,assets,plan["action"],plan["sound"],
                  "Original scene or cited asset",segment["start"],segment["end"]])
for name, headers, entries in [
    ("direction.csv",fields,rows),
    ("beats.csv",["beat_id","spoken_anchor","claim_ids","asset_ids","visual_action","sound_role",
                  "source_timecode","actual_start","actual_end"],beats)]:
    with (P / name).open("w",encoding="utf8",newline="") as stream:
        writer=csv.writer(stream)
        writer.writerow(headers)
        writer.writerows(entries)

assert rows[0][0] == 0
assert all(abs(rows[i][1]-rows[i+1][0])<.002 for i in range(len(rows)-1))

def stamp(t):
    ms=round(t*1000)
    return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"

captions=[]
for segment in segments:
    words=segment["words"]
    for offset in range(0,len(words),9):
        group=words[offset:offset+9]
        end=words[offset+9]["start"] if offset+9<len(words) else segment["end"]
        if end<=group[0]["start"]:
            continue
        captions.append((group[0]["start"],end," ".join(w["word"] for w in group)))
(P/"out").mkdir(exist_ok=True)
(P/"out/narration-draft.srt").write_text("\n\n".join(
    f"{i}\n{stamp(start)} --> {stamp(end)}\n{text}"
    for i,(start,end,text) in enumerate(captions,1))+"\n",encoding="utf8")

notes = """# Production treatment

Approved narration remains v2. The draft recording is one continuous take per chapter using the saved Heart voice at speed 0.90. The current track runs {duration:.2f} seconds. Natural chapter pauses are preserved. The 86 direction rows cover the complete timeline without gaps.

## Visual language

Use a dark editorial canvas with Barlow typography. Cyan identifies the original player team, lime the better choice and coral the failed outcome. Source names, dates and qualifiers remain readable. Actual source evidence appears alongside original schematics, with illustrations explicitly labelled.

The first sequence is a playable-looking original runners demonstration. Establish ten runners, explain the two gates, show the wrong branch and fifteen-versus-twenty mismatch, then allow defeat to register. A corrected version returns at the ending under the rule that a team of at least twenty clears the obstacle.

The publisher passage uses original fishing diagrams and an indexed chart. Set the successful-creative baseline to 100 and the reported unsuccessful-creative result to 40. Keep publisher attribution visible and disclose the missing full setup. These figures are relative CPI. The later dollar example has separate fictional-example labelling.

After that, alternate original arithmetic, a citation-led research explanation, the primary regulator record and a conceptual acquisition-to-revenue diagram. A full documentary treatment can use focused source excerpts after reuse review. The current preview uses original shapes and source attribution.

## Timing and sound

Shot changes and meaningful highlights use recognized word timestamps from a local Whisper base transcription. Interpolated words are labelled in audio/timing.json. The anchors listed below require later checking. The current sample uses recognized anchors for its important choices and reported figure.

Voice stays dominant. Game clicks and a short defeat cue make the first wrong choice audible. A quieter transition moves into source analysis. Reserve the evidence accent for the reported figure. Use silence for limitations and reflection.

## Current implementation

scene.py implements the opening and publisher workprint only, through the next chapter boundary. The rest is a complete authored direction plan and recorded draft voice. Exact final word timing, voice performance and source-excerpt choices remain reviewable production inputs.

The rendered sample is for reviewing pace, visual direction, narration and sound together. Its mixed final soundtrack and encoded frames need review before it is presented as a completed segment.

## Interpolated anchors requiring inspection

{anchors}
"""
(P/"production-treatment.md").write_text(notes.format(
    duration=timing["total_duration"],
    anchors="\n".join("- Line "+str(r["line"])+", "+r["anchor"]+" near "+str(r["time"])+" seconds" for r in uncertainties)
            or "None of the selected anchors required interpolation."),encoding="utf8")
print("Direction coverage",len(rows),"shots,",round(timing["total_duration"],2),"seconds.")
print("Interpolated selected anchors",len(uncertainties))
