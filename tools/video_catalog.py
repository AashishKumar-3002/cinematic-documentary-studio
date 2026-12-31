"""Repository recommendations, separate from measured per-device pins."""
import importlib.util
import json
import os
from pathlib import Path
import re

DEFAULT = Path(__file__).resolve().parents[1] / "generation/models.lock.json"
DEFAULT_ROLE = "cinematic"
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*(?:[.][A-Za-z0-9_-]+)*")
SHA = re.compile(r"[0-9a-f]{40}")


def load(path=None):
    data = json.loads(Path(path or os.getenv("STUDIO_VIDEO_CATALOG") or DEFAULT).read_text(encoding="utf8"))
    if data["version"] != 1 or not data["models"] or DEFAULT_ROLE not in data["roles"]:
        raise ValueError("Invalid video catalogue version or empty catalogue")
    seen = set()
    for role in data["roles"]:
        if not ID.fullmatch(role):
            raise ValueError("Invalid role")
    for item in data["models"]:
        name = item["id"]
        if not ID.fullmatch(name) or name in seen or name == "auto":
            raise ValueError("Invalid or duplicate video model ID")
        seen.add(name)
        if item["adapter"] not in ("ltx", "wan", "mlx-native", "ltx2"):
            raise ValueError("Unsupported adapter")
        if "full_only" in item:
            extras = item["full_only"]
            if (item["adapter"] != "mlx-native" or not isinstance(extras, list) or not extras
                    or not all(ID.fullmatch(x) and x.endswith(".safetensors") for x in extras)
                    or len(set(extras)) != len(extras) or item["full_disk_gib"] <= item["disk_gib"]):
                raise ValueError("Invalid optional video components")
        if set(item["rank"]) - data["roles"].keys():
            raise ValueError("Model references an unknown role")
        if item.get("encoder") and item["encoder"] not in data["sources"]:
            raise ValueError("Unknown encoder")
    for item in [*data["models"], *data["sources"].values()]:
        parts = item["repo"].split("/")
        if len(parts) != 2 or not all(ID.fullmatch(x) for x in parts):
            raise ValueError("Invalid Hub repository")
        if not SHA.fullmatch(item.get("revision") or ""):
            raise ValueError("Expected a full Hub commit for each source")
    return data


def entry(name, data=None):
    return next((m for m in (data or load())["models"] if m["id"] == name), None)


def matches(model, role, bits, device, data=None):
    spec = (data or load())["roles"][role]
    if spec["task"] not in model["tasks"] or (spec.get("audio") and not model.get("audio")):
        return False
    if role not in model["rank"] or device not in model["devices"]:
        return False
    return not bits or model["bits"] == bits or (
        bits == 4 and device == "cuda" and model.get("nf4", False))


def engine_issue(model, bits, device):
    if model["adapter"] == "mlx-native":
        from tools.native_mlx import executable
        if not executable():
            return "Run video.py setup --engine mlx"
    if model["adapter"] == "ltx2":
        if (not importlib.util.find_spec("av") or not importlib.util.find_spec("diffusers")
                or not importlib.util.find_spec("diffusers.pipelines.ltx2")):
            return "Run video.py setup --engine av"
    if bits == 4 and device == "cuda" and not importlib.util.find_spec("bitsandbytes"):
        return "Run video.py setup --engine nf4"


