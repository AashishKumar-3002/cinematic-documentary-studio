"""Check the actual encoded stream. Small luma proxies measure signal, not intent."""
import html
import json
import subprocess

import numpy as np
from tools import local_cut
from tools.director import check
from tools.studio_runtime import find_tool, frame_passthrough


def inspect(movie,rows,size,sound):
    count = rows[-1]["end"]
    report = local_cut.verify(movie,24,count,sound=sound)
    streams = json.loads(local_cut.run("ffprobe","-show_streams","-of","json",movie))["streams"]
    video = next(s for s in streams if s["codec_type"]=="video")
    check((video["width"],video["height"])==size,"Unexpected output resolution")
    check(any(s["codec_type"]=="audio" for s in streams)==sound,"Unexpected audio layout")
    events = {}
    def flag(kind,i):
        issue = events.setdefault(kind,dict(first_frame=i,count=0))
        issue["count"] += 1

    boundaries = {s["start"]:s for s in rows}
    previous = None
    moving = False
    longest = still = 0
    max_jump = 0.
    tool = find_tool("ffmpeg")
    cmd = [tool,"-v","error","-xerror","-nostdin","-i",str(movie),"-map","0:v:0",
           "-vf","scale=96:54:flags=area,format=gray",*frame_passthrough(tool),"-f","rawvideo","-"]
    with subprocess.Popen(cmd,stdout=subprocess.PIPE) as proc:
        try:
            for i in range(count):
                chunk = proc.stdout.read(96*54)
                check(len(chunk)==96*54,"Incomplete review decode")
                gray = np.frombuffer(chunk,dtype=np.uint8).astype(np.float32)
                if i in boundaries:
                    row = boundaries[i]
                    previous = None
                    still = 0
                    moving = row.get("moving",bool(row.get("set")))
                if gray.max()<=8:
                    flag("black",i)
                if gray.min()>=248:
                    flag("white",i)
                if previous is not None:
                    jump = abs(float(gray.mean()-previous.mean()))
                    max_jump = max(jump,max_jump)
                    if jump>=50:
                        flag("brightness_jump",i)
                    still = still+1 if np.abs(gray-previous).mean()<.04 else 0
                    longest = max(longest,still)
                    if moving and still>=min(12,row["end"]-row["start"]-1):
                        flag("possible_freeze",i)
                previous = gray
            check(not proc.stdout.read(1) and proc.wait()==0,"Review frame count mismatch")
        finally:
            if proc.poll() is None:
                proc.kill()
    report.update(events=events,max_luma_jump=round(max_jump,3),longest_still_pairs=longest,
                  audio=sound,status="needs_review" if events else "technical_pass",
                  creative_review="pending")
    return report


def page(report):
    issues = "".join(f'<li>{html.escape(name)} at frame {e["first_frame"]} ({e["count"]} flags)</li>'
                     for name,e in report["events"].items())
    details = ""
    if "sound" in report:
        meter = report["sound"].get("after",{})
        details = f"<p>Sound {meter.get('rms_dbfs','missing')} dBFS RMS · peak {meter.get('peak_dbfs','—')} dBFS</p>"
    if "fidelity" in report:
        detail = report["fidelity"]
        details += f"<p>Restoration {html.escape(detail['scaling'])} · {report['source_size']} to {report['size']}</p>"
        if detail["degraded"]:
            details += "<strong>Degraded output. AI restoration unavailable.</strong>"
        if report.get("comparison"):
            details += '<p><a href="compare.mp4">Compare original (left) and finished (right)</a></p>'
        details += "<p>Edge strength at delivery scale · Lanczos / encoded</p><ul>" + "".join(
            f"<li>{html.escape(s['id'])} · {s['edges']['lanczos']} / {s['edges']['encoded']}</li>"
            for s in detail["shots"]) + "</ul>"
        for shot in detail["shots"]:
            faces = shot.get("face_review")
            if faces is None:
                continue
            details += f'<h3>{html.escape(shot["id"])} · Face detail</h3>'
            details += f'<p>Opening detection · {html.escape(faces["method"])}</p>'
            for warning in faces.get("warnings",[]):
                details += f'<strong>{html.escape(warning)}</strong>'
            for row in faces.get("faces",[]):
                details += (f'<p>Face {row["label"]} · {row["pixels"]} native pixels on short side · '
                            f'{row["tracked"]} tracked · {row["lost"]} lost · {row.get("neural_frames",0)} regional SR · {row["restored"]} reference refinements</p>')
                if row.get("comparison"):
                    details += (f'<img src="{html.escape(row["comparison"])}" alt="Opening, source and encoded face">'
                                f'<p>Opening / source / encoded · largest measured encoding change, frame {row["encoded_frame"]}</p>')
            details += "<p>Inspect expressions, occlusion and alignment. These checks cannot confirm identity.</p>"
    if report.get("performance"):
        details += "<p>Feet and camera</p><ul>" + "".join(
            f"<li>{html.escape(r['id'])} · {html.escape(r['camera'])} · feet {r.get('feet',{}).get('status','n/a')}</li>"
            for r in report["performance"]) + "</ul>"
        details += f"<p>Interpolated shots {sum(r['interpolated'] for r in report['cadence'])}</p>"
    return f"""<!doctype html><meta charset="utf-8"><title>Cinema review</title>
<style>body{{font:18px system-ui;background:#111923;color:#eee;max-width:960px;margin:5vh auto}}
video{{width:100%}} a{{color:#96d6df}}</style>
<h1>{report['status'].replace('_',' ').title()} · {report['frames']} frames at 24 fps</h1>
<video controls src="master.mp4"></video><ul>{issues}</ul>{details}
<p>Review framing, anatomy, physical motion, continuity, sound and intent before approval.</p>
<a href="cinema.json">Measurements and shot timing</a>"""
