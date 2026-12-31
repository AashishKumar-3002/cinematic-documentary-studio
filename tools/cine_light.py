"""Motivated lighting notes and reusable linear lighting controls."""
from functools import lru_cache
import re

import numpy as np
from PIL import Image, ImageFilter, ImageChops

RIGS = {
    "night": ("Cool moonlit fill, warm local practicals and wet reflected highlights",(-.45,.4,-.65)),
    "sunset": ("Warm low sun from frame right, long shadows and amber atmospheric haze",(.78,.38,-.5)),
    "day": ("Soft skylight from above left with natural contact shadows",(-.45,.85,.2)),
    "studio": ("Large diffused strip light above left, negative fill and a controlled edge reflection",(-.75,.6,.2))
}


def motivation(text, studio, previous=None):
    for rig,pattern in (("night","night|moonlit|midnight|neon"),("sunset","sunset|dawn|sunrise|dusk"),
                        ("day","daylight|noon|midday"),("studio","softbox|studio lighting")):
        if re.search(r"\b("+pattern+r")\b",text,re.I):
            return rig
    return previous or ("studio" if studio in ("ad","marketing") else "day")


def shade(normals, rig):
    key = np.array(RIGS[rig][1])
    return .36+.64*np.maximum(0,np.asarray(normals) @ (key/np.linalg.norm(key)))


@lru_cache(maxsize=12)
def exposure_lut(stops):
    if not -3 <= stops <= 3:
        raise ValueError("Exposure must be within three stops")
    return [min(255,round(i*2**(stops/2.2))) for i in range(256)]*3


def illuminate(image, stops=0, bloom=0):
    if stops:
        image = image.point(exposure_lut(stops))
    if not 0 <= bloom <= 1:
        raise ValueError("Bloom must be between zero and one")
    if bloom:
        small = image.resize((max(1,image.width//5),max(1,image.height//5)))
        highlights = small.point([round(max(0,i-144)*1.85*bloom) for i in range(256)]*3)
        halo = highlights.filter(ImageFilter.GaussianBlur(3)).resize(image.size)
        image = ImageChops.screen(image,halo)
    return image
