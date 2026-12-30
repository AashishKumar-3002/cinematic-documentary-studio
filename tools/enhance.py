"""Finish a local 24 fps clip or hybrid project without running a generator."""
import argparse
import http.client
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from tools import cine_edit, cine_review, fidelity, fidelity_review, local_cut, production, video_batch
from tools import production_sound, video_scene
from tools.director import check
from tools.video_characters import digest
from tools.video_registry import linked


def inputs(args):
    source = args.source.resolve()
    args.references = {}
    if source.is_dir():
        edit = source/"edit" if (source/"edit").is_dir() else source
        movie,info = cine_edit.existing(edit)
        if edit!=source and (source/"storyboard.json").is_file():
            board = video_batch.read(source/"storyboard.json")
            args.style = args.style or board["style"]
            for n,shot in enumerate(board["shots"],1):
                if shot.get("image"):
                    args.references[n] = local_cut.inside(source,shot["image"])
    else:
        movie = source
        info = None
    if args.reference:
        args.references[1] = args.reference.resolve()
    check(movie.is_file(),"Missing input video")
    streams = json.loads(local_cut.run("ffprobe","-count_frames","-show_streams","-of","json",movie))["streams"]
    video = next((s for s in streams if s["codec_type"]=="video"),{})
    count = int(video.get("nb_read_frames",0))
    check(count>0,"Missing video frames")
    size = video_scene.inspect_clip(movie,count)
    if not info:
        info = dict(frames=count,size=size,shots=[dict(id="shot-001",start=0,end=count)],sha256=digest(movie))
    sound = next((s for s in streams if s["codec_type"]=="audio"),None)
    return movie, info, sound


def process(args):
    out = args.out.absolute()
    check(not out.exists() and not linked(out),"Choose a fresh output folder")
    movie,info,sound = inputs(args)
    rows,size = info["shots"],tuple(info["size"])
    fidelity.boxes(args.detail_box,len(rows))
    fidelity.resolve(args,args.style or "general")
    target,_ = production.geometry(size)
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as folder:
        stage = Path(folder)
        result = stage/"result"
        result.mkdir()
        final = result/"master.mp4"
        detail = dict(degraded=False)
        images = fidelity.stream(cine_edit.master_frames(movie,info),rows,size,target,args,stage,detail)
        copy = bool(sound and sound["codec_name"]=="aac")
        settings = dict(look="neutral",exposure=0,bloom=0)
        cine_edit.encode(images,final,target,movie if sound else None,copy,settings,[],crf=14)
        report = cine_review.inspect(final,rows,target,bool(sound))
        report.update(fidelity=detail,source_size=size,size=target,scaling=detail["scaling"],
                      source_sha256=info["sha256"],sha256=digest(final),shots=rows,
                      audio_mode="copy" if copy else "aac" if sound else "silent")
        fidelity_review.inspect(movie,final,rows,size,target,detail,report["events"])
        if sound:
            production_sound.review(final,rows,True,report["events"],report.setdefault("sound",{}))
        if args.compare:
            fidelity_review.comparison(movie,final,result/"compare.mp4",target,info["frames"])
            report["comparison"] = "compare.mp4"
        report["status"] = "needs_review" if report["events"] else "technical_pass"
        video_batch.write(result/"cinema.json",report)
        (result/"review.html").write_text(cine_review.page(report),encoding="utf8")
        check(digest(movie)==info["sha256"],"Input changed while restoring")
        check(not out.exists() and not linked(out),"Output appeared during processing")
        result.rename(out)
    print(report["status"],detail["scaling"],size,"->",target,out/"master.mp4")
    if report["events"]:
        print("Inspect",", ".join(report["events"]),out/"review.html")
    return 2 if report["events"] else 0


def main(argv):
    parser = argparse.ArgumentParser(prog="video.py enhance",description=__doc__)
    parser.add_argument("source",type=Path,nargs="?",help="Hybrid folder, edit folder or 24 fps video")
    parser.add_argument("--out",type=Path)
    parser.add_argument("--style",choices=("anime","illustration","general","documentary","cinematic","commercial"))
    parser.add_argument("--reference",type=Path)
    parser.add_argument("--pose-model",type=Path)
    parser.add_argument("--upscaler",choices=("neural","lanczos"),default="neural")
    fidelity.flags(parser)
    args = parser.parse_args(argv)
    args.sr = None
    try:
        if not args.source:
            check(args.install and args.style and args.upscaler=="neural","Specify a source or --install --style STYLE")
            fidelity.resolve(args,args.style)
            engine = fidelity.models.Restorer(args.style,args.enhancer,args.enhance_device)
            print("Ready",engine.device,fidelity.models.destination(args.style))
            return 0
        check(args.out,"Supply --out with a new directory")
        return process(args)
    except (ValueError,TypeError,ImportError,RuntimeError,OSError,KeyError,subprocess.SubprocessError,http.client.HTTPException) as exc:
        print("Enhancement stopped.",exc,file=sys.stderr)
        return 1
