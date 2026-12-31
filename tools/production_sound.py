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


def measure(movie, rows):
    """Meter the encoded program and each retained shot at 48 kHz."""
    import json
    import math
    import subprocess

    import numpy as np
    from tools import local_cut
    from tools.director import check
    from tools.studio_runtime import find_tool

    stream = json.loads(local_cut.run("ffprobe", "-select_streams","a:0","-show_entries",
                        "stream=start_time,duration", "-of","json",movie))["streams"][0]
    command = [find_tool("ffmpeg"),"-nostdin","-v","error","-xerror","-i",str(movie),
               "-map","0:a:0","-ar","48000","-ac","2","-f","f32le","-"]
    levels = []
    def db(value):
        return round(20*math.log10(max(1e-6,value)),2)
    energy = samples = peak = 0
    with subprocess.Popen(command,stdout=subprocess.PIPE) as proc:
        try:
            for row in rows:
                total = count = 0
                for frame in range(row["start"], row["end"]):
                    block = np.frombuffer(proc.stdout.read(16000),dtype="<f4")
                    check(np.isfinite(block).all(),"Invalid audio samples")
                    if block.size:
                        peak = max(peak,float(np.abs(block).max()))
                        total += float(np.dot(block,block))
                        count += block.size
                levels.append(dict(id=row["id"],rms_dbfs=db(math.sqrt(total/max(1,count)))))
                energy += total
                samples += count
            while proc.stdout.read(65536):
                pass
            check(proc.wait()==0, "Audio decode failed")
        finally:
            if proc.poll() is None:
                proc.kill()
    return dict(peak_dbfs=db(peak),rms_dbfs=db(math.sqrt(energy/max(1,samples))),
                start=float(stream.get("start_time",0)), duration=float(stream["duration"]),
                samples_per_channel=samples//2, shots=levels)


def normalize(movie,rows,stage,report):
    from tools import local_cut
    before = report["before"] = measure(movie,rows)
    # Apply a single gain to preserve intentional differences between shots.
    # Do not turn digital silence or a quantization floor into loud noise.
    if before["rms_dbfs"] < -75:
        report["gain_db"] = 0
        return movie
    gain = round(min(30, -21-before["rms_dbfs"], -2.5-before["peak_dbfs"]),2)
    report["gain_db"] = gain
    path = stage/"master.wav"
    samples = rows[-1]["end"]*2000
    local_cut.run("ffmpeg","-nostdin","-i",movie,"-map","0:a:0","-af",
                  f"aresample=48000,volume={gain}dB,apad=whole_len={samples},atrim=end_sample={samples}",
                  "-ac","2","-c:a","pcm_s24le",path)
    return path


def review(movie,rows,audio,events,report):
    if not audio:
        events["missing_audio"] = dict(first_frame=0,count=1)
        return
    result = report["after"] = measure(movie,rows)
    if abs(result["start"])>1/24 or abs(rows[-1]["end"]*2000-result["samples_per_channel"])>2000:
        events["audio_sync"] = dict(first_frame=0,count=1)
    if result["peak_dbfs"]>=-.1:
        events["audio_peak"] = dict(first_frame=0,count=1)
    for row,level in zip(rows,result["shots"],strict=True):
        if level["rms_dbfs"] < -38:
            events["quiet_audio_"+row["id"]] = dict(first_frame=row["start"],count=1)


def sync_steps(root, model_path, *, folder=None):
    """Only automatic footsteps can move. Authored scores never go through here."""
    from tools import video_assembly, video_batch, video_mix, production_motion, pose_capture
    from tools.cine_composite import reader

    rows = video_assembly.inputs((root/"takes").resolve())
    folder = (folder or root/"audio").absolute()
    score = video_mix.inspect(folder,rows)
    tracks = video_batch.read(root/"auto-audio.json")["tracks"]
    timing = {}
    with pose_capture.detector(model_path) as detector:
        for row in rows:
            steps = [stem for track,stem in zip(tracks,score["stems"],strict=True)
                     if track["shot"]==row["id"] and track["effect"]=="footstep"]
            if not steps:
                continue
            count = row["end"]-row["start"]
            size = (512,320) if row["size"][0]>=row["size"][1] else (320,512)
            with reader(root/"takes"/row["video"],size,count,row["trim_start"]) as read:
                poses = [production_motion.landmarks(read(),detector) for _ in range(count)]
            evidence = production_motion.contact_check(poses,[None]*count)
            hits = evidence.get("contacts",[])
            reliable = evidence["untracked"] <= .2*count and len(hits)==len(steps) and all(
                b-a>=5 for a,b in zip(hits,hits[1:]))
            if reliable:
                for stem, at in zip(steps,hits,strict=True):
                    stem.update(start=row["start"]+at,frames=min(stem["frames"],count-at))
            timing[row["id"]] = dict(method="heel_estimate" if reliable else "planned",
                                     frames=[s["start"]-row["start"] for s in steps])
    video_batch.write(folder/"score.json",score)
    video_batch.write(folder/"contacts.json",timing)
