"""The Lantern Keeper. A local character-motion example, runnable without any models."""
import argparse
import json
import math
from pathlib import Path
import random
import subprocess

import numpy as np
from PIL import Image, ImageDraw
from tools import character_motion, local_cut
from tools.studio_runtime import find_tool

COUNT = 97
INK = "#07182a"
SCENE = {"actors": {"keeper": {
    "origin": [333, 451],
    "shift": [[0,5,3], [13,-9,8], [40,15,-2], [52,18,-4], [80,4,1], [96,-6,-4]],
    "pelvis": [[0,-1,-120], [13,-3,-117], [48,7,-124], [96,1,-122]],
    "head": [[0,6,9], [15,9,12], [47,3,1], [72,-3,-6], [96,1,-9]],
    "hand": [[0,97,23], [12,74,53], [38,134,-14], [49,151,-33], [60,142,-26], [78,113,32], [96,53,111]],
    "back": [[0,8,134], [40,-26,132], [75,-10,131], [96,-5,134]],
    "nearFoot": [[0,37,0]], "farFoot": [[0,-33,0]],
    "plants": [{"foot":"near"}, {"foot":"far"}], "blink": [13,72],
    "fingers": {"hand": [[0,.6,.8,.9,1,1], [27,.5,.75,.84,.9,1],
                         [44,.1,0,.09,.2,.4], [52,.05,0,0,.02,.12], [96,.25,.22,.34,.53,.6]]},
    "wind": [[0,.1], [22,.4], [35,2.7], [58,.35], [74,.15], [94,2.8]]
}}, "contacts": [{"a":["keeper","nearFoot"], "b":["keeper","farFoot"], "min":88,"max":89}]}
CAST = {"keeper": {"scale":1.26}}


class Canvas:
    def __init__(self, image):
        self.d = ImageDraw.Draw(image, "RGBA")

    def polygon(self, points, color):
        self.d.polygon([(2*x,2*y) for x,y in points],color)

    def line(self, points, color, width=1):
        self.d.line([(2*x,2*y) for x,y in points],color,max(1,round(2*width)),joint="curve")

    def oval(self, x,y,w,h,color):
        self.d.ellipse(((x-w)*2,(y-h)*2,(x+w)*2,(y+h)*2),color)


def landscape():
    y,x = np.ogrid[:1080,:1920]
    r = np.hypot(x/2-610,y/2-194)
    rgb = np.zeros((1080,1920,3),dtype=np.uint8)
    for i, colors in enumerate(zip((7,26,50),(35,96,118),(243,165,125),(39,102,116),(8,37,61))):
        gradient = np.interp(y/2,[0,194,345,348,540],colors)
        glow = (80,52,16)[i]*np.exp(-((r/201)**2))
        rgb[:,:,i] = np.clip(gradient+glow,0,255)
    im = Image.fromarray(rgb)
    c = Canvas(im)
    rng = random.Random(907)
    for i in range(280):
        x,y = rng.uniform(0,960),rng.uniform(0,275)
        a = rng.choice([.35,.5,.85])
        c.oval(x,y,a,a,(210,255,240,rng.randrange(50,190)))
    for k in range(5):
        c.oval(610,194,129+k*7,129+k*7,(255,223,151,10))
    c.oval(610,194,127,127,"#ffdea0")
    for k in range(280):
        a,r = rng.random()*math.tau, rng.uniform(0,121)
        c.oval(610+r*math.cos(a),194+r*math.sin(a),rng.uniform(1,6),rng.uniform(.5,3),(248,161,103,26))
    for i in range(50):
        x,y = rng.uniform(80,960),rng.uniform(95,308)
        c.oval(x,y,rng.randrange(30,140),rng.uniform(.5,3),(255,222,173,54))
    for layer, color in enumerate(("#9c8882","#577781","#2d586a","#163d54")):
        top = []
        for x in range(-4,969,4):
            z = x/54 + layer*2
            h = 83+32*math.cos(z*.65)+16*math.sin(z*2)+4*math.cos(z*5)+rng.uniform(-4,4)
            height = h * (1-.78*math.exp(-((x-610)/143)**2))
            y = 322+layer*10-height*(1.6-layer*.24)
            top.append((x,y))
            if layer>=2:
                h = rng.uniform(3,20)
                c.polygon([(x-3,y+6),(x,y-h),(x+4,y+7)],color)
        c.polygon(top+[(965,346),(0,346)],color)
    for _ in range(1150):
        x,y = rng.uniform(0,960),rng.uniform(346,540)
        c.line([(x,y),(x+rng.uniform(2,34),y)],(109,194,189,rng.randrange(10,74)),.5)
    for i in range(150):
        y = rng.uniform(346,540)
        x = rng.gauss(610,(y-307)*.41)
        c.line([(x,y),(x+rng.uniform(2,36),y)],(255,203,125,rng.randrange(35,142)),rng.uniform(.5,1.7))
    c.polygon([(0,420),(160,445),(414,454),(488,468),(539,486),(497,494),(515,540),(0,540)],INK)
    for i in range(950):
        x = rng.uniform(0,472)
        y = 430+x*.08+5*math.sin(x/75)
        h = rng.uniform(2,14)+max(0,240-x)*rng.random()*.31
        c.polygon([(x-3,y+6),(x-h*.45,y-h),(x+2,y+8)],rng.choice([INK,"#0c2435"]))
    for i in range(240):
        x = rng.uniform(697,1000)
        h = rng.random()**2*(x-640)*.67
        c.polygon([(x-4,540),(x-h*.4,540-h*.74),(x-h*.63,540-h),(x,540)],INK)
    return im


