"""Local one-actor blocking stage. Action, framing and timing come from the shot list."""
import math
import random
import subprocess

import numpy as np
from PIL import Image, ImageDraw

from tools import character_draw, character_motion, performance
from tools.director import check
from tools.studio_runtime import find_tool

CAST = {"lead": {"scale":1.06, "shell":"#efa55d", "shade":"#aa5138", "light":"#fff2bc"}}
ZOOM = {"wide":1., "full":1.07, "medium":1.42, "medium-close":1.68, "close":2.3, "insert":2.55}


def rooftop():
    """Build the background once at twice the stage resolution."""
    rng = random.Random(3190)
    y,x = np.ogrid[:1080,:1920]
    haze = np.exp(-(((x-1380)/550)**2+((y-410)/420)**2))
    sky = np.empty((1080,1920,3),np.uint8)
    for channel,(top,middle,horizon,glow) in enumerate(((6,33,190,68),(19,86,158,48),(44,121,149,16))):
        sky[:,:,channel] = np.clip(np.interp(y,[0,394,735],[top,middle,horizon])+glow*haze,0,255)
    im = Image.fromarray(sky)
    d = ImageDraw.Draw(im,"RGBA")
    for radius in range(215,103,-7):
        d.ellipse((1400-radius,260-radius,1400+radius,260+radius),(255,191,110,6))
    d.ellipse((1296,156,1504,364),"#ffdda6")
    for _ in range(56):
        u,v = rng.randrange(1920), rng.randrange(90,480)
        length = rng.randrange(60,440)
        d.polygon([(u,v),(u+length,v-6),(u+length+56,v+2),(u+45,v+7)],(72,118,142,61))
    for layer,color in enumerate(("#416b81","#264663","#142843")):
        u = -25
        while u < 1920:
            w = rng.randrange(48,130)
            v = rng.randrange(285,543)+layer*78
            d.rectangle((u,v,u+w,900),color)
            d.rectangle((u+w//4,v-21,u+2*w//3,v),color)
            if rng.random()<.35:
                d.line((u+20,v,u+20,v-95),color,4)
                d.ellipse((u+17,v-99,u+23,v-93),"#fc8663")
            for a in range(u+8,u+w-8,13):
                for b in range(v+14,850,21):
                    if rng.random()<.3:
                        d.rectangle((a,b,a+6,b+9),rng.choice(("#ffb879","#8ec7ca","#578ba1")))
            u += w+rng.randrange(3,25)
    d.rectangle((0,810,1920,1080),"#122239")
    for _ in range(370):
        a,b = rng.randrange(1920),rng.randrange(813,1080)
        d.line((a,b,a+rng.randrange(15,155),b),rng.choice(("#224058","#19314d","#0a1b31")),2)
    for a in (81,1349,1477,1690):
        for _ in range(78):
            u,b = rng.gauss(a,49),rng.randrange(817,1080)
            d.line((u,b,u+rng.randint(4,87),b),(255,139,71,rng.randint(15,80)),2)
    for k in range(3):
        pts = [(i,k*11+88*math.sin(i*.0022)-5+i*.014) for i in range(0,1921,8)]
        d.line(pts,"#08182d",3)
    return im


def actor(board):
    # Solve the entire edit on one clock so both sides of a shared frame agree.
    lead = dict(origin=[373,448], gestures=[], expressions=[], blink=[], eyes=[],
                fingers={"hand":[]}, nearFoot=[[0,36,0]], farFoot=[[0,-37,0]])
    for j,row in enumerate(board["shots"]):
        a,b = row["start"], row["end"]-1
        if row["gesture"] in performance.GESTURES:
            lead["gestures"].append([a,b,row["gesture"]])
        closed = [1,1,1,1,1]
        opened = {"point":[.7,0,1,1,1],"salute":[.65,.2,.2,.2,.2],
                  "offer":[.2,.1,.2,.3,.4],"push":[.5,.2,.2,.2,.2]}.get(row["gesture"],closed)
        lead["fingers"]["hand"].extend([[a,*closed], [a+(b-a)//3,*opened],
                                         [b-(b-a)//3,*opened], [b,*closed]])
        lead["expressions"].append([a,row["expression"]])
        lead["blink"].append(a+max(1,(b-a)//6))
        lead["eyes"].extend([[a,1,0], [a+(b-a)//3,6,-3 if j%2 else 2], [b,3,0]])
    expressions = dict(lead["expressions"])
    lines = [line for row in board["shots"] for line in row.get("dialogue", []) if line["lead"]]
    for line in lines:
        expressions[line["start"]] = line["emotion"]
    lead["expressions"] = [[frame, face] for frame, face in sorted(expressions.items())]
    frames = character_motion.solve({"actors":{"lead":lead}}, CAST, board["frames"])
    for line in lines:
        for t, shape in enumerate(line["shapes"], line["start"]):
            pose = frames[t]["actors"]["lead"]
            pose["viseme"] = shape
            pose["mouth"] = (performance.SHAPES[shape][1] - 2) / 14
    return frames


def viewport(row, fraction, previous):
    move = row["camera"]
    zoom = ZOOM[row["size"]]
    if row["size"] in ("medium-close","close") and row["gesture"] in ("point","offer","push"):
        zoom = 1.53
    cy = {"wide":270,"full":266,"medium":226,"medium-close":185,"close":158,"insert":225}[row["size"]]
    cx = 470 if row["size"]=="insert" else 439
    start = previous if row["follow"] else (zoom*(1.13 if move=="pull-back" else 1),cx,cy)
    z,x,y = start
    u = fraction*fraction*(3-2*fraction)
    if move=="push-in":
        z *= 1+.14*u
    elif move=="pull-back":
        z = max(1,z/(1+.13*u))
    elif move in ("pan-left","pan-right","track"):
        if not row["follow"]:
            z = max(z,1.18)
        x += (-1 if move=="pan-left" else 1)*u*60
    elif move in ("crane","orbit","handheld"):
        # Approximate blocking on a flat stage. A true orbit needs a 3D scene.
        from tools.cine_camera import path
        dx,dy,dz,_ = path(move,fraction,120)
        ox,oy,oz,_ = path(move,0,120)
        x += dx-ox
        y -= dy-oy
        z *= 1+(dz-oz)/400
    return z,x,y


def draw(stage, frame, t, view, weather):
    plate = stage.copy()
    pen = ImageDraw.Draw(plate, "RGBA")
    train = 1920-(t*10)%3600
    for k in range(9):
        x = train+210*k
        pen.rounded_rectangle((x,644,x+205,715),radius=10,fill="#173654")
        for i in range(7):
            a = x+12+i*27
            pen.rectangle((a,655,a+18,681),fill="#eaa877")
        pen.line((x,695,x+205,695),fill="#d95a4b",width=4)
    for y in (714,775,812):
        pen.line((0,y,1920,y),fill="#071527",width=9)
        pen.line((0,y-4,1920,y-4),fill="#477187",width=2)
    for x in range(0,1921,172):
        pen.line((x,716,x,829),fill="#091a30",width=9)
    im = character_draw.draw(frame,CAST,plate,plate.size)
    pen = ImageDraw.Draw(im,"RGBA")
    if weather:
        for i in range(678):
            x = (i*591-5*t)%1930
            y = (i*733+(28+i%12)*t)%1080
            pen.line((x,y,x-4,y+16+i%14),(171,222,244,42+i%67),1+i%2)
        for i in range(51):
            x,y = (i*373)%1920,840+i*503%234
            r = (t+i*7)%17
            pen.ellipse((x-r,y-r*.18,x+r,y+r*.18),outline=(166,214,246,115-6*r),width=1)
    z,cx,cy = view
    w,h = 1920/z,1080/z
    left,top = min(1920-w,max(0,cx*2-w/2)),min(1080-h,max(0,cy*2-h/2))
    return im.resize((1280,720),Image.Resampling.LANCZOS,box=(left,top,left+w,top+h))


def render(board, root):
    stage, frames = rooftop(), actor(board)
    rain = "rain" in (board["context"]+" "+" ".join(r["action"] for r in board["shots"])).casefold()
    previous = None
    shots = []
    for row in board["shots"]:
        name = row["id"]
        path = root/(name+".mp4")
        cmd = [find_tool("ffmpeg"),"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24",
               "-s","1280x720","-r","24","-i","pipe:0","-c:v","libx264","-crf","15","-pix_fmt","yuv420p",path]
        print("Blocking", name, row["gesture"], row["camera"],flush=True)
        with subprocess.Popen(cmd,stdin=subprocess.PIPE) as encoder:
            for i in range(row["frames"]):
                t = row["start"]+i-int(row["follow"])
                view = viewport(row,i/(row["frames"]-1),previous)
                image = draw(stage,frames[t],t,view,rain)
                encoder.stdin.write(image.tobytes())
        check(encoder.returncode == 0, "Could not encode "+name)
        previous = view
        spec = dict(id=name,clip=path.name,frames=row["frames"],prompt=row["action"])
        if row["follow"]:
            spec["continue_from"] = shots[-1]["id"]
        shots.append(spec)
    return dict(version=1,shots=shots)
