"""Bounded frame windows, source-clock timing and conservative media checks."""
import json
from fractions import Fraction
import math
from pathlib import Path
import re
import subprocess
import threading
from contextlib import contextmanager

import numpy as np
from PIL import Image
from tools.studio_runtime import find_tool, frame_passthrough


def run(*args, timeout=600):
    p=subprocess.run([str(x) for x in args],capture_output=True,timeout=timeout)
    if p.returncode:
        raise ValueError(p.stderr.decode(errors="replace")[-1500:] or "Media operation failed")
    return p


def ff(*args, timeout=600):
    local=[]
    for arg in args:
        if arg=="-i":
            local.extend(["-protocol_whitelist","file,pipe"])
        local.append(arg)
    return run(find_tool("ffmpeg"),"-v","error","-nostdin","-threads","2",*local,timeout=timeout)


def probe(path):
    return json.loads(run(find_tool("ffprobe"),"-v","error","-protocol_whitelist","file",
                          "-format_whitelist","mov,matroska,webm","-show_streams","-show_format","-of","json",path,timeout=30).stdout)


def info(path):
    data=probe(path)
    videos=[s for s in data["streams"] if s["codec_type"]=="video" and not s.get("disposition",{}).get("attached_pic")]
    if len(videos)!=1:
        raise ValueError("Choose a file with exactly one main video stream")
    v=videos[0]
    rate=Fraction(v["avg_frame_rate"])
    if not 1<=rate<=120 or not 1<=v["width"]<=8192 or not 1<=v["height"]<=8192:
        raise ValueError("Unsupported source geometry or frame rate")
    if v.get("sample_aspect_ratio","1:1") not in ("1:1","N/A","0:1"):
        raise ValueError("Conform anamorphic footage to square pixels first")
    if any(x.get("rotation",0) for x in v.get("side_data_list",[])) or v.get("tags",{}).get("rotate","0")!="0":
        raise ValueError("Bake display rotation before finishing")
    if v.get("color_transfer") in ("smpte2084","arib-std-b67"):
        raise ValueError("HDR footage needs a separately qualified color-managed workflow")
    # Stream the frame clock rather than treating average frame rate as proof of CFR.
    count=0
    origin=None
    cmd=[find_tool("ffprobe"),"-v","error","-protocol_whitelist","file","-format_whitelist","mov,matroska,webm","-select_streams",str(v["index"]),
         "-show_frames","-show_entries","frame=best_effort_timestamp_time","-of","csv=p=0",str(path)]
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,text=True,stderr=subprocess.DEVNULL) as proc:
        try:
            for line in proc.stdout:
                token=line.strip().split(",")[0]
                if not token:
                    continue
                try:
                    timestamp=float(token)
                except ValueError as exc:
                    raise ValueError("Frame timestamp unavailable; conform to CFR first") from exc
                if not math.isfinite(timestamp):
                    raise ValueError("Invalid frame timestamp")
                if origin is None:
                    origin=timestamp
                if abs(timestamp-origin-float(Fraction(count,1)/rate))>min(.002,.1/float(rate)):
                    raise ValueError("Variable frame rate detected; conform to constant FPS first")
                count+=1
            if proc.wait() or not count:
                raise ValueError("Video timing could not be verified")
        finally:
            if proc.poll() is None:
                proc.kill(); proc.wait()
    if abs(origin)>.002:
        raise ValueError("Nonzero video start timestamp; conform to a zero-based timeline first")
    return dict(size=[v["width"],v["height"]],fps=str(rate),frames=count,index=v["index"],
                duration=float(Fraction(count,1)/rate),
                audio=[dict(index=s["index"],codec=s.get("codec_name"),start=float(s.get("start_time",0)),
                            duration=float(s.get("duration") or data["format"].get("duration",0)))
                       for s in data["streams"] if s["codec_type"]=="audio"],
                other_streams=[s["codec_type"] for s in data["streams"] if s["codec_type"] not in ("audio","video")])


def geometry(size,resolution):
    w,h=size
    if resolution=="source":
        canvas=(w+(w%2),h+(h%2))
    else:
        canvas={"720p":(1280,720),"1080p":(1920,1080),"4k":(3840,2160)}[resolution]
        if h>w:
            canvas=canvas[::-1]
    scale=min(canvas[0]/w,canvas[1]/h)
    content=tuple(max(2,round(x*scale/2)*2) for x in size)
    return canvas,content


# Bump when cut detection/handling changes, to invalidate older interpolation pins.
CUT_POLICY = "scene-v2"
SCENE_THRESHOLD = 0.12


