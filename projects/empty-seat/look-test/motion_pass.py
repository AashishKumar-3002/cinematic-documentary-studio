"""Register the cels before GPU interpolation; restore the animated guides at export."""
import os
import subprocess
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.interpolate import PchipInterpolator
from scipy.spatial import Delaunay

from cel_pass import WIDTH, HEIGHT, SIZE, X, Y, read_strip, window_shot, smooth
from anime_motion import CAPTIONS, FPS, LENGTHS

ROOT = Path(__file__).resolve().parents[3]
ART = ROOT / ".cache/empty-seat"
OUT = ART / "anime-motion-v4"
ENGINE = ROOT / ".cache/rife/rife-ncnn-vulkan-20221029-windows"
STEPS = 28
# Guide coordinates in the 200 x 356 layout used by the drawing review sheet.
# The far eye collapses toward the bridge as the turn reaches profile.
FACE = [
    [(110,41),(64,88),(85,153),(130,153),(112,178),(110,194),(110,216),(65,179),(24,166),(185,177),(80,243),(146,245),(78,281),(144,281)],
    [(110,41),(63,87),(85,146),(135,145),(114,172),(111,188),(113,212),(66,177),(23,167),(184,174),(79,242),(145,245),(78,282),(143,280)],
    [(111,40),(68,83),(115,131),(153,131),(145,154),(139,171),(135,197),(78,172),(18,163),(181,162),(77,239),(163,230),(65,285),(129,281)],
    [(109,40),(72,81),(145,112),(158,112),(174,129),(167,150),(169,175),(96,163),(9,163),(168,144),(80,232),(164,229),(84,292),(148,288)],
]
HANDS = [
    [(62,103),(167,112),(145,170),(54,158),(73,135),(151,139),(13,190),(174,203),(29,242),(152,266)],
    [(60,112),(160,111),(134,178),(54,165),(75,139),(134,139),(13,189),(181,202),(27,243),(155,265)],
    [(61,103),(156,95),(156,158),(52,161),(70,145),(145,170),(14,192),(177,204),(30,246),(160,287)],
    [(60,116),(158,121),(150,181),(47,174),(65,162),(130,154),(13,204),(175,207),(27,269),(160,284)],
]
GHOST = [
    [(130,47),(117,130),(163,120),(142,147),(150,165),(154,185),(80,203),(95,188)],
    [(96,40),(83,126),(133,119),(119,148),(115,170),(109,191),(159,175),(152,150)],
]
EDGES = [(0,0),(100,0),(199,0),(199,105),(199,205),(199,355),(100,355),
         (0,355),(0,220),(0,105)]


def points(guides):
    return np.float32(guides + EDGES) * ((WIDTH-1)/199, (HEIGHT-1)/355)


def mesh_warp(image, source, dest, triangles):
    mapping = np.dstack((X,Y)).copy()
    for ids in triangles:
        a, b = np.float32(source[ids]), np.float32(dest[ids])
        x,y,w,h = cv2.boundingRect(b)
        w, h = min(WIDTH-x,w), min(HEIGHT-y,h)
        if w<=0 or h<=0:
            continue
        relative = b - np.float32([x,y])
        mask = np.zeros((h,w),np.uint8)
        cv2.fillConvexPoly(mask,np.int32(relative.round()),1)
        yy,xx = np.nonzero(mask)
        mat = cv2.getAffineTransform(relative,a)
        mapping[y+yy,x+xx] = np.column_stack((xx,yy)) @ mat[:,:2].T + mat[:,2]
    return cv2.remap(image,mapping,None,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)


class Transition:
    def __init__(self, label, a, b, guides_a, guides_b):
        self.a, self.b = points(guides_a), points(guides_b)
        self.mid = (self.a+self.b)/2
        self.tris = Delaunay(self.mid).simplices
        self.folder = OUT / label
        inputs, frames = self.folder/"inputs", self.folder/"frames"
        inputs.mkdir(parents=True,exist_ok=True)
        frames.mkdir(exist_ok=True)
        for i,(img,pts) in enumerate(((a,self.a),(b,self.b))):
            cv2.imwrite(str(inputs/f"{i}.png"),mesh_warp(img,pts,self.mid,self.tris))
        subprocess.run([str(ENGINE/"rife-ncnn-vulkan.exe"),"-m","rife-v4.6","-i",str(inputs),
                        "-o",str(frames),"-n",str(STEPS*2),"-f","%03d.png","-j","1:1:2"],
                       cwd=ENGINE, check=True)

    def sample(self,t):
        idx = round(t*STEPS)
        image = cv2.imread(str(self.folder/"frames"/f"{idx+1:03d}.png"))
        return mesh_warp(image,self.mid,(1-t)*self.a+t*self.b,self.tris)


