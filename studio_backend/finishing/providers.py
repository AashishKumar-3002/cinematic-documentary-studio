"""Reusable execution interfaces: frame restorers, video workflows and interpolators."""
import copy
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import time
from urllib.parse import urlencode
from uuid import uuid4

from PIL import Image
from . import media
from .catalog import ROOT, digest
from tools.studio_runtime import find_tool, frame_passthrough


def admission(row):
    data=row.get("workflow")
    if not data:
        return
    from tools.ltx_resources import snapshot
    mem=snapshot("mps" if data["device"]=="mps" else "cpu")
    budget=mem["kernel_available_mib"] if data["device"]=="mps" and mem["pressure"]=="normal" and mem["kernel_available_mib"] is not None else mem["available_mib"]
    if mem["pressure"] in ("warning","critical") or budget<data["min_ram_mib"]:
        raise ValueError("Insufficient current memory for workflow; free memory or choose a lighter provider")
    if data["device"]=="cuda":
        from tools.shot_engines import hardware
        if max((g.get("free_mb",0) for g in hardware(ROOT)["gpu"]),default=0)<data["min_vram_mib"]:
            raise ValueError("Insufficient free CUDA memory for registered workflow")


def frames_worker(argv):
    """Run existing, revision-locked Real-ESRGAN in the provisioned torch runtime."""
    from tools import fidelity_models as fm
    source,out,style,width,height=argv
    session=fm.Restorer(style,fm.weights(style,False))
    folder=Path(out)
    folder.mkdir()
    for n,path in enumerate(media.frame_paths(Path(source))):
        original=media.read(path)
        restored=session(original)
        restored.resize((int(width),int(height)),Image.Resampling.LANCZOS).save(folder/f"{n:08d}.png")


def comfy(data,source,output,content,rate,count):
    from studio_backend.adapters.comfy import request
    # Only a trusted local workflow, no user-provided graph or URL.
    if source.stat().st_size>128<<20:
        raise ValueError("Workflow window exceeds 128 MiB upload limit; use shorter windows")
    name=uuid4().hex+".mp4"
    boundary=uuid4().hex
    head=(f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\n'
          'Content-Type: video/mp4\r\n\r\n').encode()
    body=head+source.read_bytes()+f"\r\n--{boundary}--\r\n".encode()
    uploaded=request("/upload/image",body,"multipart/form-data; boundary="+boundary)
    if uploaded.get("name")!=name or uploaded.get("subfolder","") or uploaded.get("type","input")!="input":
        raise ValueError("Unexpected local workflow upload")
    graph=copy.deepcopy(data["graph"])
    values=dict(video=name,width=content[0],height=content[1],fps=float(rate),frames=count)
    for key,(node,field) in data["bindings"].items():
        graph[node]["inputs"][field]=values[key]
    token=request("/prompt",json.dumps({"prompt":graph}).encode())["prompt_id"]
    import re
    if not re.fullmatch(r"[A-Za-z0-9_-]+",token):
        raise ValueError("Invalid local workflow job id")
    deadline=time.monotonic()+3600
    while time.monotonic()<deadline:
        result=request("/history/"+token).get(token)
        if result:
            break
        time.sleep(1)
    else:
        raise ValueError("Local workflow timed out")
    if result["status"]["status_str"]!="success":
        raise ValueError("Local workflow reported failure")
    group=result["outputs"][data["output"]]
    files=[x for k in ("videos","gifs","images") for x in group.get(k,[])
           if x["filename"].lower().endswith(".mp4") and x["type"]=="output"]
    if len(files)!=1:
        raise ValueError("Workflow must output exactly one MP4")
    request("/view?"+urlencode({k:files[0][k] for k in ("filename","subfolder","type")}),output=output)


class CLIExecutionError(ValueError):
    """Only recognize explicit accelerator OOM errors from a failed CLI."""
    def __init__(self,code,tail):
        super().__init__(f"Registered CLI failed (exit {code}): "+tail)
        # Match exception lines, not routine memory statistics or advisory warnings.
        errors=re.findall(r"(?m)^\s*(?:[\w.]+(?:Error|Exception)|RuntimeError):\s*(.*)$",tail)
        self.oom=bool(errors and re.search(r"\b(?:MPS backend|CUDA) out of memory\b",errors[-1],re.I))


