"""Trusted Diffusers entry points by component layout. Hub tags never select code."""
import json
from tools.video_registry import linked

TEXT = "text-to-video"
IMAGE = "image-to-video"


def routes(index):
    from tools import local_video_ai, video_models
    layouts = {
        "LTXPipeline": ("ltx", local_video_ai.COMPONENTS, {TEXT: "LTXConditionPipeline", IMAGE: "LTXConditionPipeline"}),
        "WanPipeline": ("wan", video_models.WAN, {TEXT: "WanPipeline"}),
    }
    if not isinstance(index, dict) or not isinstance(index.get("_class_name"), str):
        return None, {}
    layout = layouts.get(index["_class_name"])
    if not layout:
        return None, {}
    adapter, components, modes = layout
    if any(index.get(k) != v for k, v in components.items()):
        return None, {}
    for key, value in index.items():
        if key in components or (adapter == "wan" and key == "transformer_2" and value == [None, None]):
            continue
        if isinstance(value, (dict, list)):
            return None, {}
    if adapter == "wan":
        if index.get("transformer_2") not in (None, [None, None]) or index.get("boundary_ratio") is not None:
            return None, {}
        if index.get("expand_timesteps") is True:
            modes[IMAGE] = "WanImageToVideoPipeline"
    return adapter, modes


def installed(directory, adapter):
    path = directory / "model_index.json"
    if linked(directory) or linked(path) or not path.is_file() or path.stat().st_size > 16384:
        return {}
    actual, modes = routes(json.loads(path.read_text(encoding="utf8")))
    return modes if actual == adapter else {}


def upgrade(model, root):
    """Overlay capabilities for existing managed downloads without touching weights or pins."""
    if model.get("source") != "huggingface-index" or IMAGE in model["tasks"]:
        return model
    directory = root / model["id"]
    receipt = directory / "studio-source.json"
    try:
        if linked(directory) or linked(receipt) or not receipt.is_file() or receipt.stat().st_size > 65536:
            return model
        source = json.loads(receipt.read_text(encoding="utf8"))
        repo = model["repo"]
        if (source["repo"] != repo or source["revisions"][repo] != model["revision"]
                or IMAGE not in installed(directory, model["adapter"])):
            return model
        return dict(model, tasks=sorted([*model["tasks"], IMAGE]),
                    rank={**model["rank"], IMAGE: model["rank"]["cinematic"]})
    except (ValueError, OSError, KeyError, TypeError):
        return model
