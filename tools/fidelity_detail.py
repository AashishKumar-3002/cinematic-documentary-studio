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


class Reference:
    """Restore a bounded high-pass layer where a supplied still still matches."""
    def __init__(self, path, size, content, entry):
        from tools import video_reference
        from PIL import ImageOps
        original = video_reference.still(path)
        self.small = ImageOps.fit(original,size,Image.Resampling.LANCZOS).convert("L")
        high = ImageOps.fit(original,content,Image.Resampling.LANCZOS).convert("L")
        self.texture = ImageChops.subtract(high,high.filter(ImageFilter.GaussianBlur(1.3)),offset=128)
        self.texture = self.texture.point([128+max(-10,min(10,round((i-128)*.48))) for i in range(256)])
        self.entry = entry
        self.valid = None

    def apply(self, frame, result):
        luma = frame.convert("L")
        if self.valid is None:
            error = np.abs(np.asarray(luma,dtype=np.float32)-np.asarray(self.small))
            self.valid = float(error.mean())<=22
            self.entry["reference"] = dict(matched=self.valid,mean_error=round(float(error.mean()),2))
        if not self.valid:
            return result
        mask = agreement(luma,self.small,32).resize(result.size,Image.Resampling.BILINEAR)
        enhanced = ImageChops.add(result,self.texture.convert("RGB"),offset=-128)
        return Image.composite(enhanced,result,mask)