def abrupt_rgb_cuts(path, source):
    """Low-resolution spatial changes isolated from ordinary adjacent motion.

    Decode one thumbnail at a time, with one-pair lookahead: constant memory
    even for long movies. A possible flash is safer to hold than to morph.
    """
    ffmpeg=find_tool("ffmpeg")
    block=96*54*3
    cmd=[ffmpeg,"-v","error","-xerror","-nostdin","-threads","2","-filter_threads","1",
         "-protocol_whitelist","file","-i",str(path),"-map",f"0:{source['index']}",
         "-vf","scale=96:54:flags=area,format=rgb24",*frame_passthrough(ffmpeg),
         "-an","-f","rawvideo","-"]
    found=set()
    previous=None
    before=middle=0.
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as proc:
        timer=threading.Timer(3600,proc.kill)
        timer.daemon=True
        timer.start()
        try:
            for i in range(source["frames"]):
                chunk=proc.stdout.read(block)
                if len(chunk)!=block:
                    raise ValueError("Incomplete cut detection decode")
                frame=np.frombuffer(chunk,dtype=np.uint8).astype(np.int16)
                if previous is not None:
                    delta=float(np.abs(frame-previous).mean())
                    if i>=2 and middle>=14. and middle>=3.2*max(before,delta,2.):
                        found.add(i-1)
                    before,middle=middle,delta
                previous=frame
            if proc.stdout.read(1) or proc.wait():
                raise ValueError("Cut detection frame count mismatch")
            if source["frames"]>=2 and middle>=14. and middle>=3.2*max(before,2.):
                found.add(source["frames"]-1)
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill(); proc.wait()
    return found


def cuts(path,source,options,known=(),evidence=None):
    rate=Fraction(source["fps"])
    explicit=set(options.cuts)
    authoritative=set(known)
    if any(not 0<n<source["frames"] for n in explicit | authoritative):
        raise ValueError("Explicit cut outside source timeline")
    detected=set()
    rgb=set()
    if options.detect_cuts:
        # Prefer a conservative hold over an invented cross-shot morph. The
        # former 0.32 scene threshold missed edits with similar palettes.
        p=run(find_tool("ffmpeg"),"-hide_banner","-nostdin","-threads","2","-protocol_whitelist","file","-i",path,
              "-map",f"0:{source['index']}","-vf",f"scale=160:90,select='gt(scene,{SCENE_THRESHOLD})',showinfo",
              "-an","-f","null","-",timeout=3600)
        detected.update(round(float(t)*float(rate)) for t in re.findall(r"pts_time:([\d.e+-]+)",p.stderr.decode(errors="replace")))
        detected={n for n in detected if 0<n<source["frames"]}
        rgb=abrupt_rgb_cuts(path,source)
    if evidence is not None:
        evidence.update(policy=CUT_POLICY,threshold=SCENE_THRESHOLD,known=sorted(authoritative),
                        explicit=sorted(explicit),detected=sorted(detected),rgb_abrupt=sorted(rgb),auto=options.detect_cuts)
    return sorted(explicit | authoritative | detected | rgb)


def windows(total, boundaries, size, overlap):
    for left,right in zip([0,*boundaries],[*boundaries,total]):
        for start in range(left,right,size):
            end=min(right,start+size)
            yield (start,end,max(left,start-overlap),min(right,end+overlap),right)


def frame_paths(folder):
    return sorted(folder.glob("*.png"))


def extract(path,source,start,end,folder):
    folder.mkdir()
    clock=Fraction(source["fps"])
    # Seek a fraction of a frame before the target to avoid rounding a valid PTS out.
    offset=max(0,float((Fraction(start)-Fraction(1,8))/clock))
    ff("-ss",f"{offset:.9f}","-i",path,"-map",f"0:{source['index']}","-frames:v",end-start,
       *frame_passthrough(find_tool("ffmpeg")),"-start_number","0",folder/"%08d.png")
    paths=frame_paths(folder)
    if len(paths)!=end-start:
        raise ValueError("Window decode changed frame count")
    return paths


def sequence(folder,rate,output,frames):
    ff("-framerate",str(rate),"-start_number","0","-i",folder/"%08d.png",
       "-frames:v",frames,"-c:v","libx264","-crf","12","-pix_fmt","yuv420p",output)


def read(path):
    with Image.open(path) as im:
        return im.convert("RGB")


