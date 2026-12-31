"""Side-scrolling cel set. Units are design pixels, time is seconds."""
from functools import lru_cache
from math import pi, sin, cos, hypot
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

INK = "#080f1d"
RIM = "#8eb5bd"


@lru_cache(maxsize=2)
def town(seed):
    rng = random.Random(seed)
    sky = Image.linear_gradient("L").resize((1920,1080))
    sky = Image.merge("RGB",tuple(sky.point(lambda i: a+i*b/255)
                                  for a,b in [(6,107),(22,177),(47,167)]))
    d = ImageDraw.Draw(sky)
    d.ellipse((1170,70,1410,310),"#ffefd0")
    for i in range(80):
        x,y = rng.randrange(1800),rng.randrange(300)
        d.ellipse((x,y,x+rng.randrange(100,560),y+rng.randrange(1,9)),"#65919e")
    for j,c in enumerate(("#53788a","#31516a","#1a3451")):
        d.polygon([(x,252+j*107+58*sin(x*.007+j)+rng.random()*22) for x in range(0,1930,10)]
                  +[(1920,790),(0,790)],c)
    x = 1270
    d.line((x,119,x,450),INK,5)
    for i in range(5):
        y,r = 222+66*i,84+15*i
        d.rectangle((x-46,y,x+46,y+86),"#213549")
        for k in range(-3,4):
            d.rectangle((x+k*12,y+22,x+k*12+3,y+32),"#ffa761")
        d.polygon([(x-r,y-15),(x-r*.52,y-17),(x,y-52),(x+r*.52,y-17),
                   (x+r,y-15),(x+r-17,y+2),(x,y+10),(x-r+17,y+2)],"#152b3d")
    street = Image.new("RGBA",(3200,760))
    d = ImageDraw.Draw(street)
    for x in range(-90,3210,396):
        y = rng.randint(327,476)
        d.rectangle((x,y,x+396,760),INK)
        d.rectangle((x+18,y+89,x+380,722),rng.choice(("#a7512d","#492431","#db722f")))
        for a in range(x+19,x+380,14):
            d.line((a,y+87,a,732),"#241925",5)
        for b in range(y+91,723,48):
            d.line((x,b,x+392,b),INK,6)
        for k in range(5):
            d.line((x+96*k,y,x+96*k,760),INK,15)
            d.rectangle((x+k*77+8,y+54,x+k*77+81,y+134),"#392132" if x%5 else "#162b41")
        d.polygon([(x-26,y+38),(x+47,y-55),(x+335,y-55),(x+426,y+38)],"#16243a")
        for a in range(0,390,12):
            d.line((x+a,y-50,x+a-42,y+40),"#263e50",4)
        d.line((x-35,y+39,x+427,y+39),RIM,4)
        for a in (x+28,x+364):
            b = y+94
            d.line((a,y+40,a,b+62),INK,12)
            d.ellipse((a-29,b-42,a+29,b+41),"#ff5d27")
            d.ellipse((a-20,b-39,a+20,b+39),"#ffb64a")
            for k in range(-28,36,8):
                d.line((a-23,b+k,a+23,b+k),"#db5d2d",2)
            d.ellipse((a-8,b-21,a+8,b+21),"#fff2ad")
    for i in range(4):
        d.line([(x,244+i*28+110*sin(x*pi/900)) for x in range(0,3210,10)],INK,3)
    for x in (0,900,1800,2700):
        d.rectangle((x,180,x+26,760),INK)
        d.line((x-53,227,x+79,227),INK,11)
    return sky.filter(ImageFilter.GaussianBlur(2)),street.filter(ImageFilter.GaussianBlur(1.4))


