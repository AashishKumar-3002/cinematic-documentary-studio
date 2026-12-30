"""Compile 24 fps recipes and finish approved studio edits without re-timing them."""
import argparse
from contextlib import closing, nullcontext
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from PIL import Image
from tools import local_cut, video_mix, cine_review
from tools.cine_camera import MOVES
from tools.cine_composite import composite,reader,source,SIZE,SETS
from tools.cine_effects import KINDS
from tools.cine_grade import grade,LOOKS
from tools.cine_light import RIGS
from tools.director import check
from tools.studio_runtime import find_tool
from tools.video_characters import digest, linked

PACE = {"action":36,"detail":48,"reveal":72,"reflect":96,"establish":120}


def bounded(value,lo,hi,integer=False):
    check(type(value) in ((int,) if integer else (int,float)) and lo<=value<=hi,
          f"Expected {'integer ' if integer else ''}from {lo} to {hi}, got {value!r}")
    return value


def validate(s,root):
    check(type(s.get("moving",True)) is bool,"moving must be a boolean")
    check("macro" not in s or (s.get("set")=="watch" and type(s["macro"]) is bool),
          "Use a boolean macro option on a watch shot")
    check(s.get("set") in SETS or ("set" not in s and s.get("layers")),"Choose a set or supply layers")
    check(s.get("light","sunset") in RIGS and s.get("camera","locked") in MOVES,"Unknown camera or light")
    if "camera" in s:
        check(s.get("set")=="harbour" and not s["camera"].startswith("pan"),"Use a targeted harbour move")
    if "light" in s:
        check(s.get("set")=="harbour","Light rigs apply to harbour geometry")
    if "mm" in s:
        check(s.get("set") in ("harbour","watch"),"Lens requires a perspective set")
    bounded(s.get("mm",35),15,120)
    bounded(s.get("offset",0),0,10000000,True)
    bounded(s.get("seed",0),0,2**32-1,True)
    check(s.get("look","neutral") in LOOKS,"Unknown grade")
    bounded(s.get("exposure",0),-3,3)
    bounded(s.get("bloom",0),0,1)
    for p in s.get("effects",[]):
        check(p["kind"] in KINDS,"Unknown effect")
        bounded(p.get("amount",1),0,5)
        bounded(p.get("wind",0),-3000,3000)
        x,y = p.get("origin",[.5,.8])
        bounded(x,0,1)
        bounded(y,0,1)
    for layer in s.get("layers",[]):
        asset = source(root,layer["src"])
        image = asset.suffix.lower() in (".png",".jpg",".jpeg",".webp")
        check(image or asset.suffix.lower() in (".mp4",".mov",".mkv",".webm",".avi"),
              "Expected an image or rendered video plate")
        check(not image or not layer.get("trim"),"Trim applies only to video")
        a = bounded(layer.get("start",0),0,s["frames"]-1,True)
        bounded(layer.get("end",s["frames"]),a+1,s["frames"],True)
        bounded(layer.get("opacity",1),0,1)
        bounded(layer.get("trim",0),0,10000000,True)
        x,y,w,h = layer.get("box",[0,0,1,1])
        bounded(x,0,1)
        bounded(y,0,1)
        bounded(w,2/SIZE[0],1-x+1e-8)
        bounded(h,2/SIZE[1],1-y+1e-8)


