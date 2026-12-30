"""Optional offline key art. Keep still-image inference in a short-lived process."""
import os
from pathlib import Path
import sys

from tools.director import check
from tools.video_batch import read, write
from tools.video_characters import digest
from tools.video_keyframes import score

FAMILIES = {"StableDiffusionPipeline": (768, 480), "StableDiffusionXLPipeline": (1024, 640)}


def describe(folder):
    data = read(folder/"model_index.json")
    family = data.get("_class_name")
    check(family in FAMILIES, "Expected a local Diffusers SD or SDXL text-to-image directory")
    for key, value in data.items():
        if isinstance(value, list):
            check(len(value)==2 and value[0] in ("transformers","diffusers","stable_diffusion",None),
                  f"Unsupported model component {key}")
    check(not any(folder.rglob("*.py")), "Custom model scripts are unsupported")
    return family


def device_plan(family,device,vram):
    # Leave room for activations. Offload layers on small discrete GPUs.
    w,h = FAMILIES[family]
    offload = None
    if device=="cuda":
        if vram < 6144:
            offload = "sequential"
            w,h = (768,480) if family=="StableDiffusionXLPipeline" else (640,400)
        elif vram < 12288:
            offload = "model"
    return dict(device=device, width=w, height=h, offload=offload)


def choose(images, folder, seed):
    best = None
    entries = []
    for i,image in enumerate(images):
        check(image is not None, "Image generation returned no frame")
        image = image.convert("RGB")
        gray,value = score(image)
        useful = float(gray.std()) >= 6 and float(((gray<4)|(gray>251)).mean()) < .8
        row = dict(seed=seed+i,usable=useful,score=round(value,4))
        entries.append(row)
        if useful and (best is None or value>best[0]):
            best = (value,i)
            image.save(folder/"reference.png")
    write(folder/"candidates.json",dict(candidates=entries))
    check(best is not None,"No usable key art. Check candidates.json or supply --image")
    return dict(seed=seed+best[1],sha256=digest(folder/"reference.png"),candidates=entries)


def run(job):
    os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1")
    import torch
    import diffusers
    job_data = read(job)
    model = Path(job_data["model"])
    family = describe(model)
    device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    vram = torch.cuda.get_device_properties(0).total_memory >> 20 if device=="cuda" else 0
    setup = device_plan(family,device,vram)
    pipe = getattr(diffusers,family).from_pretrained(str(model),local_files_only=True,
             use_safetensors=True,torch_dtype=torch.float32 if device=="cpu" else torch.float16)
    if setup["offload"]=="sequential":
        pipe.enable_sequential_cpu_offload()
    elif setup["offload"]=="model":
        pipe.enable_model_cpu_offload()
    else:
        pipe.to(device)
    pipe.enable_vae_tiling()
    for spec in job_data["shots"]:
        target = job.parent/spec["id"]
        target.mkdir()
        def samples():
            for i in range(job_data["variants"]):
                generator = torch.Generator(device="cpu").manual_seed(spec["seed"]+i)
                yield pipe(prompt=spec["prompt"],width=setup["width"],height=setup["height"],
                           num_inference_steps=28,guidance_scale=6.5,generator=generator).images[0]
        result = choose(samples(),target,spec["seed"])
        write(target/"art.json",dict(result,setup=setup,model=model.name,family=family,
                                     index_sha256=digest(model/"model_index.json")))


if __name__=="__main__":
    run(Path(sys.argv[1]))
