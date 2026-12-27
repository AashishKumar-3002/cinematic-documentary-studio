"""Image-to-geometry adapters for isolated model environments."""
import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEIGHTS = ROOT / ".cache/video-tools/weights"


def relief(args):
    """Extrude an alpha mask into a closed, flat-sided mesh using only PIL and trimesh."""
    from PIL import Image
    import trimesh

    image = Image.open(args.input).convert("RGBA")
    image.thumbnail((args.size, args.size))
    alpha = image.getchannel("A")
    if alpha.getextrema()[0] == 255 or alpha.getextrema()[1] < 128:
        raise ValueError("Use an object with a transparent background and an opaque interior.")
    width, height = image.size
    scale = max(width, height)
    vertices, faces, colors, lookup = [], [], [], {}

    def solid(x, y):
        return 0 <= x < width and 0 <= y < height and alpha.getpixel((x, y)) >= 128

    def vertex(x, y, z):
        key = (x, y, z)
        if key not in lookup:
            lookup[key] = len(vertices)
            vertices.append(((x - width/2)/scale, z * args.depth, (height/2 - y)/scale))
        return lookup[key]

    def quad(a, b, c, d):
        faces.extend(((a,b,c), (a,c,d)))
        colors.extend([color, color])

    for y in range(height):
        for x in range(width):
            if not solid(x,y):
                continue
            color = (*image.getpixel((x,y))[:3],255)
            corners = [(x,y),(x+1,y),(x+1,y+1),(x,y+1)]
            front, back = [[vertex(i,j,z) for i,j in corners] for z in (0,1)]
            quad(*front[::-1])
            quad(*back)
            for i,(dx,dy) in enumerate(((0,-1),(1,0),(0,1),(-1,0))):
                if not solid(x+dx,y+dy):
                    j = (i+1)%4
                    quad(front[i], front[j], back[j], back[i])
    mesh = trimesh.Trimesh(vertices, faces, face_colors=colors, process=False)
    if not mesh.is_volume:
        raise ValueError("Check the alpha mask for diagonally touching islands and remove specks.")
    mesh.export(args.output)
    print(f"Relief: {len(mesh.faces)} triangles, closed volume")


def reconstruct(args, device):
    import numpy as np
    import trimesh
    from mapanything.models import MapAnything
    from mapanything.utils.image import load_images
    path = WEIGHTS / "facebook/map-anything-apache"
    source = str(path) if (path / "model.safetensors").exists() else "facebook/map-anything-apache"
    views = load_images(str(args.input), resize_mode="square", size=args.size)
    if len(views)<2:
        raise ValueError("Use at least two overlapping photographs of the same stationary scene")
    model = MapAnything.from_pretrained(source).eval().to(device)
    predictions = model.infer(views, memory_efficient_inference=True, minibatch_size=1,
                              use_amp=device=="cuda", amp_dtype="fp16", apply_mask=True)
    points, colors = [], []
    for result in predictions:
        xyz = result["pts3d"].detach().float().cpu().numpy().reshape(-1,3)
        rgb = result["img_no_norm"].detach().float().cpu().numpy().reshape(-1,3)
        mask = result["mask"].detach().cpu().numpy().reshape(-1).astype(bool) & np.isfinite(xyz).all(axis=1)
        points.extend(xyz[mask])
        colors.extend((rgb[mask].clip(0,1)*255).astype("uint8"))
    if not points:
        raise ValueError("No valid geometry. Check overlap, focus and scene motion.")
    trimesh.PointCloud(points,colors=colors).export(args.output)


def cpu_shape_pipeline(repo, subfolder, precision):
    """Map checkpoint tensors directly onto empty parameters to avoid duplicate CPU weights."""
    from contextlib import nullcontext
    import yaml
    from accelerate import init_empty_weights
    from safetensors.torch import load_file
    from hy3dgen.shapegen.pipelines import Hunyuan3DDiTFlowMatchingPipeline, instantiate_from_config
    from hy3dgen.shapegen.utils import smart_load_model

    config_file, weights = smart_load_model(repo, subfolder, True, "fp16")
    config = yaml.safe_load(Path(config_file).read_text(encoding="utf-8"))
    state = load_file(weights, device="cpu")
    components = {}
    for name in ("model", "vae", "conditioner"):
        # Upstream omits the unused VAE encoder weights. Keep its initialized defaults.
        context = nullcontext() if name == "vae" else init_empty_weights(include_buffers=False)
        with context:
            module = instantiate_from_config(config[name])
        prefix = name + "."
        values = {k[len(prefix):]: v for k,v in state.items() if k.startswith(prefix)}
        module.load_state_dict(values, strict=name!="vae", assign=True)
        if any(p.is_meta for p in module.parameters()):
            raise ValueError("Incomplete checkpoint for " + name)
        components[name] = module.eval()
    return Hunyuan3DDiTFlowMatchingPipeline(**components,
        image_processor=instantiate_from_config(config["image_processor"]),
        scheduler=instantiate_from_config(config["scheduler"]), device="cpu", dtype=precision)