def rank(data, system, role, bits=0):
    device = system["device"]
    ram = system.get("ram_mib", system.get("memory_gib", 0) * 1024)
    result = []
    for model in data["models"]:
        if not matches(model, role, bits, device, data):
            continue
        host, gpu = model["devices"][device]
        if ram < host or (system.get("vram_mib") or 0) < gpu:
            continue
        if model["adapter"] == "mlx-native" and (system.get("os"), system.get("arch")) != ("Darwin", "arm64"):
            continue
        weight_bits = bits or model["bits"]
        if (not bits and model.get("nf4") and device == "cuda" and system["vram_mib"] <= 6144
                and not engine_issue(model, 4, device)):
            weight_bits = 4
        choice = dict(model=model["id"], repo=model["repo"], revision=model["revision"],
                      adapter=model["adapter"], bits=weight_bits, priority=model["rank"][role],
                      min_ram_mib=host, min_vram_mib=gpu, disk_gib=model["disk_gib"],
                      approval_required=bool(model.get("gated")), reason=model["reason"],
                      runtime_setup=engine_issue(model, weight_bits, device))
        if model.get("full_only"):
            choice.update(package="distilled", full_disk_gib=model["full_disk_gib"])
        result.append(choice)
    return sorted(result, key=lambda r: (-r["priority"], r["disk_gib"], r["model"]))


def compare(row, role):
    # Prefer technically clean footage. Compare time and warnings per frame so a
    # 25-frame retry isn't compared as if it were a nine-frame preview.
    frames = row.get("benchmark_frames", 9)
    warnings = row.get("visual", {}).get("warnings", 0) / frames
    speed = row["seconds"] / frames
    rank_value = -row.get("priority", 0)
    quality = (rank_value, -row["preview_size"][0], speed)
    if load()["roles"][role]["priority"] == "speed":
        quality = (speed, rank_value, -row["preview_size"][0])
    return (warnings, *quality, row.get("sampled_tree_peak_mib", row.get("sampled_parent_peak_mib", 0)))


def sync(data, api):
    """Query task indexes and exact model metadata. Never run Hub Python.
    Emit a proposal. The shipped catalogue stays unchanged until code review.
    """
    import copy
    draft = copy.deepcopy(data)
    found = {}
    errors = {}
    for task in data["index"]["tasks"]:
        try:
            for x in api.list_models(pipeline_tag=task, sort="downloads", full=True,
                                     limit=data["index"]["limit_per_task"]):
                tags = list(x.tags or [])
                found[x.id] = dict(repo=x.id, revision=x.sha, task=task, downloads=x.downloads,
                                   library=x.library_name, capabilities=[t for t in tags if
                                   t.endswith(("-video", "-image", "-audio")) or t.startswith("license:")])
        except Exception as exc:
            errors[task] = type(exc).__name__
    updates = []
    for item in [*draft["models"], *draft["sources"].values()]:
        repo = item["repo"]
        try:
            meta = api.model_info(repo, files_metadata=True)
            if not SHA.fullmatch(meta.sha):
                raise ValueError("Bad Hub revision")
            files = {f.rfilename: f.size for f in meta.siblings}
            from tools.video_download import selected
            sizes = [v for k, v in files.items() if selected(item, k)]
            if (not sizes or not all(sizes) or item.get("license", item.get("file")) not in files
                    or (item.get("adapter") in ("ltx","ltx2","wan") and "model_index.json" not in files)):
                raise ValueError("Missing file sizes")
            update = dict(repo=repo, locked=item["revision"], upstream=meta.sha,
                          pipeline=meta.pipeline_tag, tags=meta.tags, bytes=sum(sizes))
            if item.get("full_only"):
                extra = sum(files[name] for name in item["full_only"])
                update.update(package="distilled", full_bytes=sum(sizes) + extra)
            updates.append(update)
            # An existing ID denotes immutable weights, including any encoder.
            # Changed revisions are review findings, never relabel old installations.
        except Exception as exc:
            errors[repo] = type(exc).__name__
    if not found and not updates:
        raise ValueError("Hub metadata unavailable. The offline catalogue is unchanged.")
    additions = list(indexed_candidates(found, data, api, errors))
    draft["models"].extend(additions)
    return dict(index=list(found.values()), updates=updates, errors=errors,
                new_candidates=[m["id"] for m in additions]), draft


