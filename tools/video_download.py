"""Data-only, revision-bound provisioning for the studio video adapters."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from tools import video_catalog as catalog, video_registry


def selected(item, name, package=None):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)?", name) or ".." in name:
        return False
    if "file" in item:
        return name == item["file"] and name.endswith(".safetensors")
    if name == item["license"]:
        return name == "LICENSE" or name.endswith((".txt", ".md"))
    if item["adapter"] == "mlx-native":
        if package != "full" and name in item.get("full_only", ()):
            return False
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


def verify(path, size, digest):
    if video_registry.linked(path) or not path.is_file() or path.stat().st_size != size:
        raise ValueError("Incomplete or redirected component: " + path.name)
    if digest:
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError("Hub checksum mismatch for " + path.name)


def publish_extras(stage, target, files, model):
    """Only link fully verified extras, without replacing existing files or the receipt."""
    if video_registry.linked(target):
        raise ValueError("Managed model must not be linked")
    inspect(target, model)
    added = []
    try:
        for _, name, _, _ in files:
            os.link(stage / name, target / name)
            added.append(name)
        if inspect(target, model)["package"] != "full":
            raise ValueError("Incomplete optional components")
    except BaseException:
        for name in added:
            path = target / name
            if path.exists() and path.samefile(stage / name):
                path.unlink()
        raise


def install(root, model, data, *, package=None, dry_run=False, reviewed=True, report=None):
    extras = set(model.get("full_only", ()))
    if package is not None and (not extras or package not in ("distilled", "full")):
        raise ValueError("--package requires a model with selectable native MLX components")
    package = package or ("distilled" if extras else "standard")
    plan = dict(package=package, dry_run=dry_run, download_bytes=0, download_gb=0,
                download_files=[], excluded_files={}, required_free_bytes=0, sufficient_disk=True)
    if report is not None:
        report["download_plan"] = plan
    target = root / model["id"]
    if video_registry.linked(target):
        raise ValueError("Managed model must not be linked")
    receipt = "studio-source.json"
    upgrading = target.exists()
    if upgrading:
        info = inspect(target, model)
        plan.update(installed_package=info.get("package", "standard"))
        src = target / receipt
        if src.exists():
            saved = json.loads(src.read_text(encoding="utf8"))
            if (saved["repo"] != model["repo"] or
                    saved["revisions"].get(model["repo"]) != model["revision"]):
                raise ValueError("Model ID collision. Keep each source under its own ID.")
            if package != "full" or info.get("package") == "full":
                plan["reused_bytes"] = info["bytes"]
                return saved["revisions"]
        else:
            legacy = json.loads((target / "studio-compact.json").read_text(encoding="utf8"))
            if legacy.get(model["repo"]) != model["revision"]:
                raise ValueError("Existing source revision differs. Use a separate catalogue ID.")
            plan["reused_bytes"] = info["bytes"]
            return legacy
    if not dry_run and not reviewed:
        raise ValueError("Review the selected model and encoder terms before --reviewed-licenses")
    from huggingface_hub import HfApi, hf_hub_download
    api = HfApi()
    sources = [model]
    if model.get("encoder"):
        sources.append(data["sources"][model["encoder"]])
    revisions = {}
    files = []
    excluded = {}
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
            if not selected(source, f.rfilename, package):
                if f.rfilename in extras:
                    excluded[f.rfilename] = f.size
                continue
            if not isinstance(f.size, int) or f.size <= 0 or f.rfilename in names:
                raise ValueError("Invalid or duplicate Hub file")
            names.add(f.rfilename)
            digest = getattr(getattr(f, "lfs", None), "sha256", None)
            files.append((repo, f.rfilename, f.size, digest))
        required = {source["file"]} if "file" in source else {source["license"]}
        if "adapter" in source and source["adapter"] != "mlx-native":
            required.add("model_index.json")
        if source.get("adapter") == "mlx-native":
            from tools.native_mlx import REQUIRED
            required.update(REQUIRED - {"LICENSE"})
            if package == "full":
                required.update(extras)
        if not required <= names:
            raise ValueError(f"Missing required Hub files for {repo}: {sorted(required - names)}")
    total = sum(f[2] for f in files)
    pending = []
    for row in files:
        _, name, size, digest = row
        if upgrading and (target / name).exists():
            verify(target / name, size, None if dry_run else digest)
        elif upgrading and name not in extras:
            raise ValueError("Incomplete existing model: " + name)
        else:
            pending.append(row)
    needed = sum(f[2] for f in pending)
    free = shutil.disk_usage(root).free
    reserve = 3 << 30
    plan.update(package_bytes=total, reused_bytes=total - needed, download_bytes=needed,
                download_gb=round(needed / 1e9, 2), download_files=[f[1] for f in pending],
                excluded_files=excluded, required_free_bytes=needed + reserve,
                sufficient_disk=free >= needed + reserve)
    if dry_run:
        return revisions
    if not plan["sufficient_disk"]:
        raise ValueError(f"Insufficient disk space for {needed} bytes plus 3 GiB reserve")
    print("Resolved Hub revisions and download bytes", revisions, needed, flush=True)
    with tempfile.TemporaryDirectory(dir=root, prefix=".install-") as tmp:
        stage = Path(tmp) / "bundle"
        for repo, name, size, digest in sorted(pending, key=lambda f:f[2]):
            try:
                path = Path(hf_hub_download(repo_id=repo, filename=name, revision=revisions[repo], local_dir=stage))
            except Exception as exc:
                if model.get("gated"):
                    raise ValueError(f"Download failed. Check network and gated access at https://huggingface.co/{repo} "
                                     "and log in with the Hugging Face CLI.") from exc
                raise
            if path.resolve() != (stage / name).resolve():
                raise ValueError("Redirected download")
            verify(path, size, digest)
        shutil.rmtree(stage / ".cache", ignore_errors=True)
        if model["adapter"] == "mlx-native":
            from safetensors import safe_open
            for file in stage.glob("*.safetensors"):
                with safe_open(str(file), framework="np") as f:
                    if not f.keys():
                        raise ValueError("Empty weight file " + file.name)
        if upgrading:
            publish_extras(stage, target, pending, model)
            return revisions
        if model.get("encoder"):
            (stage / sources[1]["file"]).rename(stage / "text_encoder/compact.safetensors")
            (stage / "studio-compact.json").write_text(json.dumps(revisions))
        if model["license"] != "LICENSE":
            license_path = stage / model["license"]
            if model.get("license_id") and model["license_id"] not in license_path.read_text(encoding="utf8").lower():
                raise ValueError("Review the changed model license")
            license_path.rename(stage / "LICENSE")
        source_info = dict(repo=model["repo"], revisions=revisions, adapter=model["adapter"], bytes=total)
        if extras:
            source_info["base_files"] = {name: size for _, name, size, _ in files if name not in extras}
            source_info["optional_files"] = {**excluded, **{name: size for _, name, size, _ in files if name in extras}}
        (stage / receipt).write_text(json.dumps(source_info, indent=2))
        inspect(stage, model)
        if model["adapter"] != "mlx-native":
            from tools.ltx_resources import weight_mib
            weight_mib(stage, ["transformer", "vae", "text_encoder"], 2)
        if target.exists() or video_registry.linked(target):
            raise ValueError("A concurrent install created the target. No files replaced.")
        stage.rename(target)
    return revisions
