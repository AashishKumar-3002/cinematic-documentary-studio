"""A fictional trading port. Cached world geometry, directional light and a perspective camera."""
from functools import lru_cache
from math import cos, sin, pi
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from tools.cine_camera import path, project
from tools.cine_light import shade

SIZE = (1920,1080)


@lru_cache(maxsize=2)
def town(seed, rig):
    rng = random.Random(seed)
    faces, colors, axes = [],[],[]

    def quad(points, tint, normal):
        faces.append(points)
        colors.append(tint)
        axes.append(normal)

    def box(x,y,z,w,h,d,c):
        a,b,l,r = x-w/2,x+w/2,z-d/2,z+d/2
        t = y+h
        quad([(a,t,l),(b,t,l),(b,t,r),(a,t,r)],c,(0,1,0))
        quad([(a,y,l),(b,y,l),(b,t,l),(a,t,l)],c,(0,0,-1))
        for side, X in ((1,b),(-1,a)):
            quad([(X,y,l),(X,y,r),(X,t,r),(X,t,l)],c,(side,0,0))

    def tree(x,y,z,h):
        for i in range(4):
            w = h*(.11-.02*i)
            box(x,y+h*i/5,z,w,h*.37,w,(55,75+7*i,56))

    sand, stone, dark = (231,184,125),(216,159,97),(63,46,39)
    for z in range(-17,26,4):
        for x in range(-36,37,4):
            if (x/37)**2+(z/23)**2>1: continue
            ground = 2+max(0,8-(x*x+z*z)**.5*.38)
            box(x,-1,z,4.03,ground+1,4.03,stone)
            if abs(x)<3 and z<0 or (abs(x)<12 and abs(z-4)<9): continue
            if rng.random()<.14:
                tree(x,ground,z,rng.uniform(3,6))
                continue
            w,h = rng.uniform(2.6,3.7),rng.choice((2.5,3,4,5,6))
            c = rng.choice([sand,stone,(217,128,75),(247,213,168),(200,167,129)])
            box(x,ground,z,w,h,3.3,c)
            box(x,ground+h,z,w+.24,.22,3.5,sand)
            if rng.random()<.55:
                box(x+.32,ground+h+.2,z,w*.55,1.1,2,(174,88,49))
            for a in [-.8,0,.8]:
                box(x+a,ground+h-1.33,z-1.68,.36,.77,.07,dark)
            if rng.random()<.3:
                box(x,ground+h*.5,z-2,w,.15,1.2,(157,57,30))
    # Quays, sea wall and gate towers.
    for side in (-1,1):
        for j in range(3,35):
            x = (j+.5)*side
            box(x,-.4,-20,1.03,2.45,6,stone)
            box(x,2,-19,1.03,3.7,1.1,stone)
            box(x,5.3,-19,1.04,.22,1.5,sand)
            if j%4==0:
                box(x,0,-22.5,.7,2.3,1,(167,108,70))
        for j in range(31):
            box((4+j)*side,5.65,-19,.58,.56,1.1,sand)
        for j in (4,14,24,34):
            x = j*side
            h = 9 if j==4 else 7
            box(x,.05,-20,3,h,3.2,stone)
            box(x,h,-20,3.45,.48,3.65,sand)
            for offset in (-1,0,1):
                box(x+offset,h+.4,-21.4,.58,.82,.7,sand)
                box(x+offset,h-1.8,-21.61,.22,.8,.05,dark)
            box(x,0,-27,1.9,.6,10,(145,88,60))
            box(x,2.4,-21.7,1.05,h-4.9,.06,(180,49,26))
            box(x,h-3.1,-21.76,.52,.12,.04,(247,190,89))
            for a in range(7):
                for sign in (-1,1):
                    box(x+1.05*sign,.3+a*.75,-21.62,.68,.06,.08,(138,94,60))
                    box(x+.94*sign,0,-23.8-a*1.28,.15,.95,.15,dark)
        for j in range(12):
            tree(side*(6+rng.random()),6+j*.36,-14+j,4+rng.random()*3)
    for i in range(30):
        box(0,0,-22+i*.68,5,.55+i*.38,.74,sand)
    # A tiered sanctuary and colonnade with a patinated dome.
    for j in range(4):
        box(0,7+j*1.5,4,23-2*j,1.55,19-2*j,stone)
    box(0,13,4,11,5,8,(189,118,67))
    for x in range(-8,9,2):
        box(x,13,-2,.75,5,.75,sand)
        box(x,17.5,-2,1.1,.6,1.1,sand)
    for j in range(3):
        box(0,18+j*.45,4,17.7+j*.42,.45,14+j*.4,sand if j!=1 else (143,62,38))
    for j in range(11):
        def ring(i,k):
            a,b = pi*i/22,pi*k/18
            return 5.5*cos(a)*cos(b),19.3+5*sin(a),4+5.5*cos(a)*sin(b)
        for k in range(36):
            quad([ring(j,k),ring(j,k+1),ring(j+1,k+1),ring(j+1,k)],
                 (69,137 if k%3 else 112,125), (cos(pi*k/18)*cos(pi*j/22),sin(pi*j/22),sin(pi*k/18)*cos(pi*j/22)))
    box(0,24,4,.25,2,.25,sand)
    return np.array(faces),np.array(colors)*shade(axes,rig)[:,None]


