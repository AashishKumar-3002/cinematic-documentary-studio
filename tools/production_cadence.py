"""Detect a consistent 2/3-frame hold rhythm, then interpolate within one cut."""
import subprocess

import numpy as np

from tools import local_cut, video_continuity
from tools.director import check


def pattern(deltas):
    # Compare phase medians so rain, grain and cloth can move over a held pose.
    values = np.asarray(deltas)
    if len(values)<15 or max(values)>40:
        return None
    for period in (2,3):
        scores = [float(np.median(values[i::period])) for i in range(period)]
        high = int(np.argmax(scores))
        strong = values[high::period]
        weak = values[np.arange(len(values))%period != high]
        if (scores[high] >= 1.5 and scores[high] > 2.5*max(.1,float(np.median(weak)))
                and np.percentile(strong,20) > 1.6*np.percentile(weak,80)):
            return dict(period=period, offset=(high+1)%period, phase_deltas=scores)
    return None


def scan(movie, rows):
    results = []
    with video_continuity.decode(movie) as stream:
        frames = video_continuity.frames(stream)
        for row in rows:
            prev = None
            deltas = []
            for i in range(row["start"],row["end"]):
                frame = next(frames,None)
                check(frame is not None,"Missing cadence frame")
                if prev is not None:
                    deltas.append(float(np.abs(frame-prev).mean()))
                prev = frame
            results.append(pattern(deltas))
        check(next(frames,None) is None,"Unexpected cadence frame")
    return results


def repair(movie, info, stage, report, mode):
    replacements = {}
    report["cadence"] = []
    rows = info["shots"]
    for index,(row, rhythm) in enumerate(zip(rows,scan(movie,rows),strict=True),1):
        entry = dict(shot=row["id"], detected=rhythm, interpolated=False)
        report["cadence"].append(entry)
        if not rhythm or mode=="preserve":
            continue
        period, offset = rhythm["period"], rhythm["offset"]
        count = row["end"]-row["start"]-offset
        if min(info["size"]) < 64:
            entry["reason"] = "Small input"
            continue
        # Reset timestamps after selection. Pad the tail for the filter's lookahead.
        # Keep all frames before the first selected pose, including opening art.
        path = stage/f"repair-{index}.mkv"
        filters = [f"trim=start_frame={row['start']+offset}:end_frame={row['end']}",
                   f"select=not(mod(n\\,{period}))",f"setpts=N*{period}/(24*TB)",
                   f"fps={24//period}", "tpad=stop_mode=clone:stop=4",
                   "minterpolate=fps=24:mi_mode=mci:mc_mode=aobmc:vsbmc=1",
                   f"trim=end_frame={count}"]
        try:
            local_cut.run("ffmpeg","-nostdin","-i",movie,"-an","-vf",",".join(filters),
                          "-c:v","ffv1","-threads","2",path)
            local_cut.verify(path,24,count)
        except (ValueError,subprocess.SubprocessError) as exc:
            entry["reason"] = str(exc)[-300:]
            continue
        replacements[index] = (path,offset)
        entry["interpolated"] = True
    return replacements
