"""Offline mouth preview worker. Runs in the isolated voice environment."""
import json
import os
import subprocess
import sys

import numpy as np
from PIL import Image

os.environ["OPENVINO_TELEMETRY_OPTOUT"] = "1"


def mel(signal):
    """16 kHz speech to 80 Slaney channels, 80 columns per second."""
    if not signal.size:
        raise ValueError("Missing dialogue")
    signal = np.r_[signal[0], signal[1:]-.97*signal[:-1]]
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(signal,400,mode="reflect"),800)[::200]
    spectrum = np.abs(np.fft.rfft(frames*np.hanning(801)[:-1]))
    step = np.log(6.4)/27
    scale = np.linspace(55*.015,15+np.log(7.6)/step,82)
    hz = np.where(scale<15,scale/.015,1000*np.exp((scale-15)*step))
    gaps = np.diff(hz)[:,None]
    ramps = hz[:,None]-np.arange(401)*20
    banks = np.maximum(0,np.minimum(-ramps[:-2]/gaps[:-1],ramps[2:]/gaps[1:]))
    power = (banks*(2/(hz[2:]-hz[:-2]))[:,None]) @ spectrum.T
    db = 20*np.log10(np.maximum(1e-5,power))-20
    return np.clip(.08*(db+100)-4,-4,4).astype(np.float32)


def network(path):
    import openvino as ov
    core = ov.Core()
    model = core.read_model(path)
    ports = {tuple(d.get_length() if d.is_static else -1 for d in p.partial_shape)[1:]:p.any_name
             for p in model.inputs}
    if len(model.inputs)!=2 or set(ports) != {(6,96,96),(1,80,16)}:
        raise ValueError("Expected a 96px NCHW lip model with a 1x80x16 speech input")
    infer = core.compile_model(model,"CPU",{"INFERENCE_NUM_THREADS":4})
    y,x = np.ogrid[:96,:96]
    feather = np.clip((1-((x-48)/39)**2-((y-70)/22)**2)*3,0,1)
    mask = Image.fromarray((feather*255).astype(np.uint8))

    def sync(crop, audio):
        bgr = np.asarray(crop.resize((96,96)),dtype=np.float32)[:,:,::-1].transpose(2,0,1)/255
        inputs = np.concatenate([bgr,bgr],axis=0)[None]
        inputs[:,:3,48:] = 0
        out = infer({ports[(6,96,96)]:inputs,ports[(1,80,16)]:audio[None,None]})[0]
        if out.shape != (1,3,96,96) or not np.isfinite(out).all() or out.min()<-.1 or out.max()>1.1:
            raise ValueError("Bad face model output")
        rgb = out[0].transpose(1,2,0)[:,:,::-1]
        patch = Image.fromarray(np.clip(rgb*255,0,255).astype(np.uint8))
        crop.paste(patch.resize(crop.size),mask=mask.resize(crop.size))
        return crop
    return sync


def box_at(keys, frame, width, height):
    times = [k[0] for k in keys]
    return tuple(round(size*np.interp(frame,times,[k[j] for k in keys]))
                 for j,size in enumerate((width,height,width,height),1))


def process(job):
    ff = [job["ffmpeg"],"-nostdin","-loglevel","error"]
    width,height = job["size"]
    artists = {}
    sync = network(job["model"]) if job.get("model") else None
    for track in job["tracks"]:
        if "atlas" in track:
            track["sprites"] = {k:Image.open(p).convert("RGBA") for k,p in track["atlas"].items()}
        else:
            raw = subprocess.check_output(ff+["-i",track["wav"],"-ar","16000","-ac","1","-f","f32le","-"])
            track["mel"] = np.pad(mel(np.frombuffer(raw,"<f4")),((0,0),(0,16)),constant_values=-4)
        for i in range(len(track["shapes"])):
            artists[track["start"]+i] = (track,i)

    decode = ff+["-i",job["source"],"-map","0:v:0","-pix_fmt","rgb24","-f","rawvideo","-"]
    encode = ff+["-f","rawvideo","-pix_fmt","rgb24","-s",f"{width}x{height}","-r","24","-i","-",
                 "-i",job["source"],"-map","0:v:0","-map","1:a:0","-c:a","copy","-c:v","libx264",
                 "-pix_fmt","yuv420p","-crf","15","-movflags","+faststart","preview.mp4"]
    changed = set()
    with subprocess.Popen(decode,stdout=subprocess.PIPE) as reader, subprocess.Popen(encode,stdin=subprocess.PIPE) as writer:
        for n in range(job["frames"]):
            buf = reader.stdout.read(width*height*3)
            if len(buf)!=width*height*3:
                raise ValueError("Video ended before the last dialogue frame")
            if n in artists:
                track,i = artists[n]
                image = Image.frombytes("RGB",(width,height),buf)
                box = box_at(track["keys"],i,width,height)
                crop = image.crop(box)
                before = crop.tobytes()
                if "sprites" in track:
                    patch = track["sprites"][track["shapes"][i]].resize(crop.size,Image.Resampling.LANCZOS)
                    crop.paste(patch,mask=patch.getchannel("A"))
                else:
                    first = i*80//24
                    crop = sync(crop,track["mel"][:,first:first+16])
                if crop.tobytes()!=before:
                    changed.add(track["line"])
                image.paste(crop,box)
                buf = image.tobytes()
            writer.stdin.write(buf)
        writer.stdin.close()
        reader.stdout.close()
    if reader.returncode or writer.returncode or len(changed)!=len(job["tracks"]):
        raise ValueError("Failed to decode, encode or modify every selected line")


if __name__ == "__main__":
    process(json.load(sys.stdin.buffer))