def propose(meta, tasks, policy, read_json):
    """Admit only complete, known Diffusers layouts to a reviewable draft.

    Discovery cannot infer a sampler, a custom runtime or a local speed score
    from download count. Only standard full pipelines qualify automatically.
    """
    from tools import local_video_ai, video_models
    from tools.video_download import selected
    parts = meta.id.split("/")
    if (len(parts) != 2 or not all(ID.fullmatch(p) for p in parts)
            or not SHA.fullmatch(meta.sha) or getattr(meta, "gated", False)):
        return None
    files = {f.rfilename: f.size for f in meta.siblings}
    if not 0 < (files.get("model_index.json") or 0) <= 16384:
        return None
    index = read_json(meta.id, meta.sha, "model_index.json")
    adapters = {"WanPipeline": ("wan", video_models.WAN), "LTXPipeline": ("ltx", local_video_ai.COMPONENTS)}
    if index.get("_class_name") not in adapters:
        return None
    adapter, expected = adapters[index["_class_name"]]
    if any(index.get(key) != layout for key, layout in expected.items()):
        return None
    if any(token in meta.id.lower() for token in ("distill", "quant", "gguf", "fp8", "4bit", "lora")):
        return None
    if any(f.endswith((".py", ".pkl", ".bin", ".ckpt", ".pt")) for f in files):
        return None
    license_name = next((n for n in ("LICENSE","LICENSE.md","LICENSE.txt") if n in files), None)
    tags = set(meta.tags or [])
    if not license_name or not tags.intersection(policy["licenses"]):
        return None
    model = dict(id="hub-" + meta.id.replace("/", "-") + "-" + meta.sha[:10], repo=meta.id,
                 revision=meta.sha, adapter=adapter, bits=16, license=license_name)
    included = {n:s for n,s in files.items() if selected(model, n)}
    if not all(included.values()) or any(n not in included for n in
            ("scheduler/scheduler_config.json", "tokenizer/tokenizer_config.json",
             "text_encoder/config.json", "transformer/config.json", "vae/config.json")):
        return None
    weights = {}
    for component in ("text_encoder", "transformer", "vae"):
        weights[component] = sum(s for n,s in included.items() if n.startswith(component + "/")
                                 and n.endswith(".safetensors"))
    if not all(weights.values()):
        return None
    # Conservative estimate until local tensor headers can replace disk sizes.
    total = (sum(weights.values()) + (1 << 20) - 1) >> 20
    tasks = sorted(tasks & set(policy["profiles"][adapter]["tasks"]))
    supported = {role:policy["priority"] for role,spec in policy["roles"].items()
                 if not spec.get("audio") and spec["task"] in tasks}
    if not supported:
        return None
    return dict(model, tasks=tasks, rank=supported, steps=policy["profiles"][adapter]["steps"],
                devices={"mps":[total+2048,0], "cuda":[total+2504,total+1024]},
                disk_gib=(sum(included.values()) + (1 << 30) - 1) >> 30,
                reason="Index match. Standard layout and license tag, unbenchmarked. Review before use.")


def indexed_candidates(found, data, api, errors):
    from huggingface_hub import hf_hub_download
    def read_json(repo, revision, name):
        path = hf_hub_download(repo_id=repo, revision=revision, filename=name)
        return json.loads(Path(path).read_text(encoding="utf8"))

    policy = dict(data["index"]["discovery"], roles=data["roles"])
    locked = {m["repo"] for m in data["models"]}
    checked = 0
    for repo, item in found.items():
        if repo in locked or item["library"] != "diffusers" or item["task"] == "text-to-image":
            continue
        if not set(item["capabilities"]).intersection(policy["licenses"]):
            continue
        if checked >= policy["inspect_limit"]:
            return
        checked += 1
        try:
            meta = api.model_info(repo, revision=item["revision"], files_metadata=True)
            if meta.id != repo or meta.sha != item["revision"]:
                raise ValueError("Index changed during inspection")
            choice = propose(meta, set(item["capabilities"]) | {item["task"]}, policy, read_json)
            if choice:
                yield choice
        except Exception as exc:
            errors[repo] = type(exc).__name__
