"""Repository recommendations, separate from measured per-device pins."""
import importlib.util
from datetime import datetime, timezone
import hashlib
import tempfile
import json
import os
from pathlib import Path
import re

DEFAULT = Path(__file__).resolve().parents[1] / "generation/models.lock.json"
DEFAULT_ROLE = "cinematic"
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*(?:[.][A-Za-z0-9_-]+)*")
SHA = re.compile(r"[0-9a-f]{40}")


def index_path(root=None):
    return Path(root or os.getenv("STUDIO_LTX_ROOT", "~/.studio/ltx")).expanduser() / ".video-index.json"


def snapshot(root=None):
    path = index_path(root)
    if not path.is_file():
        return None
    try:
        saved = json.loads(path.read_text(encoding="utf8"))
        if saved["version"] != 1 or saved["provider"] != "huggingface":
            raise ValueError("Unknown index version")
        if not isinstance(saved["models"], list) or not isinstance(saved["index"], list):
            raise ValueError("Invalid index records")
        return saved
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid saved video index at {path}; restore a valid snapshot or move it aside") from exc


def load(path=None, *, root=None):
    override = path or os.getenv("STUDIO_VIDEO_CATALOG")
    data = json.loads(Path(override or DEFAULT).read_text(encoding="utf8"))
    if not override:
        saved = snapshot(root)
        if saved:
            existing = {m["id"] for m in data["models"]}
            data["models"].extend(m for m in saved["models"] if m["id"] not in existing)
    return validate(data)


def validate(data):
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
        if item.get("source") == "huggingface-index":
            if (item["adapter"] not in ("wan", "ltx") or item["bits"] != 16
                    or item.get("encoder") or item.get("audio") or item.get("nf4") or item.get("gated")
                    or not isinstance(item.get("disk_gib"), int) or item["disk_gib"] <= 0
                    or not set(item["tasks"]) <= set(data["index"]["discovery"]["profiles"][item["adapter"]]["tasks"])
                    or item.get("license") not in ("LICENSE", "LICENSE.md", "LICENSE.txt", "README.md")):
                raise ValueError("Invalid indexed video recipe")
            if "preview_size" in item and (item["adapter"] != "wan" or item["preview_size"] !=
                                            data["index"]["discovery"]["profiles"]["wan"].get("preview_size", [832,480])):
                raise ValueError("Invalid indexed benchmark geometry")
            if not isinstance(item.get("steps"), int) or not 1 <= item["steps"] <= 100:
                raise ValueError("Invalid indexed sampler settings")
            if not item.get("devices") or any(d not in ("cuda", "mps") or not isinstance(v, list)
                    or len(v) != 2 or any(not isinstance(n, int) or n < 0 for n in v) or not v[0]
                    for d,v in item["devices"].items()):
                raise ValueError("Invalid indexed memory estimates")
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
                      source=model.get("source", "repository-lock"),
                      tasks=model["tasks"], audio=bool(model.get("audio")),
                      license_review_required=True,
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


VIDEO_TASKS = {"text-to-video", "image-to-video", "video-to-video"}


def index_row(meta, task=None):
    repo, revision = meta.id, meta.sha
    if not isinstance(repo, str) or len(repo.split("/")) != 2 or not all(ID.fullmatch(p) for p in repo.split("/")):
        raise ValueError("Invalid indexed repository")
    if not isinstance(revision, str) or not SHA.fullmatch(revision):
        raise ValueError("Missing exact indexed revision")
    tags = set(getattr(meta, "tags", None) or [])
    tasks = (tags | {task, getattr(meta, "pipeline_tag", None)}) & (VIDEO_TASKS | {"text-to-image"})
    modified = getattr(meta, "last_modified", None)
    return dict(repo=repo, revision=revision, tasks=sorted(tasks),
                pipeline=getattr(meta, "pipeline_tag", None),
                last_modified=modified.isoformat() if hasattr(modified, "isoformat") else None,
                downloads=getattr(meta, "downloads", 0) or 0,
                library=getattr(meta, "library_name", None) or ("diffusers" if "diffusers" in tags else None),
                gated=bool(getattr(meta, "gated", False)), private=bool(getattr(meta, "private", False)),
                licenses=sorted(t.removeprefix("license:") for t in tags if t.startswith("license:")),
                capabilities=sorted(t for t in tags if t in VIDEO_TASKS or t == "text-to-image"),
                status="indexed", reason="Not yet inspected; index tags are provider claims, not runtime evidence")


