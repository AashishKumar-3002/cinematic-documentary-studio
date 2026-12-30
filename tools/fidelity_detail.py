"""Gate high-frequency corrections by local agreement with source pixels."""
import numpy as np
from PIL import Image, ImageChops, ImageFilter


def agreement(current, previous, limit):
    # Operate on native luma, dilate changes to protect edges and occlusions.
    diff = ImageChops.difference(current,previous).filter(ImageFilter.MaxFilter(3))
    return diff.point([round(255*max(0,1-v/limit)**2) for v in range(256)])


class Stabilize:
    def __init__(self):
        self.previous = None

    def apply(self, source, base, result):
        # Only filter the small enhancement residual. Never average subject pixels.
        luma = source.convert("L")
        residual = ImageChops.subtract(result,base,offset=128)
        if self.previous is not None:
            old,detail = self.previous
            mask = agreement(luma,old,12).resize(base.size,Image.Resampling.BILINEAR)
            residual = Image.composite(Image.blend(residual,detail,.38),residual,mask)
            result = ImageChops.add(base,residual,offset=-128)
        self.previous = luma,residual
        return result
