"""Data-only, revision-bound provisioning for the studio video adapters."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
from tools import video_catalog as catalog, video_registry


def selected(item, name):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)?", name) or ".." in name:
        return False
    if "file" in item:
        return name == item["file"] and name.endswith(".safetensors")
    if name == item["license"]:
        return name == "LICENSE" or name.endswith((".txt", ".md"))
    if item["adapter"] == "mlx-native":
        return "/" not in name and name.endswith((".safetensors", ".json", ".model", ".jinja"))
    if name == "model_index.json":
        return True
    if "/" not in name:
        return False
    folder, leaf = name.split("/")
    if folder == "tokenizer" and leaf == "chat_template.jinja":
        return True
    if item["adapter"] == "ltx2" and folder in ("connectors","audio_vae","vocoder"):
        return leaf.endswith((".safetensors", ".json"))
    if folder == "text_encoder" and item.get("encoder"):
        return leaf == "config.json"
    return folder in ("scheduler", "text_encoder", "tokenizer", "transformer", "vae") and (
        leaf.endswith((".json", ".model", ".txt", ".safetensors")) and
        not leaf.endswith((".fp16.safetensors", ".bf16.safetensors")))


def inspect(root, model):
    if model["adapter"] == "mlx-native":
        from tools.native_mlx import inspect_pack
        return inspect_pack(root, model, False)
    from tools.local_video_ai import inspect_directory
    meta = inspect_directory(root, model["id"], False)
    if meta["backend"] != model["adapter"]:
        raise ValueError("Downloaded pipeline does not match adapter")
    return meta


def install(root, model, data):
    target = root / model["id"]
    if video_registry.linked(target):
        raise ValueError("Managed model must not be linked")
    receipt = "studio-source.json"
    if target.exists():
        inspect(target, model)
        src = target / receipt
        if src.exists():
            saved = json.loads(src.read_text(encoding="utf8"))
            if (saved["repo"] != model["repo"] or
                    saved["revisions"].get(model["repo"]) != model["revision"]):
                raise ValueError("Model ID collision. Keep each source under its own ID.")
            return saved["revisions"]
        legacy = json.loads((target / "studio-compact.json").read_text(encoding="utf8"))
        if legacy.get(model["repo"]) != model["revision"]:
            raise ValueError("Existing source revision differs. Use a separate catalogue ID.")
        return legacy
    from huggingface_hub import HfApi, hf_hub_download
    api = HfApi()
    sources = [model]
    if model.get("encoder"):
        sources.append(data["sources"][model["encoder"]])
    revisions = {}
    files = []
    for source in sources:
        repo = source["repo"]
        rev = source["revision"]
        try:
            meta = api.model_info(repo, revision=rev, files_metadata=True)
        except Exception as exc:
            if source.get("gated"):
                raise ValueError(f"Check network and gated access at https://huggingface.co/{repo} "
                                 "then log in with the Hugging Face CLI.") from exc
            raise
        if not catalog.SHA.fullmatch(meta.sha) or (rev and rev != meta.sha):
            raise ValueError("Hub revision mismatch for " + repo)
        revisions[repo] = meta.sha
        names = set()
        for f in meta.siblings:
            if not selected(source, f.rfilename):
                continue
            if not f.size or f.rfilename in names:
                raise ValueError("Invalid or duplicate Hub file")
            names.add(f.rfilename)
            digest = getattr(getattr(f, "lfs", None), "sha256", None)
            files.append((repo, f.rfilename, f.size, digest))
        required = {source["file"]} if "file" in source else {source["license"]}
        if "adapter" in source and source["adapter"] != "mlx-native":
            required.add("model_index.json")
        if not required <= names:
            raise ValueError("Missing required Hub files for " + repo)
    total = sum(f[2] for f in files)
    if total + (3 << 30) > shutil.disk_usage(root).free:
        raise ValueError(f"Insufficient disk space for {total} bytes plus staging reserve")
    print("Resolved Hub revisions and bytes", revisions, total, flush=True)
    with tempfile.TemporaryDirectory(dir=root, prefix=".install-") as tmp:
        stage = Path(tmp) / "bundle"
        for repo, name, size, digest in sorted(files, key=lambda f:f[2]):
            try:
                path = Path(hf_hub_download(repo_id=repo, filename=name, revision=revisions[repo], local_dir=stage))
            except Exception as exc:
                if model.get("gated"):
                    raise ValueError(f"Download failed. Check network and gated access at https://huggingface.co/{repo} "
                                     "and log in with the Hugging Face CLI.") from exc
                raise
            if path.resolve() != (stage / name).resolve() or video_registry.linked(path) or path.stat().st_size != size:
                raise ValueError("Incomplete or redirected download")
            if digest:
                with path.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                        raise ValueError("Hub checksum mismatch for " + name)
        shutil.rmtree(stage / ".cache", ignore_errors=True)
        if model.get("encoder"):
            (stage / sources[1]["file"]).rename(stage / "text_encoder/compact.safetensors")
            (stage / "studio-compact.json").write_text(json.dumps(revisions))
        if model["license"] != "LICENSE":
            license_path = stage / model["license"]
            if model.get("license_id") and model["license_id"] not in license_path.read_text(encoding="utf8").lower():
                raise ValueError("Review the changed model license")
            license_path.rename(stage / "LICENSE")
        (stage / receipt).write_text(json.dumps(dict(repo=model["repo"], revisions=revisions,
            adapter=model["adapter"], bytes=total), indent=2))
        inspect(stage, model)
        if model["adapter"] != "mlx-native":
            from tools.ltx_resources import weight_mib
            weight_mib(stage, ["transformer", "vae", "text_encoder"], 2)
        else:
            from safetensors import safe_open
            for file in stage.glob("*.safetensors"):
                with safe_open(str(file), framework="np") as f:
                    if not f.keys():
                        raise ValueError("Empty weight file " + file.name)
        if target.exists() or video_registry.linked(target):
            raise ValueError("A concurrent install created the target. No files replaced.")
        stage.rename(target)
    return revisions