def persist(data, report, draft, root=None):
    """Publish one atomic snapshot. Retain immutable candidate recipes for old pins.

    The cache is data only: refresh does not install weights or change a device pin.
    Explicit user-supplied catalog overrides stay separate.
    """
    if os.getenv("STUDIO_VIDEO_CATALOG"):
        raise ValueError("Unset STUDIO_VIDEO_CATALOG to activate the managed index")
    path = index_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    previous = snapshot(root) or {}
    models = {m["id"]: m for m in previous.get("models", [])}
    for model in draft["models"]:
        if model.get("source") == "huggingface-index":
            if model["id"] in models and model != models[model["id"]]:
                raise ValueError("Indexed recipe identity changed; use a new revision ID")
            models[model["id"]] = model
    inventory = {row["repo"]: row for row in previous.get("index", [])}
    inventory.update({row["repo"]: row for row in report["index"]})
    saved = dict(version=1, provider="huggingface", refreshed_at=datetime.now(timezone.utc).isoformat(),
                 index=list(inventory.values()), models=list(models.values()), errors=report["errors"])
    validate(dict(data, models=[m for m in data["models"] if m["id"] not in models] + list(models.values())))
    filename = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=path.parent,
                                         prefix=".video-index-", delete=False) as stream:
            filename = stream.name
            json.dump(saved, stream, indent=2)
        os.replace(filename, path)
    finally:
        if filename and Path(filename).exists():
            Path(filename).unlink()
    return path


def sync(data, api, *, searches=(), repos=()):
    """Search public task indexes by popularity and freshness, then verify exact metadata.

    Candidate admission is independent of search results and does not execute Hub code.
    """
    import copy
    draft = copy.deepcopy(data)
    found = {}
    errors = {}
    exact = {}

    def record(meta, task=None):
        row = index_row(meta, task)
        if row["private"]:
            return
        old = found.get(row["repo"])
        if old and old["revision"] == row["revision"]:
            row["tasks"] = sorted(set(old["tasks"]) | set(row["tasks"]))
        found[row["repo"]] = row

    # Targeted searches are inspected before general results, so new families
    # do not get crowded out by popular quantized checkpoints or old models.
    queries = [dict(search=q, sort="downloads") for q in searches]
    for task in data["index"]["tasks"]:
        queries.extend(dict(pipeline_tag=task, sort=sort, filter=flt)
                       for sort, flt in (("last_modified", "diffusers"), ("downloads", "diffusers"),
                                         ("downloads", None), ("last_modified", None)))
    for repo in repos:
        try:
            meta = api.model_info(repo, files_metadata=True)
            if meta.id != repo:
                raise ValueError("Unexpected repository")
            record(meta)
            exact[repo] = meta
        except Exception as exc:
            errors[repo] = type(exc).__name__
    batches = []
    for query in queries:
        try:
            batches.append((query, list(api.list_models(full=True, limit=data["index"]["limit_per_task"],
                                        **{k:v for k,v in query.items() if v is not None}))))
        except Exception as exc:
            errors[str(query)] = type(exc).__name__
    for i in range(max((len(batch) for _,batch in batches), default=0)):
        for query, batch in batches:
            if i < len(batch) and batch[i].id not in exact:
                try:
                    record(batch[i], query.get("pipeline_tag"))
                except (ValueError, TypeError) as exc:
                    errors[str(query)] = type(exc).__name__
    updates = []
    for item in [*data["models"], *data["sources"].values()]:
        repo = item["repo"]
        # Indexed revisions already have their own provenance. Do not repeatedly
        # query every historical recipe during every refresh.
        if item.get("source") == "huggingface-index":
            continue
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
        except Exception as exc:
            errors[repo] = type(exc).__name__
    if not found and not updates:
        raise ValueError("Hub metadata unavailable. The offline catalogue is unchanged.")
    additions = list(indexed_candidates(found, data, api, errors, exact))
    draft["models"].extend(additions)
    validate(draft)
    return dict(index=list(found.values()), updates=updates, errors=errors,
                new_candidates=[m["id"] for m in additions]), draft


