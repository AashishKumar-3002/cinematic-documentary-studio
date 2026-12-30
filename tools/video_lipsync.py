"""Make a separate lip-sync review copy of a directed 24 fps export."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from tools import local_cut, neural_voice, video_batch as batch, video_mix, video_speech
from tools.director import check
from tools.studio_runtime import find_tool
from tools.video_characters import digest
from tools.video_registry import linked


def schedule(spec, lines, folder, audio, model):
    check(isinstance(spec,list) and spec,"Supply at least one dialogue track")
    tracks = []
    seen = set()
    for row in spec:
        check(isinstance(row,dict) and set(row) <= {"line","keys","atlas"}, "Unknown track field")
        n = row.get("line")
        check(type(n) is int and 0 < n <= len(lines) and n not in seen,"Unknown or duplicate line")
        seen.add(n)
        line = lines[n-1]
        check(line["lead"] is True,"Only the visible lead can be synchronized")
        keys = row.get("keys")
        check(isinstance(keys,list) and keys,"Expected mouth or face keyframes")
        prev = -1
        for key in keys:
            check(isinstance(key,list) and len(key)==5 and type(key[0]) is int and
                  prev < key[0] < len(line["shapes"]), "Use increasing line-relative frames")
            prev,l,t,r,b = key
            check(all(type(x) in (int,float) for x in key[1:]) and
                  0 <= l < r <= 1 and 0 <= t < b <= 1 and min(r-l,b-t)>=.01,"Invalid normalized box")
        check(keys[0][0] == 0,"Start each track at frame zero")
        track = dict(line=n,keys=keys,start=line["start"],shapes=line["shapes"])
        if "atlas" in row:
            path = video_speech.asset(folder,row["atlas"],{".json"})
            atlas = batch.read(path)
            check(isinstance(atlas,dict) and set(line["shapes"]) <= atlas.keys(),"Missing mouth artwork")
            track["atlas"] = {k:str(video_speech.asset(path.parent,atlas[k],{".png"}))
                              for k in set(line["shapes"])}
        else:
            check(model and model.is_file() and model.suffix.lower()==".onnx",
                  "Provide an authorized local --model or an atlas")
            track["wav"] = str(local_cut.inside(audio,line["file"]))
        tracks.append(track)
    return tracks


def inputs(root, config, model):
    edit, audio = root/"edit", root/"audio"
    master = edit/"master.mp4"
    timeline = batch.read(edit/"timeline.json")
    check(timeline["frames"] == timeline["shots"][-1]["end"] and timeline["fps"] == 24 and digest(master)==timeline["sha256"],"Changed master or wrong fps")
    local_cut.verify(master,24,timeline["frames"],sound=True)
    info = json.loads(local_cut.run("ffprobe","-select_streams","v:0","-show_entries","stream=width,height","-of","json",master))
    video = info["streams"][0]
    check(timeline["size"] == [video["width"],video["height"]],"Master size changed")
    score = video_mix.inspect(audio,timeline["shots"])
    check(batch.fingerprint(score) == batch.read(edit/"mix.json")["score"],"Score differs from the exported mix")
    spec = json.loads(config.read_text(encoding="utf-8-sig"))
    tracks = schedule(spec,score["lines"],config.parent,audio,model)
    assets = {Path(v) for t in tracks for v in t.get("atlas",{}).values()}
    if model:
        assets.add(model)
    job = dict(size=timeline["size"],frames=timeline["frames"],source=str(master),tracks=tracks,
               model=str(model) if model else None,ffmpeg=str(find_tool("ffmpeg")))
    evidence = dict(master=timeline["sha256"],score=batch.fingerprint(score),
                    tracks=batch.fingerprint(tracks),files={str(p):digest(p) for p in assets})
    return job,evidence


def preview(root,config,out,model=None):
    check(not out.exists() and not linked(out),"Use a fresh preview folder")
    job,receipt = inputs(root.resolve(),config.resolve(),model.resolve() if model else None)
    python = neural_voice.runtime() if model else Path(sys.executable)
    check(python.is_file(),"Install the isolated voice runtime first")
    out.parent.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp)/"candidate"
        stage.mkdir()
        subprocess.run([python,Path(__file__).with_name("lip_worker.py").resolve()],
                        input=json.dumps(job).encode(),check=True,cwd=stage)
        movie = stage/"preview.mp4"
        local_cut.verify(movie,24,job["frames"],sound=True)
        def packets(path):
            return local_cut.run("ffmpeg","-v","error","-i",path,"-map","0:a:0",
                                 "-c","copy","-f","hash","-hash","SHA256","-")
        check(packets(movie)==packets(job["source"]),"Audio packets changed during sync")
        check(inputs(root.resolve(),config.resolve(),model.resolve() if model else None)==(job,receipt),
              "Inputs changed during sync")
        batch.write(stage/"review.json",dict(status="needs_review",inputs=receipt,
                     sha256=digest(movie),lines=[t["line"] for t in job["tracks"]]))
        check(not out.exists() and not linked(out),"Preview folder appeared during render")
        stage.rename(out)
    print(out/"preview.mp4")
    return 0


def main(argv):
    parser = argparse.ArgumentParser(prog="video.py lipsync")
    parser.add_argument("production",type=Path)
    parser.add_argument("--tracks",type=Path,required=True)
    parser.add_argument("--model",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    args = parser.parse_args(argv)
    try:
        return preview(args.production,args.tracks,args.out,args.model)
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
        print("Lip preview stopped:",exc,file=sys.stderr)
        return 1
