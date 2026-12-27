"""Second animation pass using redrawn contact poses, frame holds and a window matte."""

from pathlib import Path
import os
import subprocess

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from anime_motion import CAPTIONS, FPS, LENGTHS


WIDTH, HEIGHT = 540, 960
SIZE = WIDTH, HEIGHT
Y, X = np.mgrid[:HEIGHT, :WIDTH].astype(np.float32)


def read_strip(path):
    sheet = cv2.imread(str(path))
    if sheet is None:
        raise FileNotFoundError(path)
    h, w = sheet.shape[:2]
    return [cv2.resize(sheet[2:h-2, round(i*w/4)+3:round((i+1)*w/4)-3],
                       SIZE, interpolation=cv2.INTER_LANCZOS4) for i in range(4)]


def smooth(t):
    t = np.clip(t, 0, 1)
    return t*t*(3-2*t)


class Drawings:
    def __init__(self, poses):
        self.poses = poses
        self.flow = {}

    def between(self, a, b, t):
        if t <= 0:
            return self.poses[a]
        if t >= 1:
            return self.poses[b]
        if (a, b) not in self.flow:
            grey = [cv2.cvtColor(self.poses[i], cv2.COLOR_BGR2GRAY) for i in (a, b)]
            solver = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
            self.flow[a, b] = (solver.calc(*grey, None), solver.calc(*grey[::-1], None))
        forward, back = self.flow[a, b]
        first = cv2.remap(self.poses[a], X-t*forward[:,:,0], Y-t*forward[:,:,1],
                          cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        second = cv2.remap(self.poses[b], X-(1-t)*back[:,:,0], Y-(1-t)*back[:,:,1],
                           cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        # Expose one warped drawing per frame to keep a single ink contour.
        return first if t < 0.5 else second

    def expose(self, key, transitions):
        for a, (start, end) in enumerate(transitions):
            if key < end:
                return self.between(a, a+1, smooth((key-start)/(end-start)))
        return self.poses[-1]


def window_shot(drawings, frame):
    clean, _, leaning, _ = drawings.poses
    if frame < 46:
        # Move the drawn head and wrist independently of the seat and window.
        shape = np.array([(1,.12),(.76,.12),(.55,.16),(.42,.22),(.34,.34),
                          (.35,.48),(.46,.53),(.55,.54),(.49,.57),(.44,.55),
                          (.38,.57),(.34,.66),(.35,.69),(1,.69)])
        matte = np.zeros((HEIGHT, WIDTH), np.uint8)
        cv2.fillPoly(matte, [(shape*SIZE).astype(np.int32)], 255)
        matte = cv2.GaussianBlur(matte, (0,0), 5)
        shift = round(WIDTH*.76*(1-smooth((frame-4)/38)))
        matrix = np.float32([[1,0,shift],[0,1,0]])
        layer = cv2.warpAffine(leaning, matrix, SIZE)
        alpha = cv2.warpAffine(matte, matrix, SIZE).astype(np.float32) / 255
        return (clean*(1-alpha[:,:,None])+layer*alpha[:,:,None]).astype(np.uint8)
    if frame >= 72:
        return clean
    return drawings.between(2, 3, smooth((frame-46)/12))


def shoot(hands, face, ghost, aisle, shot, n):
    key = n//2*2
    if shot == 0:
        # The snap uses a single exposure change exactly on the foley attack.
        img = hands.expose(key, [(0,14),(17,18),(23,43)])
        shock = np.exp(-max(0, n-18)/5) if n >= 18 else 0
        zoom, lift = 1.035 + 0.055*shock + 0.025*n/60, 7*shock
    elif shot == 1:
        t = n/66
        lamp = np.exp(-((X-(-110+780*t))/85)**2)
        img = np.clip(aisle + lamp[:,:,None]*np.array([3,11,20]), 0, 255).astype(np.uint8)
        zoom, lift = 1.045 + .125*smooth(t), -9*t
    elif shot == 2:
        img = face.expose(key, [(3,11),(22,32),(38,46)])
        zoom, lift = 1.024 + .046*smooth(n/70), 0
    else:
        img = window_shot(ghost, key)
        zoom, lift = 1.013 + .032*smooth(n/64), 0
    matrix = cv2.getRotationMatrix2D((WIDTH*.50, HEIGHT*.43), 0, zoom)
    matrix[1,2] += lift
    return cv2.warpAffine(img, matrix, SIZE, borderMode=cv2.BORDER_REPLICATE)


def main():
    root = Path(__file__).resolve().parents[3] / ".cache/empty-seat"
    folder = root / "anime-cels"
    drawings = [Drawings(read_strip(folder/f"{name}.png")) for name in ("hands","face","ghost")]
    aisle = read_strip(root/"anime-motion/anime-board.png")[1]
    font = ImageFont.truetype(os.environ.get("ANIME_CAPTION_FONT","C:/Windows/Fonts/arialbd.ttf"),29)
    temp = folder/"cel-preview.mp4"
    cmd = ["ffmpeg","-v","error","-y","-f","rawvideo","-pixel_format","bgr24",
           "-video_size","540x960","-framerate",str(FPS),"-i","-","-i",str(root/"anime-motion/mix.wav"),
           "-c:v","libx264","-crf","16","-pix_fmt","yuv420p","-c:a","aac","-b:a","160k",
           "-movflags","+faststart",str(temp)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as enc:
        with enc.stdin as pipe:
            for shot, length in enumerate(LENGTHS):
                for n in range(length):
                    img = shoot(*drawings, aisle, shot, n)
                    if shot < 3 and 3 <= n <= (49,52,63)[shot]:
                        pil = Image.fromarray(cv2.cvtColor(img,cv2.COLOR_BGR2RGB))
                        ImageDraw.Draw(pil).multiline_text((270,795),CAPTIONS[shot],font=font,
                            anchor="mm",align="center",fill="#fff3d9",stroke_width=3,stroke_fill="#101114")
                        img = cv2.cvtColor(np.asarray(pil),cv2.COLOR_RGB2BGR)
                    pipe.write(img.tobytes())
        if enc.wait():
            raise RuntimeError("FFmpeg failed to encode the cel pass")
    temp.replace(folder/"empty-seat-anime-v3.mp4")


if __name__ == "__main__":
    main()