def shape(args, device):
    from PIL import Image
    from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline
    image = Image.open(args.input)
    if image.mode!="RGBA" or image.getchannel("A").getextrema()[0]==255:
        raise ValueError("Supply a PNG cutout with a transparent background")
    precision = torch.float32 if args.precision == "fp32" else torch.float16
    full = args.variant == "full" or (args.variant == "auto" and device == "cuda" and
                                     torch.cuda.get_device_properties(0).total_memory >= 6 * 1024**3)
    repo = "tencent/Hunyuan3D-2" if full else "tencent/Hunyuan3D-2mini"
    subfolder = "hunyuan3d-dit-v2-0" if full else "hunyuan3d-dit-v2-mini"
    started = time.perf_counter()
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
        print(f"CUDA {torch.version.cuda} / {torch.cuda.get_device_name(0)} / {precision}", flush=True)
    if device == "cpu" or args.offload:
        pipe = cpu_shape_pipeline(repo, subfolder, precision)
    else:
        pipe = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
            repo, subfolder=subfolder, device=device, dtype=precision)
    if args.offload:
        if device != "cuda" or precision != torch.float16:
            raise ValueError("Offloading requires CUDA and FP16")
        # Pinned Hunyuan pipelines lack the components property their offload helper expects.
        # Stage the modules directly and keep the DiT resident across sampling steps.
        active = [None]
        def stage(module, inputs):
            if module is active[0]:
                return
            if active[0] is not None:
                active[0].to("cpu")
                torch.cuda.empty_cache()
            module.to("cuda:0")
            active[0] = module
        # The upstream pipeline reads this attribute directly when creating latents.
        pipe.device = torch.device("cuda:0")
        for label in ("conditioner", "model", "vae"):
            def report(module, inputs, name=label):
                if next(module.parameters()).device.type != "cuda":
                    raise RuntimeError(f"{name} failed to move to CUDA")
                print(f"{name} on CUDA after {time.perf_counter()-started:.1f}s", flush=True)
            getattr(pipe,label).register_forward_pre_hook(stage)
            getattr(pipe,label).register_forward_pre_hook(report)
    mesh = pipe(image=image, num_inference_steps=args.steps, octree_resolution=args.size,
                num_chunks=2048, generator=torch.Generator(device=device).manual_seed(args.seed),
                output_type="trimesh")[0]
    if mesh is None or not len(mesh.faces):
        raise ValueError("No surface extracted. Use a larger object and increase steps or resolution.")
    mesh.export(args.output)
    print(f"{len(mesh.vertices)} vertices, {len(mesh.faces)} faces in {time.perf_counter()-started:.1f}s")
    if device == "cuda":
        print(f"CUDA peak allocated {torch.cuda.max_memory_allocated()/2**20:.1f} MiB, "
              f"reserved {torch.cuda.max_memory_reserved()/2**20:.1f} MiB")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode",choices=["map","shape","relief"])
    cli.add_argument("input",type=Path)
    cli.add_argument("output",type=Path)
    cli.add_argument("--size",type=int)
    cli.add_argument("--depth",type=float,default=0.12)
    cli.add_argument("--variant", choices=["auto", "mini", "full"], default="auto")
    cli.add_argument("--precision", choices=["fp16", "fp32"], default="fp16")
    cli.add_argument("--steps",type=int,default=24)
    cli.add_argument("--seed",type=int,default=12345)
    cli.add_argument("--offload", action="store_true")
    cli.add_argument("--device",choices=["cpu","cuda"],default="cpu")
    a=cli.parse_args()
    a.size=a.size or (224 if a.mode=="map" else 192)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    if a.mode == "relief":
        if not 1 <= a.size <= 512 or not 0 < a.depth <= 2:
            cli.error("Use a size of 1 to 512 and positive depth up to 2")
        relief(a)
        sys.exit(0)
    import torch
    with torch.inference_mode():
        (reconstruct if a.mode=="map" else shape)(a,a.device)
