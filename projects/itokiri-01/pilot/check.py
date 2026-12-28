import cv2 as c,numpy as np
v=c.VideoCapture("ITOKIRI.mp4")
ids=[25,70,110,150,204,255,302,339,360,410,455,480,508,540,602,635,664,687,702,706,710,735,759,813,840,877,891,905,927,991,1052,1070]
frames=[]
i=0
while True:
 ok,img=v.read()
 if not ok:break
 if i in ids:frames.append(c.resize(img,(364,156),interpolation=3))
 i+=1
print(i)
assert i==1080
c.imwrite("review.jpg",np.vstack([np.hstack(frames[i:i+4]) for i in range(0,32,4)]))