def illustrate(stage, p, t, spark):
    im = stage.copy()
    c = Canvas(im)
    j = p["joints"]
    x,y = j["hip"]
    sx,sy = j["shoulder"]
    hx,hy = j["head"]
    wx,wy = j["hand"]
    wind = p["scarf"][-1][0]-sx
    # Layer the far sleeve and boots behind the coat.
    for side in ("far","near"):
        a,b,d = [j[side+k] for k in ("Hip","Knee","Foot")]
        c.line([a,b,d],INK,22)
        c.oval(d[0]+6,d[1],18,6,INK)
    c.line([j["shoulder"],j["rear"],j["back"]],INK,18)
    c.oval(*j["back"],8,12,INK)
    hem = x-70+wind*.52
    c.polygon([(sx-24,sy-8),(sx+18,sy-4),(x+22,y-8),(x+60,y+79),
               (x-10,y+88),(hem,y+60),(x-32,y-8)],INK)
    c.polygon([(sx-21,sy),(x-19,y),(hem+5,y+56),(x-20,y+70),(x+4,y-25)],"#123148")
    c.polygon([(x-16,y-3),(x-43,y+72),(x+7,y+76)],"#0e263f")
    c.line([(hem+10,y+53),(x-12,y+80),(x+54,y+73)],"#ba7853",2)
    c.line([(x-31,y-10),(x+21,y-13)],"#a44237",14)
    c.oval(x+10,y-12,5,5,"#f6bc66")
    c.line([(sx,sy),(hx,hy)],INK,31)
    c.oval(hx-5,hy+4,36,41,INK)
    tilt = (hy-sy+84)*.019
    def head(u,v):
        return hx+u-v*tilt, hy+v+u*tilt
    c.polygon([head(u,v) for u,v in [(15,-22),(31,-8),(32,4),(39,14),(33,15),(31,30),
                                      (22,35),(5,31),(-5,5)]],"#e29166")
    c.polygon([head(u,v) for u,v in [(1,-18),(25,-31),(31,-23),(18,4),(13,30),(-15,45)]],INK)
    c.line([head(21,4),head(30,5-p["blink"]*2)],INK,2)
    c.oval(*head(26,6),1.6,max(.1,2.7*p["blink"]),INK)
    c.oval(*head(12,24),2,6,"#ffc873")
    c.oval(hx-24,hy-31,18,17,INK)
    c.line([(hx-43,hy-29),(hx-8,hy-39)],"#f3c077",2)
    for k in range(6):
        c.line([(a-i*k*1.2,b+i*math.sin(k+t*.1)) for i,(a,b) in enumerate(p["hair"])],INK,12-k*2)
    for k in range(2):
        points = [(a,b-7+math.sin(i*.68-t*.18)*i*k*1.45) for i,(a,b) in enumerate(p["scarf"])]
        c.line(points,["#b23133","#e44c31"][k],12-6*k)
    c.line([(sx-27,sy-12),(sx+19,sy-17)],"#dc442f",19)
    c.line([(sx-25,sy-17),(sx+19,sy-23)],"#ff8550",3)
    ex,ey = j["elbow"]
    c.line([(sx,sy),(ex,ey),(wx,wy)],INK,26)
    c.line([(sx-7,sy-1),(ex-5,ey),(wx-4,wy)],"#15344b",18)
    c.oval(sx-4,sy,18,16,"#15344b")
    c.oval(ex-3,ey,12,13,"#15344b")
    c.oval(wx-4,wy+3,8,8,INK)
    c.line([(wx-.22*(wx-ex),wy-.22*(wy-ey)),(wx,wy)],"#bf7554",12)
    c.oval(wx+7,wy-1,12,5,"#dc8d5c")
    for i,curl in enumerate(p["fingers"]["hand"]):
        u,v = wx+10, wy+i*1.4-5
        for k,bend in enumerate((.45,1.5,2.65)):
            a = -.28-.18*(i==0)-curl*bend
            length = [5,8,9,7,5][i]*(1-k*.15)
            point = (u+math.cos(a)*length,v+math.sin(a)*length)
            c.line([(u,v),point],["#ffcf84","#fbb976","#e9945e","#ce744a","#a84b3c"][i],2.6)
            u,v = point
    for i in range(92):
        offset = 14*math.sin(t/14+i)
        a,b = 605+65*math.sin(13*i)+offset, 350+2*i
        c.line([(a,b),(a+16+offset,b)],(255,228,151,88),.9)
    for i in range(12):
        a = ((i*419-3.5*t)%1080)-64
        b = 70+i*41+11*math.sin(i+t/9)
        angle = t*.18+i
        c.line([(a,b),(a+8*math.cos(angle),b+3*math.sin(angle))],(255,174,94,160),2)
    for i in range(72):
        u = (i*139-1.6*t)%960
        v = 190+(i*421)%316+9*math.sin(t/12+i)
        c.oval(u,v,1,1,(255,201,110,round(104+91*math.sin(i+t/8))))
    u,v = spark
    for r in range(48,2,-3):
        c.oval(u,v,r,r,(255,164,26,round(29*(1-r/50)**2)))
    flap = 2+7*abs(math.sin(t*.51))
    for sign in (-1,1):
        c.oval(u+sign*flap*.6,v-4,flap*.65,5,"#e96829")
        c.oval(u+sign*flap*.6,v-5,flap*.48,3,"#fff7ac")
    c.oval(u,v,2,4,"#fffad0")
    return im


