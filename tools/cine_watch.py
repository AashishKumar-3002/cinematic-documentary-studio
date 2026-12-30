"""Analytic turned-metal and enamel materials with moving strip lights."""
from functools import lru_cache
from math import pi, cos, sin
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from tools.cine_camera import project

GOLD = "#f7cf8a"


def lettering(draw,x,y,text,size,spacing,color):
    try:
        font = ImageFont.truetype("DejaVuSerif.ttf",size)
    except OSError:
        try:
            font = ImageFont.load_default(size=size)
        except TypeError:
            font = ImageFont.load_default()
    widths = [draw.textlength(c,font) for c in text]
    x -= (sum(widths)+spacing*(len(widths)-1))/2
    for c,w in zip(text,widths):
        draw.text((x,y),c,font=font,anchor="lm",fill=color)
        x += w+spacing


@lru_cache(maxsize=1)
def materials():
    y,x = np.mgrid[-550:550,-550:550].astype("f")
    r = np.hypot(x,y)
    a = np.arctan2(y,x)
    rng = np.random.default_rng(37)
    texture = rng.normal(0,.016,r.shape).astype("f")
    dial = (.71+.11*np.sin(279*a)+.047*np.cos(4*r)+texture)*np.clip((426-r)/95,.25,1)
    # Vary surface slope across the polished bezel, brushed top and dark grooves.
    edge = np.interp(r,[0,395,397,403,408,411,422,429,432,486,493,498,507,512,518,526],
                     [0,0,1,-.4,-.4,0,0,-1,.1,.2,.8,-1,.1,.8,1.2,2]).astype("f")
    metal = np.where((r>411)&(r<422),.23,1.)+texture+np.sin(4*r)*.027
    metal[(r>492)&(r<498)] *= .28
    return a,dial,edge,metal.astype("f"),r>395,Image.fromarray(np.uint8((r<526)*255))


def face(t):
    a,dial,edge,metal,rim,mask = materials()
    wave = a+1.1-.52*sin(t*1.32)
    gleam = np.cos(2*wave+edge)
    light = metal*(.17+.54*(1+gleam)*.5+np.maximum(0,gleam)**11*.83
                   +np.maximum(0,np.sin(5*wave+.6+edge*2))**18*.61)
    enamel = dial*(.92+.65*np.cos(wave*2)+.28*np.cos(5*wave))
    pixels = np.stack([np.where(rim,light*m,enamel*c) for m,c in
                       [(243,13),(185,86),(113,92)]],axis=-1)
    pic = Image.fromarray(np.uint8(pixels.clip(0,255)))
    d = ImageDraw.Draw(pic)
    def p(phi,r,w=0):
        return 550+sin(phi)*r+cos(phi)*w,550-cos(phi)*r+sin(phi)*w
    for i in range(120):
        phi = i*pi/60
        d.line([p(phi,386),p(phi,369 if not i%2 else 377)],GOLD,3 if not i%2 else 1)
        if i%10: continue
        for offset in ((-14,14) if not i else (0,)):
            d.line([p(phi,356,offset+3),p(phi,292,offset+3)],"#06181c",23)
            d.line([p(phi,358,offset),p(phi,295,offset)],"#bb854b",18)
            d.line([p(phi,358,offset-4),p(phi,295,offset-4)],"#ffecbd",9)
    lettering(d,550,401,"AUREL",31,10,GOLD)
    lettering(d,550,721,"AUTOMATIC",17,5,GOLD)
    lettering(d,550,754,"N° 06",15,4,GOLD)
    d.polygon([(528,320),(550,339),(572,320),(550,363)],GOLD)
    for phi,length,width in ((-pi*.31,209,20),(pi/3+t*pi/1800,308,13)):
        d.line([p(phi,-25,4),p(phi,length,4)],"#081d25",2*width)
        for w,c in [(-width,"#fff1be"),(width,"#bb8447")]:
            d.polygon([p(phi,-23),p(phi,32,w),p(phi,length),p(phi,length*.66,w*.8)],c)
            d.polygon([p(phi,-23),p(phi,length),p(phi,32,w)],c)
    phi = (t+27)*pi/30
    d.line([p(phi,-88),p(phi,364)],"#ff7148",5)
    d.ellipse((532,532,568,568),GOLD)
    d.ellipse((542,542,558,558),"#2a1d17")
    return pic,mask


@lru_cache(maxsize=1)
def studio():
    y,x = np.mgrid[:540,:960].astype("f")
    field = np.exp(-((x-301)**2+(y-166)**2)/66000)
    return Image.fromarray(np.uint8(field[:,:,None]*[36,60,61]+[3,9,14])).resize((1920,1080))


def render(t,u,shot):
    im = studio().copy()
    base = Image.new("RGBA",(1280,2000))
    d = ImageDraw.Draw(base)
    for i in range(544):
        c = int(16+27*sin(pi*i/544)+3*sin(i*1.6))
        d.line((368+i,0,368+i,2000),(c-11,c,c-1))
    for i in range(0,2000,19):
        for x in (388,892):
            d.line((x,i,x+1,i+11),"#a57b53",3)
    for i in range(152):
        c = int(120+72*cos(.1*i)+34*sin(.25*i))
        for x in (311,817):
            d.line((x+i,399+(33-abs(76-i)*.4),x+i,1601-(33-abs(76-i)*.4)),(c,int(.76*c),int(.45*c)))
    for i in range(156):
        c = int((120+85*sin(i*.024))*(1 if i%7>2 else .56))
        d.line((1132,922+i,1231,922+i),(c,int(.76*c),int(.47*c)))
    pic,mask = face(t)
    base.paste(pic,(90,450),mask)
    # Project the dial plane into camera space. Inverse homography for sampling.
    macro = shot.get("macro",False)
    angle = -.27+.18*u
    tilt = .44-.28*u
    z = (1530 if macro else 3230)-240*u
    corners = np.array([[-640,1000],[640,1000],[640,-1000],[-640,-1000]])
    x,y = corners.T
    vertices = np.stack([cos(angle)*x-sin(angle)*y,sin(angle)*x+cos(angle)*y,x*sin(tilt)],axis=1)
    vertices[:,0] -= x*(1-cos(tilt))
    dst = project(vertices,(0,0,-z),(0,0,0),shot.get("mm",50),im.size)
    dst[:,:2] += [80,204] if macro else [-337,0]
    rows,vals = [],[]
    for (X,Y,_),(i,j) in zip(dst,[(0,0),(1280,0),(1280,2000),(0,2000)]):
        rows.extend([[X,Y,1,0,0,0,-X*i,-Y*i],[0,0,0,X,Y,1,-X*j,-Y*j]])
        vals.extend([i,j])
    plate = base.transform(im.size,Image.Transform.PERSPECTIVE,np.linalg.solve(rows,vals),Image.Resampling.BILINEAR)
    im.paste(plate,mask=plate)
    if not macro:
        d = ImageDraw.Draw(im)
        lettering(d,1430,479,"AUREL",92,25,"#ffe4b6")
        d.line((1355,567,1505,567),"#cf9d61",2)
        lettering(d,1430,638,"AUTOMATIC   /   06",23,7,"#d2af80")
    return im
