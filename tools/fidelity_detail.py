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
    """Restore a bounded high-pass layer where the opening image remains aligned."""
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


def boxes(entries, count):
    from tools.video_characters import box
    result = {}
    for entry in entries:
        n,_,values = entry.partition("=")
        if not n.isdecimal() or not 1 <= int(n) <= count:
            raise ValueError("Use --detail-box N=L,T,R,B for a shot in this edit")
        result.setdefault(int(n),[]).append(box([float(v) for v in values.split(",")]))
    return result


class Regions:
    def __init__(self, bounds, detector, entry):
        self.bounds = bounds
        self.detector = detector
        self.entry = entry
        self.tracks = []
        entry.update(detail_frames=0, lost_regions=0)

    def locate(self, frame):
        if self.detector:
            from tools.production_motion import landmarks
            points = landmarks(frame,self.detector)
            if points:
                for point,radius in [(0,.085),(15,.055),(16,.055)]:
                    x,y = points[point]
                    if 0<x<1 and 0<y<1:
                        yield x-radius,y-radius,x+radius,y+radius
        if not self.bounds:
            return
        from tools.video_continuity import track
        from tools.video_reference import thumbnail
        rgb = thumbnail(frame)
        if not self.tracks:
            for left,top,right,bottom in self.bounds:
                x,y = round(left*96),round(top*54)
                self.tracks.append([rgb[y:round(bottom*54),x:round(right*96)],x,y])
        for record in self.tracks:
            patch,x,y = record
            h,w = patch.shape[:2]
            error,u,v = track(patch,rgb,x,y,6)
            if error>22 or patch.mean(axis=2).std()<4:
                self.entry["lost_regions"] += 1
                continue
            record[1:] = [u,v]
            yield u/96,v/54,(u+w)/96,(v+h)/54

    def apply(self, frame, result):
        from PIL import ImageDraw
        bounds = list(self.locate(frame))
        if not bounds:
            return result
        self.entry["detail_frames"] += 1
        mask = Image.new("L",result.size)
        draw = ImageDraw.Draw(mask)
        for left,top,right,bottom in bounds:
            draw.ellipse((left*result.width,top*result.height,right*result.width,bottom*result.height),255)
        # Refine visible contours only. Avoid identity synthesis or invented fingers.
        sharp = result.filter(ImageFilter.UnsharpMask(radius=1.6,percent=48,threshold=3))
        return Image.composite(sharp,result,mask.filter(ImageFilter.GaussianBlur(8)))

def blend(base, restored, strength):
    """Prefer the model on outlines but retain faint texture it smooths away."""
    # A low-contrast detail such as rain can disappear in otherwise smooth sky.
    def ridge(image):
        luma = image.convert("L")
        return ImageChops.difference(luma,luma.filter(ImageFilter.GaussianBlur(2)))
    lost = ImageChops.subtract(ridge(base),ridge(restored))
    mask = lost.point([min(125,i*25) for i in range(256)]).filter(ImageFilter.GaussianBlur(1.5))
    return Image.composite(base,Image.blend(base,restored,strength),mask)
