"""Matched-scale measurements. A stronger edge is not proof of artistic quality."""
import numpy as np
from PIL import Image, ImageChops
from tools import local_cut
from tools.cine_composite import reader


def measure(image):
    # Full-resolution horizontal and vertical luma changes sampled across the frame.
    luma = np.asarray(image.convert("L"),dtype=np.int16)
    dx = np.diff(luma[::3],axis=1)
    dy = np.diff(luma[:,::3],axis=0)
    energy = (np.square(dx,dtype=np.float32).mean()+np.square(dy,dtype=np.float32).mean())/2
    return float(np.sqrt(energy)),float(((luma<=1)|(luma>=254)).mean())


def protect(base, proposed, entry, ordinal=0):
    width,height = base.size
    small = max(32,width//8),max(32,height//8)
    a,b = base.resize(small),proposed.resize(small)
    drift = np.asarray(ImageChops.difference(a,b)).mean()
    before,clip = measure(base)
    after,end = measure(proposed)
    if drift>12 or end-clip>.04 or after<.65*before:
        entry.setdefault("first_revert",ordinal)
        entry["reverted"] = entry.get("reverted",0)+1
        return base
    if drift>6 or end-clip>.015 or after>2.8*max(2,before):
        entry["attenuated"] = entry.get("attenuated",0)+1
        return Image.blend(base,proposed,.45)
    return proposed


def inspect(original, movie, rows, size, target, detail, events):
    count = rows[-1]["end"]
    w,h = detail["content_size"]
    x,y = (target[0]-w)//2,(target[1]-h)//2
    with reader(original,tuple(size),count) as source, reader(movie,target,count) as finished:
        from tools.face_fidelity import Encoded
        for ordinal,(entry,row) in enumerate(zip(detail["shots"],rows,strict=True),1):
            face = Encoded(entry,events,movie,ordinal)
            scores = []
            last = None
            peak = 0.
            def flag(name, index):
                item = events.setdefault(name+"_"+entry["id"],dict(first_frame=index,count=0))
                item["count"] += 1
            for i in range(row["start"],row["end"]):
                native = source().convert("RGB")
                before = native.resize((w,h),Image.Resampling.LANCZOS)
                after = finished().crop((x,y,x+w,y+h))
                face.check(i,native,after)
                b,c = measure(before)
                a,d = measure(after)
                scores.append((b,a))
                if b>2 and a<.70*b:
                    flag("detail_loss",i)
                if d-c>.03:
                    flag("clipping",i)
                if a>max(10,b*3):
                    flag("excess_edges",i)
                if last:
                    jitter = abs((a-b)-(last[1]-last[0]))
                    peak = max(peak,jitter)
                    if jitter>max(3,b*.75):
                        flag("detail_flicker",i)
                last = b,a
            face.save()
            entry["edges"] = dict(lanczos=round(float(np.mean(scores,axis=0)[0]),3),
                                  encoded=round(float(np.mean(scores,axis=0)[1]),3),
                                  peak_change=round(peak,3))
            if entry.get("reverted"):
                events["unsafe_detail_reverted_"+entry["id"]] = dict(
                    first_frame=row["start"]+entry["first_revert"],count=entry["reverted"])
            if entry.get("lost_regions",0) and not entry["detail_frames"]:
                flag("untracked_detail",row["start"])
            if entry.get("reference",{}).get("matched") is False:
                flag("unmatched_reference",row["start"])
    if detail["degraded"]:
        events["enhancement_unavailable"] = dict(first_frame=0,count=1)


def comparison(original,movie,path,target,frames):
    # Keep the entire composition visible on each side with the same display scale.
    w,h = target
    panel = f"scale={w//2}:{h//2}:flags=lanczos:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w//2}:{h//2}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    local_cut.run("ffmpeg","-nostdin","-i",original,"-i",movie,
                  "-filter_complex",f"[0:v]{panel}[a];[1:v]{panel}[b];[a][b]hstack[v]",
                  "-map","[v]","-map","1:a:0?","-c:a","copy","-c:v","libx264","-crf","14",
                  "-pix_fmt","yuv420p","-movflags","+faststart",path)
    local_cut.verify(path,24,frames)
