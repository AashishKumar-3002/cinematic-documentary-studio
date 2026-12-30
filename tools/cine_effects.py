"""Seeded screen-space particles. No persistent simulation state across edits."""
from math import sin, sqrt, exp
import random
from PIL import ImageDraw

KINDS = ("rain","snow","smoke","debris")


def bounce(age, height, speed, gravity=970, restitution=.43):
    """Ballistic height above a floor with inelastic impacts."""
    while True:
        impact = (speed+sqrt(speed*speed+2*gravity*height))/gravity
        if age < impact:
            return max(0,height+speed*age-gravity*age*age/2)
        speed = restitution*(gravity*impact-speed)
        if speed < 12:
            return 0.
        height,age = 0.,age-impact


def apply(im, t, spec, seed):
    d = ImageDraw.Draw(im,"RGBA")
    k = im.width/1920
    for layer in spec:
        kind = layer["kind"]
        rng = random.Random(layer.get("seed",seed))
        wind = layer.get("wind",0)
        n = {"rain":1100,"snow":360,"smoke":190,"debris":106}[kind]
        for i in range(round(n*layer.get("amount",1))):
            phase = rng.random()
            z = rng.uniform(.35,1.2)
            x = rng.uniform(-30,1950)
            if kind == "rain":
                floor = 766+314*phase
                speed = z*2020
                age = (t+rng.random())%(floor/speed+.09)
                y = speed*age
                x = (x+wind*min(age,floor/speed))%1920
                if y <= floor:
                    d.line((x*k,y*k,(x-wind*.019)*k,(y-speed*.019)*k),
                           (188,228,255,int(110*z)),max(1,round(2*z*k)))
                else:
                    r = (y-floor)/speed*197
                    d.arc(((x-r)*k,(floor-r*.24)*k,(x+r)*k,(floor+r*.24)*k),
                          4,177,(183,225,255,int(120-r*6)),max(1,round(k)))
            elif kind == "snow":
                x = (x+wind*t+34*sin(i+1.7*t))%1920
                y = (phase*1120+110*z*t)%1120-20
                r = 3*z
                d.ellipse(((x-r)*k,(y-r)*k,(x+r)*k,(y+r)*k),(220,241,255,int(178*z)))
            else:
                cx,cy = layer.get("origin",[.5,.8])
                if kind == "smoke":
                    age = (phase*5+t)%5
                    x = cx*1920+wind*age+(.5-z)*60*age+18*sin(age*3+i)
                    y = cy*1080-104*age
                    r = 12+age*22
                    d.ellipse(((x-r)*k,(y-r)*k,(x+r)*k,(y+r)*k),(175,181,192,int(11-2*age)))
                else:
                    age = t-phase*.23
                    if age < 0: continue
                    x = cx*1920+(wind+rng.uniform(-540,540))*(1-exp(-age))
                    y = cy*1080-bounce(age,0,z*640)
                    r = 11*z
                    d.polygon([(k*(x-r),k*y),(k*x,k*(y-r)),(k*(x+r),k*(y+r*.6))],
                              (102,67,43,255))
    return im