def compile_edit(data,root):
    check(data.get("version")==1 and data.get("shots"),"Supply a version 1 recipe with shots")
    check(data.get("foley") in (None,"rain","click","train"),"Unknown foley")
    rows = []
    start = 0
    for item in data["shots"]:
        beat = item.get("beat","reveal")
        check(beat in PACE,"Unknown beat")
        n = bounded(item.get("frames",PACE[beat]),2,10000000,True)
        transition = item.get("transition","auto")
        if transition=="auto":
            transition = "dissolve" if rows and beat=="reflect" else "cut"
        check(transition in ("cut","dissolve") and (rows or transition=="cut"),"Invalid incoming transition")
        overlap = min(12,n//3,rows[-1]["frames"]//3) if transition=="dissolve" else 0
        check(transition=="cut" or overlap,"Dissolve needs at least three frames per shot")
        start -= overlap
        s = dict(item,beat=beat,frames=n,start=start,end=start+n,transition=transition,overlap=overlap)
        validate(s,root)
        rows.append(s)
        start += n
    return rows


def cut(root,rows):
    tail = []
    for index,row in enumerate(rows):
        keep = rows[index+1]["overlap"] if index+1<len(rows) else 0
        pending = []
        with closing(composite(root,row)) as images:
            for i,im in enumerate(images):
                im = grade(im,row)
                if i<len(tail):
                    im = Image.blend(tail[i],im,(i+1)/(len(tail)+1))
                if i>=row["frames"]-keep:
                    pending.append(im)
                else:
                    yield im
        tail = pending


def existing(root):
    data = json.loads(source(root,"timeline.json").read_text(encoding="utf8"))
    movie = source(root,"master.mp4")
    check(data["format"]=="studio-master-v1" and data["fps"]==24 and digest(movie)==data["sha256"],
          "Expected an unchanged 24 fps studio master")
    end = 0
    for row in data["shots"]:
        check(row["start"]==end and type(row["end"]) is int and row["end"]>end,
              "Non-contiguous studio timeline")
        end = row["end"]
    check(end and end==data["frames"],"Timeline does not cover the master")
    streams = json.loads(local_cut.run("ffprobe","-show_streams","-of","json",movie))["streams"]
    video = next(s for s in streams if s["codec_type"]=="video")
    check(data["size"]==[video["width"],video["height"]],"Timeline size differs from master")
    check((data["audio"]!="silent")==any(s["codec_type"]=="audio" for s in streams),
          "Timeline audio differs from master")
    local_cut.verify(movie,24,data["frames"],sound=data["audio"]!="silent")
    return movie,data


def master_frames(movie,info,overlays=None,repairs=None):
    size = tuple(info["size"])
    with reader(movie,size,info["frames"]) as read:
        for index,row in enumerate(info["shots"],1):
            plate = (overlays or {}).get(index)
            count = row["end"]-row["start"]
            clip = reader(plate,size,count) if plate else nullcontext()
            path, offset = (repairs or {}).get(index,(None,0))
            alternate = reader(path,size,count-offset) if path else nullcontext()
            with clip as overlay, alternate as repaired:
                for frame_index in range(count):
                    image = read()
                    if repaired and frame_index >= offset:
                        image = repaired()
                    frame = image.convert("RGB")
                    if overlay:
                        top = overlay()
                        alpha = top.getchannel("A")
                        check(alpha.getextrema()[0]<255,"An opaque overlay would hide the reviewed shot")
                        frame.paste(top,((size[0]-top.width)//2,(size[1]-top.height)//2),alpha)
                    yield frame


def polish(size,scale,restore):
    filters = []
    if restore:
        # Gentle temporal and spatial denoise before resampling.
        filters.append("hqdn3d=1.3:1.0:1.8:1.4")
    if scale==2:
        filters.append("scale=iw*2:ih*2:flags=lanczos")
    if restore:
        filters.append("unsharp=5:5:0.38:5:5:0")
    return tuple(x*scale for x in size),filters


def encode(images,movie,size,audio,copy_audio,settings,filters,*,crf=16):
    w,h = size
    cmd = [find_tool("ffmpeg"),"-v","error","-nostdin","-f","rawvideo","-s",f"{w}x{h}",
           "-pix_fmt","rgb24","-r","24","-i","pipe:0"]
    if audio:
        cmd.extend(["-i",str(audio),"-map","0:v:0","-map","1:a:0","-c:a","copy" if copy_audio else "aac"])
    if filters:
        cmd.extend(["-vf",",".join(filters)])
    cmd.extend(["-c:v","libx264","-crf",str(crf),"-pix_fmt","yuv420p","-movflags","+faststart",str(movie)])
    with closing(images),subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
        for image in images:
            try:
                proc.stdin.write(grade(image,settings).tobytes())
            except BrokenPipeError as exc:
                raise ValueError("Video encoder stopped before the last frame") from exc
    check(proc.returncode==0,"Cinema encode failed")


def export(args,*,overlays=None):
    out = args.out.absolute()
    check(not out.exists() and not linked(out),"Choose a new output folder")
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        stage = Path(temp)
        result = stage/"result"
        result.mkdir()
        audio = None
        if args.edit:
            root = args.edit
            original,info = existing(root)
            rows,size = info["shots"],tuple(info["size"])
            overlay_hashes = {i:digest(path) for i,path in (overlays or {}).items()}
            motion = {}
            repairs = None
            if getattr(args,"quality",None)=="production":
                from tools import production_cadence
                repairs = production_cadence.repair(original,info,stage,motion,args.cadence)
            images = master_frames(original,info,overlays,repairs)
            if info["audio"]!="silent":
                audio = original
            if (root/"captions.srt").exists():
                shutil.copyfile(source(root,"captions.srt"),result/"captions.srt")
            origin = dict(master_sha256=info["sha256"])
            if overlays:
                origin["overlay_sha256"] = overlay_hashes
        else:
            root = args.recipe.parent
            data = json.loads(args.recipe.read_text(encoding="utf-8-sig"))
            rows,size = compile_edit(data,root),SIZE
            images = cut(root,rows)
            origin = dict(recipe_sha256=digest(args.recipe),foley=data.get("foley"))
            if data.get("foley"):
                audio = stage/"effects.wav"
                video_mix.effect(data["foley"],rows[-1]["end"],audio,71)
        settings = dict(look=args.look,exposure=args.exposure,bloom=args.bloom)
        bounded(args.exposure,-3,3)
        bounded(args.bloom,0,1)
        movie = result/"master.mp4"
        output_size,filters = polish(size,args.scale,args.restore)
        production_mode = getattr(args, "quality", None) == "production"
        render_size = size
        scaling = "lanczos" if args.scale == 2 else "native"
        if production_mode:
            from tools import production, fidelity
            output_size,_ = production.geometry(size)
            detail = dict(degraded=False)
            render_size = output_size
            filters = ["hqdn3d=1.3:1.0:1.8:1.4"] if args.restore else []
            images = fidelity.stream(images,rows,size,output_size,args,stage,detail)
        sound = {}
        if production_mode or getattr(args,"auto_sound",False):
            from tools import production_sound
            if audio:
                audio = production_sound.normalize(audio,rows,stage,sound)
        encode(images,movie,render_size,audio,bool(args.edit and audio == original),settings,filters,crf=14 if production_mode else 16)
        if args.edit:
            check(digest(original)==info["sha256"],"Master changed during export")
            check(all(digest(overlays[i])==sha for i,sha in overlay_hashes.items()),
                  "Overlay changed during export")
        report = cine_review.inspect(movie,rows,output_size,bool(audio))
        if production_mode:
            scaling = detail["scaling"]
            report["fidelity"] = detail
            from tools import fidelity_review
            fidelity_review.inspect(original,movie,rows,size,output_size,detail,report["events"])
            if args.compare:
                fidelity_review.comparison(original,movie,result/"compare.mp4",output_size,rows[-1]["end"])
                report["comparison"] = "compare.mp4"
            from tools import production_motion
            report["size"] = output_size
            production_motion.review(movie,rows,args,report)
            report.update(motion)
            for row,entry in zip(rows,motion["cadence"],strict=True):
                if entry["detected"] and args.cadence == "auto" and not entry["interpolated"]:
                    report["events"]["cadence_"+row["id"]] = dict(first_frame=row["start"],count=1)
        if production_mode or getattr(args,"auto_sound",False):
            production_sound.review(movie,rows,audio,report["events"],sound)
            report["sound"] = sound
        report["status"] = "needs_review" if report["events"] else "technical_pass"
        report.update(size=output_size,source_size=size,scaling=scaling,filters=filters,origin=origin,shots=rows,grade=settings,sha256=digest(movie))
        (result/"cinema.json").write_text(json.dumps(report,indent=2),encoding="utf8")
        (result/"review.html").write_text(cine_review.page(report),encoding="utf8")
        check(not out.exists() and not linked(out),"Output appeared during export")
        result.rename(out)
    print(out/"master.mp4")
    print(report["status"],out/"review.html")
    return 2 if report["events"] else 0


def main(argv):
    p = argparse.ArgumentParser(prog="video.py cinema",description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("recipe",type=Path,nargs="?")
    src.add_argument("--edit",type=Path,help="Folder with a studio master and timeline")
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--scale",type=int,choices=(1,2),default=1,help="Lanczos output scale")
    p.add_argument("--restore",action="store_true",help="Denoise and gently sharpen luma")
    p.add_argument("--look",choices=list(LOOKS),default="neutral")
    p.add_argument("--exposure",type=float,default=0)
    p.add_argument("--bloom",type=float,default=0)
    try:
        return export(p.parse_args(argv))
    except (KeyError,TypeError,ValueError,OSError,AttributeError,StopIteration,subprocess.SubprocessError) as exc:
        p.exit(1,f"Cinema export failed. {exc}\n")
