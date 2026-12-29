"""Four offline takes, two cuts and one shared pose. Run with a new output folder."""
import argparse
from copy import deepcopy
import math
from pathlib import Path
import subprocess

from PIL import Image

from tools import character_motion, character_study as art, video_assembly, video_batch
from tools.studio_runtime import find_tool

# First and last source frame, inclusive. Only release shares a frame with its predecessor.
SHOTS = [
    ("shore", 0, 35, "The keeper shelters a glowing butterfly by the lake."),
    ("lift", 36, 68, "Closer on the keeper raising one hand."),
    ("release", 68, 100, "The fingers open and the butterfly takes flight."),
    ("answer", 101, 167, "Lights rise from the water and follow the butterfly."),
]


def performance():
    scene = deepcopy(art.SCENE)
    actor = scene["actors"]["keeper"]
    for channel in ("shift","pelvis","head","hand","back","wind"):
        for key in actor[channel]:
            key[0] = round(key[0]*68/49)
    for key in actor["fingers"]["hand"]:
        key[0] = round(key[0]*68/49)
    actor["blink"] = [18,103,152]
    actor["head"].extend([[148,6,-1],[167,2,-7]])
    actor["shift"].extend([[151,4,2],[167,0,-1]])
    actor["wind"].extend([[150,.2],[167,2]])
    return [f["actors"]["keeper"] for f in character_motion.solve(scene, art.CAST, 168)]


def light(poses, t):
    x,y = poses[min(t,68)]["joints"]["hand"]
    f = max(0,t-68)/99
    return (x+17+278*f+18*math.sin(f*math.tau*2),
            y-17-92*f+42*math.sin(f*math.tau)-14*math.sin(3*f*math.tau))


def swarm(image, t):
    c = art.Canvas(image)
    for k in range(48):
        f = (t-101-k*.72)/66
        if f <= 0:
            continue
        size = (2+1.7*math.sin(k*1.49))*min(f*5,1)
        x = 640+165*math.sin(k*3.8)+145*f+19*math.sin(11*f+k)
        y = 378+34*math.cos(k*1.9)-f*(326+87*math.sin(2*k))+9*math.sin(20*f+k)
        width = size*(.25+abs(math.cos(.4*t+k)))
        for radius in (6,4,2):
            c.oval(x,y,size*radius,size*radius,(255,151,46,24))
        for side in (-1,1):
            c.oval(x+side*width,y-size*.7,width,size,"#fdb456")
        c.oval(x,y,size*.54,size,"#fffdc2")


def camera(image, t):
    if t < 36:
        # Slow approach through the establishing shot.
        z, cx, cy = 1+.12*t/36, 456, 242
    elif t <= 100:
        z, cx, cy = 1.91, 402+1.12*(t-36), 157
    else:
        z, cx, cy = 1.18-.18*(t-101)/66, 554, 209
    w,h = 1920/z,1080/z
    left = min(1920-w, max(0,cx*2-w/2))
    top = min(1080-h, max(0,cy*2-h/2))
    return image.resize((1280,720), Image.Resampling.LANCZOS, box=(left,top,left+w,top+h))


def render(root):
    root.mkdir(parents=True, exist_ok=False)
    stage, poses = art.landscape(), performance()
    shots, previous_end = [], None
    for name,first,last,prompt in SHOTS:
        path = root / (name+".mp4")
        cmd = [find_tool("ffmpeg"),"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24",
               "-s","1280x720","-r","24","-i","pipe:0","-c:v","libx264","-crf","15","-pix_fmt","yuv420p",path]
        with subprocess.Popen(cmd,stdin=subprocess.PIPE) as encoder:
            for t in range(first,last+1):
                frame = art.illustrate(stage,poses[t],t,light(poses,t))
                if t > 101:
                    swarm(frame,t)
                encoder.stdin.write(camera(frame,t).tobytes())
        if encoder.returncode:
            raise ValueError("Could not encode "+name)
        if first == previous_end:
            link = {"continue_from":shots[-1]["id"]}
        else:
            link = {}
        shots.append(dict(id=name, clip=path.name, prompt=prompt, frames=last-first+1, **link))
        previous_end = last
    plan = root/"edit.json"
    video_batch.write(plan, dict(version=1, shots=shots))
    if video_batch.run(plan,root/"review",None,root):
        raise ValueError("Review the flagged clips before assembly")
    video_assembly.assemble(root/"review",root/"edit")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    render(parser.parse_args().output)