def propose(meta, tasks, policy, read_json):
    """Admit only complete, known full-precision Diffusers layouts.

    Hub popularity is not a quality score. Unknown variants, samplers, gated
    access and non-permissive licences are index-only until explicitly supported.
    """
    from tools import local_video_ai, video_models
    from tools.video_download import selected
    parts = meta.id.split("/")
    if (len(parts) != 2 or not all(ID.fullmatch(p) for p in parts)
            or not SHA.fullmatch(meta.sha) or getattr(meta, "gated", False)
            or getattr(meta, "private", False)):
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
    # All component imports must be known; second diffusion transformer and
    # custom image encoders are not supported by this download/render contract.
    if any(isinstance(v, (list, dict)) and k not in expected and
           not (adapter == "wan" and k == "transformer_2" and v == [None, None])
           for k, v in index.items()):
        return None
    if any(token in meta.id.lower() for token in ("distill", "quant", "gguf", "fp8", "4bit", "lora")):
        return None
    if any(f.endswith((".py", ".pkl", ".bin", ".ckpt", ".pt", ".pth")) for f in files):
        return None
    tags = set(meta.tags or [])
    licenses = sorted(tags.intersection(policy["licenses"]))
    license_name = next((n for n in ("LICENSE","LICENSE.md","LICENSE.txt","README.md") if n in files), None)
    if not license_name or len(licenses) != 1:
        return None
    digest = hashlib.sha256(meta.id.encode()).hexdigest()[:8]
    model = dict(id="hub-" + meta.id.replace("/", "-") + "-" + digest + "-" + meta.sha[:12],
                 repo=meta.id, revision=meta.sha, adapter=adapter, bits=16, license=license_name,
                 source="huggingface-index")
    if license_name == "README.md":
        model["license_id"] = licenses[0].removeprefix("license:")
    included = {n:s for n,s in files.items() if selected(model, n)}
    if not all(isinstance(v, int) and v > 0 for v in included.values()) or any(n not in included for n in
            ("scheduler/scheduler_config.json", "tokenizer/tokenizer_config.json",
             "text_encoder/config.json", "transformer/config.json", "vae/config.json")):
        return None
    weights = {}
    for component in ("text_encoder", "transformer", "vae"):
        weights[component] = sum(s for n,s in included.items() if n.startswith(component + "/")
                                 and n.endswith(".safetensors"))
    if not all(weights.values()):
        return None
    total = (sum(weights.values()) + (1 << 20) - 1) >> 20
    profile = policy["profiles"][adapter]
    tasks = sorted(tasks & set(profile["tasks"]))
    # TI2V model cards are not proof that this particular exported pipeline
    # implements first-image conditioning. Only advertise actual adapter tasks.
    modern_wan = adapter == "wan" and index.get("expand_timesteps") is True
    priority = profile.get("trial_priority", policy["priority"]) if modern_wan else policy["priority"]
    supported = {role:priority for role,spec in policy["roles"].items()
                 if not spec.get("audio") and spec["task"] in tasks}
    if not supported:
        return None
    devices = {"mps":[total+2048,0], "cuda":[total+2504,total+1024]}
    if adapter == "wan":
        # Sequential CPU offload does not require all weights in VRAM.
        # Reserve complete host weights + 4 GiB. 20 GiB VRAM is a conservative
        # trial threshold for the newer layout, not measured memory or quality.
        devices = {"cuda":[total+4096,20480 if modern_wan else max(8704, min(total+1024,20480))]}
    result = dict(model, tasks=tasks, rank=supported, steps=profile["steps"], devices=devices,
                  disk_gib=(sum(included.values()) + (1 << 30) - 1) >> 30,
                  reason="Hub index match. Known data-only layout; estimated hardware, unbenchmarked. Review licences.")
    if modern_wan:
        result["preview_size"] = profile.get("preview_size", [832,480])
    return result


def indexed_candidates(found, data, api, errors, exact=None):
    from huggingface_hub import hf_hub_download
    def read_json(repo, revision, name):
        path = hf_hub_download(repo_id=repo, revision=revision, filename=name, token=False)
        return json.loads(Path(path).read_text(encoding="utf8"))

    policy = dict(data["index"]["discovery"], roles=data["roles"])
    locked = {(m["repo"], m["revision"]):m for m in data["models"]}
    checked = 0
    for repo, item in found.items():
        current = locked.get((repo, item["revision"]))
        if current:
            item.update(status="candidate", model=current["id"], supported_tasks=current["tasks"],
                        reason="Already in active catalog; benchmark required")
            continue
        if not VIDEO_TASKS.intersection(item["tasks"]):
            item.update(status="index-only", reason="Not a supported video-generation task")
        elif item["gated"]:
            item.update(status="index-only", reason="Gated; explicit reviewed provisioning recipe required")
        elif not {"license:"+x for x in item["licenses"]}.intersection(policy["licenses"]):
            item.update(status="index-only", reason="Licence requires review or is not declared")
        elif item["library"] != "diffusers" and repo not in (exact or {}):
            item.update(status="index-only", reason="No supported Diffusers layout advertised; try exact --repo to inspect")
        elif checked >= policy["inspect_limit"] and repo not in (exact or {}):
            item.update(status="index-only", reason="Inspection limit reached; try exact --repo")
        else:
            checked += 1
            try:
                meta = (exact or {}).get(repo) or api.model_info(repo, revision=item["revision"], files_metadata=True)
                if meta.id != repo or meta.sha != item["revision"]:
                    raise ValueError("Index changed during inspection")
                item["repository_bytes"] = sum(f.size for f in meta.siblings if isinstance(f.size, int))
                choice = propose(meta, set(item["tasks"]), policy, read_json)
                if choice:
                    item.update(status="candidate", model=choice["id"], supported_tasks=choice["tasks"],
                                reason="Verified standard layout; local render benchmark pending")
                    yield choice
                else:
                    item.update(status="index-only", reason="Unsupported layout, variant, licence or incomplete safe weights")
            except Exception as exc:
                errors[repo] = type(exc).__name__
                item.update(status="index-only", reason="Metadata inspection failed: " + type(exc).__name__)
