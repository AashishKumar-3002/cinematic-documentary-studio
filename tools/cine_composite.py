"""Stream a stack of rendered local plates. No engine code runs from a recipe."""
from contextlib import contextmanager, ExitStack
from pathlib import Path
import subprocess

from PIL import Image
from tools.cine_effects import apply
from tools.director import check
from tools.studio_runtime import find_tool
from tools.video_characters import linked

SETS = ("village","harbour","watch")
SIZE = (1280,720)


def source(root, name):
    p = Path(name)
    check(name and not p.anchor and ".." not in p.parts,"Expected a relative media path")
    target = root/p
    check(target.is_file() and target.resolve().is_relative_to(root.resolve())
          and not any(linked(root/Path(*p.parts[:i+1])) for i in range(len(p.parts))),
          f"Missing or linked media {name}")
    return target


@contextmanager
def reader(path, size, frames, trim=0):
    if path.suffix.lower() in (".png",".jpg",".jpeg",".webp"):
        with Image.open(path) as pic:
            plate = pic.convert("RGBA")
            ratio = min(size[0]/plate.width,size[1]/plate.height)
            plate = plate.resize((max(1,round(plate.width*ratio)),max(1,round(plate.height*ratio))),
                                 Image.Resampling.LANCZOS)
            yield lambda: plate.copy()
        return
    w,h = size
    filters = (f"fps=24,trim=start_frame={trim},scale={w}:{h}:force_original_aspect_ratio=decrease,"
               f"format=rgba,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black@0")
    cmd = [find_tool("ffmpeg"),"-nostdin","-v","error","-xerror","-protocol_whitelist","file,pipe",
           "-i",str(path),"-map","0:v:0","-vf",filters,"-frames:v",str(frames),"-threads","2",
           "-f","rawvideo","-pix_fmt","rgba","pipe:1"]
    with subprocess.Popen(cmd,stdout=subprocess.PIPE) as proc:
        def read():
            raw = proc.stdout.read(w*h*4)
            check(len(raw)==w*h*4,f"Short or unreadable plate {path}")
            return Image.frombytes("RGBA",size,raw)
        try:
            yield read
            check(proc.wait()==0,f"Decode failed for {path}")
        finally:
            if proc.poll() is None:
                proc.kill()


def background(shot,t,u):
    if shot.get("set")=="village":
        from tools.cine_ronin import render
    elif shot.get("set")=="harbour":
        from tools.cine_harbour import render
    elif shot.get("set")=="watch":
        from tools.cine_watch import render
    else:
        return Image.new("RGB",SIZE)
    return render(t,u,shot).resize(SIZE,Image.Resampling.LANCZOS)


def composite(root,shot):
    frames = shot["frames"]
    with ExitStack() as stack:
        plates = []
        for layer in shot.get("layers",[]):
            a,b = layer.get("start",0),layer.get("end",frames)
            x,y,w,h = layer.get("box",[0,0,1,1])
            box = (round(x*SIZE[0]),round(y*SIZE[1]),round(w*SIZE[0]),round(h*SIZE[1]))
            path = source(root,layer["src"])
            read = stack.enter_context(reader(path,box[2:],b-a,layer.get("trim",0)))
            plates.append((a,b,box,layer.get("opacity",1),read))
        for i in range(frames):
            t = (i+shot.get("offset",0))/24
            im = background(shot,t,i/max(1,frames-1))
            for a,b,(x,y,w,h),opacity,read in plates:
                if a<=i<b:
                    pic = read()
                    alpha = pic.getchannel("A").point(lambda v: v*opacity)
                    im.paste(pic,(x+(w-pic.width)//2,y+(h-pic.height)//2),alpha)
            yield apply(im,t,shot.get("effects",[]),shot.get("seed",0))