def walker(d,x,y,t):
    # Each shoe plants for half a cycle and travels at street speed while in contact.
    a = 2*pi*t
    def poly(points,color=INK):
        d.polygon([(x+i,y+j) for i,j in points],color)
    def line(points,color,w=2):
        d.line([(x+i,y+j) for i,j in points],color,w)
    for i in range(2):
        q = (t+.5*i)%1
        f = 55-220*q if q<.5 else -55*cos(2*pi*(q-.5))
        g = 835-y-(0 if q<.5 else 31*sin(2*pi*(q-.5))**2)
        length = hypot(f,g)
        bend = max(0,134**2-length**2/4)**.5
        k,l = f*.5+g/length*bend,g*.5-f/length*bend
        line([(0,0),(k,l),(f,g)],INK,46)
        d.ellipse((x+k-24,y+l-24,x+k+24,y+l+24),INK)
        line([(k+15,l),(f+12,g)],"#243549",8)
        poly([(f-19,g-5),(f+13,g-15),(f+50,g+4),(f+47,g+13),(f-22,g+13)])
        line([(f-20,g+12),(f+45,g+12)],"#df9564",4)
    for j in range(2):
        wave = [(-18-i*7,-186+sin(i*.21-a+j)*14+i*.6+j*16) for i in range(46-j*11)]
        poly(wave+[(p,v+(len(wave)-i)*.6) for i,(p,v) in reversed(list(enumerate(wave)))],
             "#b51d2c" if not j else "#761930")
        line(wave,"#fd6344")
    swing = 26*sin(a)
    poly([(-36,-206),(44,-196),(67,-88),(46,-12),(93+swing,121),
          (48,141),(-23,147),(-103,130),(-162,113+8*sin(a)),(-79,-5)])
    poly([(-51,-55),(-126,110),(-74,123),(-9,1),(57,112),(31,-42)],"#1b2a42")
    line([(-157,112),(-83,131),(6,143),(84,122)],"#67808e",3)
    line([(-82,112),(-22,10),(-45,129)],"#31465d",5)
    line([(-280,87),(125,-78)],INK,19)
    line([(-280,81),(125,-84)],"#b78b5d",3)
    line([(46,-67),(67,-21)],"#b98242",9)
    for i in range(8):
        line([(69+i*7,-61-i*2.9),(75+i*7,-48-i*2.9)],"#83543c",4)
    # Near sleeve and hand counter-swing against the near leg.
    shift = 35*cos(a)
    elbow = -40+shift*.38
    cuff = -24+shift
    poly([(cuff-13,-14),(cuff+15,-21),(cuff+18,8),(cuff+11,21),
          (cuff-7,18),(cuff-13,8)],"#bf704a")
    line([(cuff+13,-15),(cuff+17,7),(cuff+9,16)],"#ffb579",3)
    line([(cuff-10,3),(cuff-2,13)],"#743c36",2)
    poly([(-40,-177),(elbow-40,-78),(cuff-47,-21),(cuff+23,-6),(elbow+51,-67),(27,-160)],"#112032")
    line([(-41,-177),(elbow-41,-73),(cuff-47,-21)],RIM,4)
    poly([(-31,-166),(elbow-24,-48),(elbow+26,-89),(19,-153)],"#253b50")
    line([(cuff-46,-27),(cuff+24,-12)],"#795f54",5)
    poly([(-21,-263),(48,-253),(57,-220),(70,-209),(60,-206),(53,-186),(-5,-188)],"#d48652")
    poly([(-48,-237),(47,-231),(23,-208),(18,-174),(-70,-199),(-99,-208)])
    line([(41,-217),(56,-216)],INK,5)
    poly([(-54,-195),(5,-186),(62,-192),(54,-161),(3,-152),(-65,-181)],"#bb1829")
    line([(-55,-193),(9,-177),(57,-184)],"#ff6840",5)
    poly([(-148,-258),(12,-336),(169,-222),(-6,-224)],INK)
    poly([(-142,-259),(13,-330),(162,-228)],"#916044")
    for j in range(-137,163,7):
        line([(12,-329),(j,-245+j*.106)],"#483134",3)
    line([(-146,-259),(12,-335),(168,-224)],"#ffcc87",4)
    line([(-139,-259),(166,-225)],"#f59f56",4)


def render(t,u,shot):
    sky,street = town(shot.get("seed",21))
    im = sky.copy()
    scroll = int(220*t)
    # Wrap on a whole number of shop fronts for long tracks.
    offset = scroll%2772
    for x in (-offset,2772-offset):
        im.paste(street,(x,0),street)
    d = ImageDraw.Draw(im)
    d.rectangle((0,760,1920,1080),"#0e2135")
    sample = np.array(im.crop((0,440,1920,760)).transpose(Image.Transpose.FLIP_TOP_BOTTOM))
    for i in range(320):
        sample[i] = np.roll(sample[i],int(sin(i*45+t*4)*16+5*sin(i*.15+t)),axis=0)
    im.paste(Image.blend(im.crop((0,760,1920,1080)),Image.fromarray(sample),.48),(0,760))
    x = 916
    d.ellipse((x-187,828,x+143,871),INK)
    walker(d,x,594+6*cos(4*pi*t),t)
    return im