def fit(im,canvas,content):
    im=im.resize(content,Image.Resampling.LANCZOS)
    if canvas==content:
        return im
    padded=Image.new("RGB",canvas)
    padded.paste(im,((canvas[0]-content[0])//2,(canvas[1]-content[1])//2))
    return padded


def matched(a,b,content,prior=None):
    """Matched-scale structural drift, edge and temporal residual signals."""
    if abs(a.width/a.height-b.width/b.height)>.025*max(1,a.width/a.height):
        raise ValueError("Restoration changed composition aspect ratio")
    size=(min(416,content[0]),max(16,round(min(416,content[0])*content[1]/content[0])))
    x=np.asarray(a.resize(size,Image.Resampling.LANCZOS),dtype=np.float32)
    y=np.asarray(b.resize(size,Image.Resampling.LANCZOS),dtype=np.float32)
    residual=y-x
    drift=float(np.abs(residual).mean())
    def edges(z):
        return float(np.abs(np.diff(z,axis=0)).mean()+np.abs(np.diff(z,axis=1)).mean())
    before,after=edges(x.mean(2)),edges(y.mean(2))
    jitter=float(np.abs(residual-prior).mean()) if prior is not None else 0.
    clips=float(((y<2)|(y>253)).mean()-((x<2)|(x>253)).mean())
    return dict(drift=drift,edge_ratio=after/max(before,.1),jitter=jitter,clipping=clips),residual


def face_evidence(a,b,style):
    """Sample matched face crops; this is a drift check, not identity recognition."""
    from tools.face_sources import detect
    results=[]
    for rect in detect(a,style):
        l,t,r,d=rect
        size=min((r-l)*a.width,(d-t)*a.height)
        def crop(im):
            bounds=tuple(round(x*y) for x,y in zip(rect,(im.width,im.height,im.width,im.height)))
            return np.asarray(im.crop(bounds).resize((48,48),Image.Resampling.LANCZOS),dtype=np.float32)
        results.append(dict(source_px=round(size,2),drift=float(np.abs(crop(a)-crop(b)).mean())))
    return results


def video_hash(path):
    return ff("-i",path,"-map","0:v:0","-c:v","copy","-f","streamhash","-hash","sha256","-").stdout


def audio_hash(path):
    # Hash the compressed packet payloads, not decoded or re-encoded samples.
    result=ff("-i",path,"-map","0:a","-c:a","copy","-f","streamhash","-hash","sha256","-").stdout.decode()
    return [line.partition("=")[2] for line in result.splitlines() if "=" in line]


@contextmanager
def encoder(path,canvas,rate,crf):
    log=path.with_suffix(".log")
    with log.open("wb") as err:
        cmd=[find_tool("ffmpeg"),"-v","error","-nostdin","-f","rawvideo","-pix_fmt","rgb24",
             "-s",f"{canvas[0]}x{canvas[1]}","-framerate",str(rate),"-i","-","-an","-c:v","libx264",
             "-threads","2","-preset","fast","-crf",str(crf),"-pix_fmt","yuv420p","-movflags","+faststart",str(path)]
        with subprocess.Popen(cmd,stdin=subprocess.PIPE,stderr=err) as proc:
            try:
                yield lambda im:proc.stdin.write(im.tobytes())
                proc.stdin.close()
                if proc.wait():
                    raise ValueError("Finish encoder failed")
            finally:
                if proc.poll() is None:
                    proc.kill(); proc.wait()


def mux(video,source,output,meta):
    if not meta["audio"]:
        video.rename(output)
        return "silent"
    # Preserve all compatible original audio tracks, not just the first.
    try:
        ff("-i",video,"-i",source,"-map","0:v:0","-map","1:a","-c","copy","-movflags","+faststart",output)
        if audio_hash(source)!=audio_hash(output):
            raise ValueError("Audio packets changed")
        return "packet-copy"
    except (ValueError,subprocess.SubprocessError):
        output.unlink(missing_ok=True)
        ff("-i",video,"-i",source,"-map","0:v:0","-map","1:a","-c:v","copy","-c:a","aac","-b:a","256k",
           "-movflags","+faststart",output)
        return "aac-transcode"


def verify(output,source,canvas,rate,count,mode):
    result=info(output)
    if result["size"]!=list(canvas) or Fraction(result["fps"])!=rate or result["frames"]!=count:
        raise ValueError("Output geometry, rate or frame count differs from finishing plan")
    if abs(result["duration"]-source["duration"])>1/float(rate)+.002:
        raise ValueError("Finishing changed video playback duration")
    if len(result["audio"])!=len(source["audio"]):
        raise ValueError("Finishing lost audio tracks")
    for old,new in zip(source["audio"],result["audio"]):
        tolerance=.05 if mode=="packet-copy" else .10
        if abs(old["start"]-new["start"])>tolerance or abs(old["duration"]-new["duration"])>tolerance:
            raise ValueError("Audio timeline changed during finishing")
    return result
