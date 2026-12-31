"""Direct neural quality profiles; a compatibility pin is not production evidence."""
from tools.ltx_resources import capacity, readiness, wait_for_memory, snapshot

# The publisher's modern single-transformer Wan example uses 1280x704,
# 50 steps and CFG 5.0. This is an experimental production candidate,
# not a measured memory or aesthetic guarantee.
WAN_PRODUCTION_SIZE = [1280, 704]
WAN_NEGATIVE = ("unintended motion smear, out-of-focus main subject, blurry fine details, "
                "warped geometry, changing object identity, temporal flicker, "
                "malformed anatomy, compression artifacts")


def modern_wan(recipe):
    # Admission in video_catalog uses the verified expand_timesteps layout,
    # not a repository name. Older Wan recipes do not have this geometry.
    return bool(recipe and recipe.get("adapter") == "wan"
                and recipe.get("preview_size") == [832, 480])


def production_profile(recipe, system, frames):
    if not 9 <= frames <= 121 or frames % 8 != 1:
        raise ValueError("Production supports 9–121 frames, 8k+1")
    device = system["device"]
    if not recipe or device not in recipe.get("devices", {}):
        raise ValueError("No compatible production recipe for this device")
    host, gpu = recipe["devices"][device]
    ram = system.get("memory_gib", 0) * 1024
    vram = system.get("vram_mib") or 0
    if (ram and ram < host) or (vram and vram < gpu):
        raise ValueError("Hardware below recipe minimum")
    adapter = recipe["adapter"]
    if modern_wan(recipe):
        if device != "cuda":
            raise ValueError("Expanded Wan requires CUDA")
        return dict(size=list(WAN_PRODUCTION_SIZE), steps=50, guidance_scale=5.0,
                    negative=WAN_NEGATIVE, strategy="sequential-offload")
    if adapter == "mlx-native" and device == "mps":
        size = [960, 576] if ram >= 32768 and frames <= 81 else [640, 384]
        return dict(size=size, steps=recipe["steps"], strategy="mlx-low-ram")
    if adapter not in ("ltx", "ltx2", "wan") or device not in ("cuda", "mps"):
        raise ValueError("Unsupported production layout")
    large = (vram >= 12288 if device == "cuda" else ram >= 32768)
    size = [832, 480] if large and frames <= 81 else [512, 320]
    steps = recipe["steps"] if recipe.get("distilled") else max(30, recipe["steps"])
    return dict(size=size, steps=steps, strategy="sequential-offload" if device == "cuda" else "mps")


def production_admission(recipe, mem, frames):
    if not modern_wan(recipe):
        raise ValueError("No direct production profile for this adapter layout. "
                         "Use preview or the existing hybrid production workflow.")
    if not 9 <= frames <= 121 or frames % 8 != 1:
        raise ValueError("Experimental Wan production profile supports 9–121 frames, 8k+1")
    if "cuda" not in recipe["devices"]:
        raise ValueError("Production profile requires a CUDA-compatible recipe")
    # Reserve host space above the streamed-weight estimate. These are
    # conservative admission estimates; real production inference is the test.
    host, gpu = recipe["devices"]["cuda"]
    need = host + 4096
    fit = capacity(mem, need, max(gpu, 22016))
    return readiness("cuda", mem, fit, need)


def plan(pin, recipe, frames, quality, negative=None, steps=None):
    if quality not in ("preview", "production"):
        raise ValueError("Unknown neural quality profile")
    count = frames if frames is not None else (49 if quality == "production" else pin["frames"])
    if type(count) is not int or count < 2:
        raise ValueError("Invalid frame count")
    if steps is not None and (type(steps) is not int or not 20 <= steps <= 80):
        raise ValueError("Specify 20–80 inference steps")
    if (negative is not None or steps is not None) and not modern_wan(recipe):
        raise ValueError("Direct sampler overrides are currently supported for the modern Wan layout only")
    if negative is not None and (not isinstance(negative, str) or len(negative) > 2000):
        raise ValueError("Invalid negative prompt")
    result = dict(profile=quality, size=list(pin["size"]), frames=count,
                  steps=pin["steps"], qualification_size=list(pin["size"]),
                  qualification_frames=pin["frames"], production_verified=False)
    if quality == "production":
        result.update(production_profile(recipe, pin["system"], count))
        if pin.get("bits") == 4 and recipe.get("nf4"):
            result["strategy"] = "nf4-vae-offload"
        result["admission"] = "estimated, production unverified"
    if steps is not None:
        result["steps"] = steps
    if negative is not None:
        result["negative"] = negative
    return result


def guard(recipe, device, frames):
    if device != "cuda":
        raise ValueError("Direct production profile requires CUDA")
    return wait_for_memory(lambda: production_admission(recipe, snapshot(device), frames))
