"""Small pinned Real-ESRGAN models. No repository code is downloaded or executed."""
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from urllib.request import urlopen

from tools.director import check

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT/"generation/enhancement.lock.json").read_text(encoding="utf8"))


def family(style):
    return "anime" if style in ("anime", "illustration") else "general"


def destination(style):
    cache = Path(os.getenv("STUDIO_ENHANCE_ROOT", ROOT/".cache"/"enhancement")).expanduser()
    return cache / LOCK[family(style)]["file"]


def verified(data, spec):
    return len(data) == spec["bytes"] and hashlib.sha256(data).hexdigest() == spec["sha256"]


def weights(style, install=False):
    spec = LOCK[family(style)]
    path = destination(style)
    check(not path.is_symlink(), "Unexpected linked enhancement checkpoint")
    if path.exists():
        check(path.is_file() and path.stat().st_size == spec["bytes"],
              f"Invalid enhancement file length. Move {path} aside and install again.")
        data = path.read_bytes()
        check(verified(data, spec), f"Checksum mismatch. Move {path} aside and install again.")
        return data
    if not install:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    url = LOCK["release"] + spec["file"]
    print(f"Installing {spec['file']} ({spec['bytes']} bytes) from {url}", flush=True)
    with urlopen(url, timeout=90) as response:
        check(response.geturl().startswith("https://"), "Insecure model redirect")
        data = response.read(spec["bytes"]+1)
    check(verified(data,spec), "Incorrect model bytes. Installation cancelled.")
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        name = Path(tmp.name)
        tmp.write(data)
    try:
        os.replace(name, path)
    finally:
        name.unlink(missing_ok=True)
    return data


class Restorer:
    """SRVGGNetCompact x4. A tile includes the entire convolution receptive field."""
    def __init__(self, style, data, device="auto"):
        import torch
        from torch import nn
        spec = LOCK[family(style)]
        check(verified(data,spec), "Unverified restoration weights")
        if device=="auto":
            device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
        check(device=="cpu" or (device=="cuda" and torch.cuda.is_available())
              or (device=="mps" and torch.backends.mps.is_available()),
              f"Requested enhancement device {device} unavailable. Use --enhance-device auto")
        self.device = device
        self.tile = 256 if device=="cuda" else 384 if device=="mps" else 320
        self.halo = spec["depth"]+2
        layers = []
        for i in range(self.halo-1):
            layers.extend([nn.Conv2d(64 if i else 3,64,3,padding=1),nn.PReLU(64)])
        layers.append(nn.Conv2d(64,48,3,padding=1))
        model = nn.Sequential(*layers)
        params = torch.load(io.BytesIO(data),map_location="cpu",weights_only=True)["params"]
        model.load_state_dict({key.removeprefix("body."):value for key,value in params.items()})
        if device=="cpu":
            torch.set_num_threads(min(6,torch.get_num_threads()))
            model.to(memory_format=torch.channels_last)
        self.model = model.eval().to(device)
        if device=="cuda":
            self.model.half()
        self.info = dict(model=spec["file"],sha256=spec["sha256"],device=device,tile=self.tile,
                         family=family(style),retries=0)

    def _render(self, image):
        import numpy as np
        import torch
        from torch.nn import functional as fn
        from PIL import Image
        w,h = image.size
        result = Image.new("RGB",(4*w,4*h))
        with torch.inference_mode():
            for top in range(0,h,self.tile):
                for left in range(0,w,self.tile):
                    x,y = max(0,left-self.halo),max(0,top-self.halo)
                    end = min(w,left+self.tile),min(h,top+self.tile)
                    part = image.crop((x,y,min(w,end[0]+self.halo),min(h,end[1]+self.halo)))
                    src = torch.from_numpy(np.array(part)).permute(2,0,1).unsqueeze(0)
                    src = src.to(self.device,dtype=next(self.model.parameters()).dtype)/255
                    out = fn.pixel_shuffle(self.model(src),4) + fn.interpolate(src,scale_factor=4,mode="nearest")
                    out = out[0,:,4*(top-y):4*(end[1]-y),4*(left-x):4*(end[0]-x)]
                    check(bool(torch.isfinite(out).all().item()),"Non-finite restoration output")
                    rgb = (out.clamp(0,1)*255).round().byte().permute(1,2,0).contiguous().cpu().numpy()
                    result.paste(Image.fromarray(rgb),(4*left,4*top))
        return result

    def __call__(self, image):
        while True:
            try:
                return self._render(image)
            except RuntimeError as exc:
                if "out of memory" not in str(exc).lower() or self.tile<=64:
                    raise
                self.tile = max(64,self.tile//2)
                self.info.update(tile=self.tile,retries=self.info["retries"]+1)