def shot_image(shot,n,poses,transitions,aisle,timing):
    phase = float(timing[shot](n)) if shot in timing else 0
    if shot in (0,2):
        index = min(2,int(phase))
        img = transitions[shot][index].sample(phase-index)
        # A little hair and jacket drag after the head has accelerated.
        if shot == 2:
            delayed = float(timing[2](max(0,n-4)))
            drag = (phase-delayed)*23
            region = np.exp(-((X-95)/93)**2-((Y-380)/166)**2)
            img = cv2.remap(img,X+np.float32(drag)*region,Y,cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_REFLECT_101)
    elif shot == 1:
        img = aisle
    elif n < 43:
        # The window layer follows the same continuous track used in the previous test.
        class Window:
            pass
        window = Window()
        window.poses = poses["ghost"]
        img = window_shot(window,n)
    elif n < 74:
        img = transitions[3][0].sample(float(smooth((n-43)/29)))
    else:
        # A passing window pillar conceals the substitution of the empty reflection.
        right = smooth((n-74)/8)*1.55-.25
        wipe = np.clip((right-X/WIDTH)*18,0,1)[:,:,None]
        pole = np.exp(-((X/WIDTH-right)/.085)**4)[:,:,None]
        img = ((poses["ghost"][3]*(1-wipe)+poses["ghost"][0]*wipe)*(1-pole*.91)).astype(np.uint8)

    t = n / FPS
    length = LENGTHS[shot]
    zoom = 1.027 + (0.038,0.128,0.056,0.059)[shot]*smooth(n/(length-1))
    matrix = cv2.getRotationMatrix2D((WIDTH*.52,HEIGHT*.42),.15*np.sin(2.2*t),zoom)
    matrix[1,2] += 1.1*np.sin(4.8*t)
    img = cv2.warpAffine(img,matrix,SIZE,borderMode=cv2.BORDER_REFLECT_101)
    if shot == 1:
        beam = np.exp(-((X-(-140+800*n/length))/99)**2)
        img = np.clip(img+beam[:,:,None]*np.float32([4,13,22]),0,255).astype(np.uint8)
    return img


def main():
    poses = {s:read_strip(ART/f"anime-cels/{s}.png") for s in ("hands","face","ghost")}
    transitions = {}
    for shot,s,guides,start in [(0,"hands",HANDS,0),(2,"face",FACE,0),(3,"ghost",GHOST,2)]:
        transitions[shot] = [Transition(f"{s}-{i}",poses[s][i+start],poses[s][i+start+1],
                                        a,b) for i,(a,b) in enumerate(zip(guides,guides[1:]))]
    # Settle the head and hands at different speeds. The paper releases on the click.
    timing = {0:PchipInterpolator([0,12,16,20,30,52,59],[0,.85,1,2,2.59,2.97,3]),
              2:PchipInterpolator([0,11,20,31,45,65,77],[0,.43,1,1.54,2.34,2.94,3])}
    aisle = read_strip(ART/"anime-motion/anime-board.png")[1]
    font = ImageFont.truetype(os.environ.get("ANIME_CAPTION_FONT","C:/Windows/Fonts/arialbd.ttf"),29)
    dest = OUT/"empty-seat-v4.mp4"
    args = ["ffmpeg","-v","error","-y","-f","rawvideo","-pixel_format","bgr24","-video_size",
            "540x960","-framerate",str(FPS),"-i","-","-i",str(ART/"anime-motion/mix.wav"),
            "-c:v","libx264","-crf","16","-pix_fmt","yuv420p","-c:a","aac","-b:a","160k",
            "-movflags","+faststart",str(dest.with_suffix(".tmp.mp4"))]
    with subprocess.Popen(args,stdin=subprocess.PIPE) as enc:
        with enc.stdin as pipe:
            for shot,length in enumerate(LENGTHS):
                for n in range(length):
                    img = shot_image(shot,n,poses,transitions,aisle,timing)
                    if shot<3 and 3<=n<=(49,52,63)[shot]:
                        cel = Image.fromarray(cv2.cvtColor(img,cv2.COLOR_BGR2RGB))
                        ImageDraw.Draw(cel).multiline_text((270,795),CAPTIONS[shot],font=font,
                            anchor="mm",align="center",fill="#fff3d9",stroke_width=3,stroke_fill="#101114")
                        img = cv2.cvtColor(np.asarray(cel),cv2.COLOR_RGB2BGR)
                    pipe.write(img.tobytes())
        if enc.wait():
            raise RuntimeError("Encode failed")
    dest.with_suffix(".tmp.mp4").replace(dest)


if __name__ == "__main__":
    main()