def cli(data,source,output,content,rate,count):
    # Only owner-local, reviewed manifests can specify commands; never shell expansion.
    for path,sha in data.get("weight_hashes",{}).items():
        if digest(path)!=sha:
            raise ValueError("CLI weight changed; repeat owner setup")
    raw=output.parent/"cli-result.mp4"
    values=dict(input=str(source.absolute()),output=str(raw.absolute()),width=content[0],
                height=content[1],short_edge=min(content),long_edge=max(content),fps=str(rate),frames=count)
    argv=[a.format_map(values) for a in data["argv"]]
    env=dict(os.environ,**data.get("env",{}))
    env.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1")
    env["PATH"]=str(Path(find_tool("ffmpeg")).absolute().parent)+os.pathsep+env.get("PATH","")
    command=[str(Path(data[k]).expanduser().absolute()) for k in ("python","script")]
    # Keep each invocation separate (restoration and interpolation can share a window).
    # Unbuffered Python output makes the current window observable while it runs.
    log_path=output.parent/(output.stem+".cli.log")
    env["PYTHONUNBUFFERED"]="1"
    def tail():
        with log_path.open("rb") as log:
            log.seek(max(0,log.seek(0,2)-4000))
            return log.read().decode(errors="replace").strip()
    try:
        with log_path.open("wb") as log:
            p=subprocess.run([*command,*argv],cwd=Path(data["cwd"]).expanduser(),env=env,
                             stdout=log,stderr=subprocess.STDOUT,timeout=3600)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Registered CLI timed out after 3600 seconds: "+tail()) from exc
    except OSError as exc:
        raise ValueError(f"Registered CLI could not start: {exc}") from exc
    if p.returncode:
        raise CLIExecutionError(p.returncode,tail())
    if not raw.is_file():
        raise ValueError("Registered CLI exited successfully without an output video: "+tail())
    actual=media.info(raw)
    from fractions import Fraction
    w,h=actual["size"]
    # Permit only minor codec/geometry rounding. Never disguise missing/extra frames.
    if actual["frames"]!=count or abs(float(Fraction(actual["fps"])/rate)-1)>.0005 or (
            abs(w-content[0])>16 or abs(h-content[1])>16 or
            abs((w/h)/(content[0]/content[1])-1)>.02):
        raise ValueError("CLI output violated requested geometry, cadence or count")
    if actual["size"]==list(content) and actual["fps"]==str(rate):
        raw.rename(output)
    else:
        frames=output.parent/"cli-conformed"
        for path in media.extract(raw,actual,0,count,frames):
            if actual["size"]!=list(content):
                media.read(path).resize(content,Image.Resampling.LANCZOS).save(path)
        media.sequence(frames,rate,output,count)


def workflow(row,source,output,content,rate,count):
    admission(row)
    data=row["workflow"]
    if data["runtime"]=="comfy":
        comfy(data,source,output,content,rate,count)
    elif data["runtime"]=="cli":
        cli(data,source,output,content,rate,count)
    else:
        job=output.parent/"request.json"
        job.write_text(json.dumps(dict(input=str(source),output=str(output),width=content[0],height=content[1],
                                        fps=str(rate),frames=count)))
        media.run(Path(data["python"]).expanduser(),Path(data["script"]).expanduser(),job,timeout=3600)
    info=media.info(output)
    if info["frames"]!=count or info["fps"]!=str(rate) or info["size"]!=list(content):
        raise ValueError("Workflow violated frame count, rate or requested content size")
    return info


def restore(row,paths,folder,content,rate,style):
    if row["id"]=="lanczos":
        return paths
    runtime=row["runtime"]
    out=folder/"restored"
    if runtime=="torch-frames":
        media.run(row["python"],"-m","studio_backend.finishing","_frames",paths[0].parent,out,style,*content,timeout=3600)
    elif runtime=="ncnn-frames":
        out.mkdir()
        media.run(row["binary"],"-i",paths[0].parent,"-o",out,"-m",row["models"],"-n",row["model"],
                  "-s","4","-t","128","-f","png","-j","1:1:1",timeout=3600)
    elif runtime=="local-workflow":
        # Context windows are loss-minimized CFR video, not isolated images.
        clip=folder/"window.mp4"
        media.sequence(paths[0].parent,rate,clip,len(paths))
        rendered=folder/"workflow.mp4"
        info=workflow(row,clip,rendered,content,rate,len(paths))
        return media.extract(rendered,info,0,len(paths),out)
    else:
        raise ValueError("Unknown restoration execution interface")
    output=media.frame_paths(out)
    if len(output)!=len(paths):
        raise ValueError("Restorer changed frame count")
    # Standardize only after verifying actual aspect; never stretch a mismatch.
    for src,dst in zip(paths,output):
        original,im=media.read(src),media.read(dst)
        if abs(original.width/original.height-im.width/im.height)>.025*max(1,original.width/original.height):
            raise ValueError("Restorer changed aspect ratio")
        if im.size!=content:
            im.resize(content,Image.Resampling.LANCZOS).save(dst)
    return output


def interpolate(row,paths,folder,factor,rate):
    """Return a dense integer grid; source anchors always come from original frames."""
    if row["id"]=="preserve" or factor==1 or len(paths)==1:
        return None
    src=folder/"motion-input"
    out=folder/"motion-output"
    src.mkdir()
    for n,p in enumerate(paths):
        shutil.copyfile(p,src/f"{n:08d}.png")
    if row["runtime"]=="local-workflow":
        clip=folder/"motion-window.mp4"
        media.sequence(src,rate,clip,len(paths))
        rendered=folder/"motion-workflow.mp4"
        size=media.read(paths[0]).size
        info=workflow(row,clip,rendered,size,rate*factor,len(paths)*factor)
        return media.extract(rendered,info,0,info["frames"],out)
    out.mkdir()
    if row["runtime"]=="ncnn-interpolation":
        media.run(row["binary"],"-i",src,"-o",out,"-m",row["models"],"-n",len(paths)*factor,
                  "-f","%08d.png","-j","1:1:1",timeout=3600)
    elif row["id"]=="optical-flow":
        media.ff("-framerate","24","-start_number","0","-i",src/"%08d.png",
                 "-vf",f"tpad=stop_mode=clone:stop=3,minterpolate=fps={24*factor}:mi_mode=mci:mc_mode=aobmc:vsbmc=1:scd=fdiff",
                 "-frames:v",len(paths)*factor,"-start_number","0",out/"%08d.png",timeout=3600)
    else:
        raise ValueError("Unknown interpolation execution interface")
    result=media.frame_paths(out)
    if len(result)!=len(paths)*factor:
        raise ValueError("Interpolator returned the wrong number of frames")
    return result
