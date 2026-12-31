"""Per-channel black, mid and white anchors for RGB display-referred material."""
from functools import lru_cache
from tools.cine_light import illuminate

LOOKS = {
    "neutral": ((0,128,255),)*3,
    "moon": ((3,121,255),(7,133,246),(15,146,227)),
    "amber": ((9,145,255),(6,127,247),(13,107,219)),
    "jewel": ((1,136,255),(4,132,253),(8,125,243)),
}


@lru_cache(maxsize=len(LOOKS))
def curve(look):
    lut = []
    for lo,mid,hi in LOOKS[look]:
        for v in range(256):
            lut.append(round(lo+(mid-lo)*v/128 if v<=128 else mid+(hi-mid)*(v-128)/127))
    return lut


def grade(im, settings):
    out = illuminate(im,settings.get("exposure",0),settings.get("bloom",0))
    return out.point(curve(settings.get("look","neutral")))
