import numpy as np,cv2 as c, subprocess as sp,os,wave,math
os.chdir(os.path.dirname(os.path.abspath(__file__)))
R=48000
rng=np.random.default_rng(23)
a=np.zeros(45*R)
def fx(s,d,v,f=0,h=0,dec=3):
 d=min(d,45-s);t=np.arange(int(R*d))/R
 if f: y=np.sin(6.283185*f*t)
 else:
  x=rng.normal(size=len(t))
  y=c.blur(x,(1,h)).ravel()*np.sqrt(h)
  y-=c.blur(y,(1,h*5)).ravel()
 i=round(s*R)
 a[i:i+len(t)]+=v*y*np.minimum(1,t*260)*np.exp(-dec*t/d)*np.minimum(1,(d-t)*40)
for s in range(43):
 for h in (160,40):fx(s,3 if s<42 else 2,.013 if s<12 or s>34 else .004,h=h,dec=1.5)
def knock(s,f,v):
 fx(s,.09,v*.45,h=6,dec=7)
 for b in (1,1.54,2.7):fx(s,.62,v/b,f*b,dec=8)
for s in [2.5,3.42,4.33,5.25]:
 fx(s,.35,.09,h=34);fx(s,.21,.045,h=3);knock(s,82,.065)
for s in [8.1,8.23,8.51,8.56,26.65,27.01,28.04,28.12,29.61,30.13,30.33,30.72]:fx(s,.19,.044,h=2)
for s in [10.1,11.22,32,32.54,33.5,34.67]:
 fx(s,.74,.041,h=14);fx(s,.45,.018,h=5)
for s in (14,14.32):knock(s,360,.13)
knock(15.16,1230,.094)
for i in range(60):fx(16+i*.032,.055,.022,rng.uniform(600,1550))
fx(16,1.94,.02,h=5,dec=.32)
for s in (18.3,20.4,21.34,23.7,27.84,31.18):knock(s,810,.057)
for i in range(75):fx(rng.uniform(12,29),.03,.022,h=2)
for s in (25.8,26.3):knock(s,150,.081)
for i in range(14):fx(29.18+i*.017,.12,.024+i*.005,h=22-i)
fx(29.42,.46,.18,h=3,dec=7);knock(29.42,78,.2)
for s in (36,39.6):knock(s,1260,.045)
for s in (41.2,41.53):knock(s,1470,.115)
knock(44.46,202,.24)
with wave.open('sound.wav','wb') as w:
 w.setparams((1,2,R,0,'NONE','NONE'));w.writeframes((np.tanh(a*2.2)*31000).astype('<i2').tobytes())