def render(out):
    poses = [f["actors"]["keeper"] for f in character_motion.solve(SCENE,CAST,COUNT)]
    stage = landscape()
    out.mkdir(parents=True,exist_ok=False)
    movie = out / "lantern-keeper.mp4"
    cmd = [find_tool("ffmpeg"), "-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","1920x1080",
           "-r","24","-i","-","-vf","scale=1280:720:flags=lanczos","-c:v","libx264","-crf","16",
           "-pix_fmt","yuv420p","-movflags","+faststart",str(movie)]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as process:
        for t,p in enumerate(poses):
            x,y = poses[min(t,49)]["joints"]["hand"]
            f = max(t-49,0)/47
            spark = (x+17+243*f**1.4, y-17-101*f+math.sin(f*math.tau*2)*10)
            im = illustrate(stage,p,t,spark)
            if t == 0:
                im.resize((1280,720),Image.Resampling.LANCZOS).save(out / "first.png")
            process.stdin.write(im.tobytes())
    if process.returncode:
        raise ValueError("Example encode failed")
    local_cut.verify(movie,24,COUNT,moving=True)
    shot = dict(id="release", image="first.png", frames=COUNT, camera="locked", retries=0,
                prompt="At dusk a keeper raises a hand, releases a glowing butterfly and lowers the arm.",
                guidance=dict(video=movie.name, every=8, strength=.55))
    (out/"sequence.json").write_text(json.dumps(dict(version=1,shots=[shot]),indent=2),encoding="utf8")
    print(movie)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path,help="New example directory")
    render(parser.parse_args().output)