@lru_cache(maxsize=2)
def sky(seed):
    x,y = np.ogrid[0:1:540j,0:1:960j]
    sun = np.exp(-((y-.78)**2+(.56*x-.065)**2)*34)
    water = np.clip((x-.18)*1.9,0,1)
    color = np.array([246,184,132]) - water[...,None]*[227,129,67]
    color = color - np.maximum(0,.15-x[...,None])*[460,190,25]+sun[...,None]*[74,93,80]
    plate = Image.fromarray(np.uint8(color.clip(0,255))).resize(SIZE)
    d = ImageDraw.Draw(plate)
    d.ellipse((1441,23,1555,137),fill="#fff9ce")
    rng = random.Random(seed)
    for i in range(4):
        hue = ("#ffc48a","#e6a37d","#ca8b70","#9d6b5e")[i]
        ridge = [(a,152+22*i+25*sin(a*.006+i)+17*cos(a*.012+i)+rng.random()*6) for a in range(-6,1930,6)]
        d.polygon(ridge+[(1920,218+12*i),(0,218+12*i)],fill=hue)
    return plate.filter(ImageFilter.GaussianBlur(2))


def render(t,u,shot):
    seed,rig = shot.get("seed",73),shot.get("light","sunset")
    dx,dy,dz,_ = path(shot.get("camera","orbit"),u,82)
    eye = (dx,23+dy*.4,-86+dz)
    def lens(points):
        return project(points,eye,(0,8,0),shot.get("mm",35),SIZE)
    im = sky(seed).copy()
    d = ImageDraw.Draw(im,"RGBA")
    rng = random.Random(seed)
    for i in range(5200):
        y = rng.uniform(257,1080)
        x = (rng.uniform(0,1920)+t*18)%1920
        light = abs(x-1498)<rng.random()*(y-160)*.45
        alpha = int((1+sin(i*21+t*5))*(85 if light else 19))
        d.line((x,y,x+y*.032,y),fill=(255,222,165,alpha),width=int(1+y/450))
    faces,colors = town(seed,rig)
    screen = lens(faces)
    depth = screen[:,:,2].mean(axis=1)
    fog = (.07+(depth-60)*.006).clip(.025,.6)[:,None]
    hues = ((1-fog)*colors+fog*[255,195,146]).clip(0,255).astype(int).tolist()
    polys = np.rint(screen[:,:,:2]).astype(int).tolist()

    for k in np.argsort(-depth):
        d.polygon([tuple(p) for p in polys[k]],fill=tuple(hues[k]))
    # Rigged lateen boats move in world space, with independent heave.
    for i in range(18):
        x,z = -37+(i*23)%75,-29-(i*13)%23
        x += t*(.48 if i%2 else -.42)
        w = 1.6 + i%4*.4
        y = .42+.09*sin(t*3+i)
        def p(a,b):
            return tuple(lens([[x+a*w,y+b*w,z]])[0,:2])
        d.polygon([p(-1,.12),p(1,.12),p(.6,-.14),p(-.7,-.14)],fill="#392e30")
        d.line([p(0,0),p(0,1.52)],(73,46,35),3)
        d.polygon([p(-.75,.22),p(.03,1.45),p(.76,.36)],fill="#ffdfa2" if i%3 else "#a44a31")
        d.line([p(.02,.36),p(.02,1.42)],(105,52,31,146),2)
        for j in range(7):
            d.line([p(-.42+.1*sin(t*6+j),-.19-.078*j),p(.42,-.2-.078*j)],(51,39,41,95-j*10),3)
    for i in range(13):
        x,y = (112*i+105*t)%1960,106+(i*47)%187+17*sin(t+i)
        h = 6*sin(5*t+i)
        d.line([(x-11,y+h),(x-4,y-1),(x,y+3),(x+6,y-1),(x+12,y+h)],(63,46,47,180),2)
    return im