D={}
for n in ('arrival','child','offer','strike'):
 im=c.imread(n+'.png');h,w=im.shape[:2]
 for i in range(4):
  x=i%2*w//2;y=i//2*h//2
  D[n[0]+str(i)]=im[y+6:y+h//2-6,x+6:x+w//2-6]
for n,p in zip('YSTRBF',['night/yard','ep01/snag','ep01/tea','distance/resolve','distance/breath','ep01/blade']):D[n]=c.imread('../references/'+p+'.png')
W,H=1512,648
# onset in frames, drawing, initial/final field of view, focal point
cuts=[(0,'Y',1,1.13,.75,.5),(60,'a1',1.22,1,.69,.72),(82,'a0',1,1.09,.5,.55),(128,'S',2.5,1.5,.07,.29),(186,'S',1.52,2.85,.98,.42),(228,'B',1.06,1.15,.46,.31),(282,'a2',1,1.09,.26,.36),(329,'c0',1.05,1.19,.3,.8),(357,'a3',1.13,1.04,.63,.54),(384,'c1',1.04,1.17,.23,.83),(432,'o0',1,1.06,.54,.75),(468,'c2',1.04,1.13,.5,.55),(500,'o1',1.16,1.25,.82,.57),(526,'o2',1,1.12,.52,.5),(565,'T',1.14,1,.45,.53),(617,'c3',1.3,1.6,.48,.42),(656,'o3',1,1.09,.41,.49),(682,'a3',1.74,1.77,.64,.55),(692,'s0',1,1.09,.58,.37),(706,'s1',1,1,.5,.5),(709,'s2',1.07,1,.62,.35),(723,'s2',2.05,2.24,.81,.18),(746,'s3',1,1.14,.44,.4),(783,'B',1.05,1.03,.43,.51),(821,'R',1.08,1.19,.53,.36),(862,'s3',2,2.5,.48,.48),(888,'F',1.12,1,.5,.52),(1040,'F',2.3,2.42,.89,.48),(1067,'X',1,1,0,0),(1080,'',0,0,0,0)]
out=sp.Popen('ffmpeg -loglevel error -y -f rawvideo -pix_fmt bgr24 -s 1512x648 -r 24 -i - -i sound.wav -c:v libx264 -preset veryfast -crf 16 -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart ITOKIRI.mp4'.split(),stdin=sp.PIPE)
snow=rng.random((520,4))
for j,(start,n,z0,z1,x,y) in enumerate(cuts[:-1]):
 end=cuts[j+1][0]
 for f in range(start,end):
  u=(f-start)/(end-start);t=f/24
  if n=='X':out.stdin.write(bytes(W*H*3));continue
  im=D[n];h,w=im.shape[:2];z=z0+(z1-z0)*u
  if n=='S':x=(max(0,(u-.28)*.86) if f<186 else min(1,.62+.71*u))
  scale=max(W/w,H/h)*z
  M=np.float32([[scale,0,(W-w*scale)*x],[0,scale,(H-h*scale)*y]])
  img=c.warpAffine(im,M,(W,H))
  if n in ['Y','a0','a1','S','a2','R','B']:
   for i,(sx,sy,r,q) in enumerate(snow):
    X=int((sx*W-t*(25+65*q)+10*math.sin(t+i))%W);V=int((sy*H+t*(31+105*r))%H)
    if n=='a2' and (X>679 or X<95 or V>490 or 355<X<635):continue
    if n in ['B','R'] and i>32:break
    v=int(92+142*q)
    c.line(img,(X,V),(X-int(3*r),V+int(5*r)),(v+15,v,v-15),1+int(q>.87),16)
  if n in ('T','c1','o1','o2'):
   cx,cy={'T':(.44,.34),'c1':(.27,.7),'o1':(.65,.51),'o2':(.53,.43)}[n]
   X,V=M@np.array([cx*w,cy*h,1])
   layer=img.copy()
   for i in range(3):
    pts=[(int(X+19*math.sin(k/32+t*3+i)+k*.14),int(V-k)) for k in range(0,175,3)]
    c.polylines(layer,[np.int32(pts)],False,(234,227,210),4+i*3,16)
   img=c.addWeighted(layer,.095,img,.905,0)
  if f==705:
   c.line(img,(260,620),(1480,15),(255,241,216),[3,16,8,2][f-705],16)
  if 708<=f<723:
   dt=(f-708)/24
   for sx,sy,r,q in snow[:78]:
    c.circle(img,(int(1110+(sx-.34)*dt*1200),int(160+(sy-.57)*dt*880+dt**2*850)),int(1+6*q),(16,9,12),-1,16)
  if n=='F' and f<919:
   k=(f-888)/30
   glint=np.exp(-((np.arange(W)/W-k*1.45+.23)/.076)**2)
   edge=np.minimum(1,np.maximum(0,np.minimum(np.arange(H)-145,503-np.arange(H))/65))
   img=c.add(img,(np.outer(edge,glint)[:,:,None]*[78,142,189]).astype('uint8'))
  if f<17:img=c.convertScaleAbs(img,alpha=f/17)
  out.stdin.write(img.tobytes())
out.stdin.close();assert out.wait()==0

