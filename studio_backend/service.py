"""Shared operation boundary. Transports must not write project state directly."""
from pathlib import Path
import json
import subprocess

from tools.studio_runtime import find_tool
from .contracts import CreateProject, Bible, Render, Selection, Feedback, Slug, Rederive
from .knowledge import Knowledge
from .store import Store, Conflict
from .adapters import registry
from pydantic import TypeAdapter

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / ".cache/studio-backend"
MEDIA = {
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
    ".mp4": "video", ".mov": "video", ".mkv": "video", ".webm": "video",
    ".wav": "audio", ".flac": "audio", ".mp3": "audio", ".m4a": "audio",
}
SLUG = TypeAdapter(Slug)


class Studio:
    def __init__(self, directory=DEFAULT_DATA, root=ROOT):
        self.root = root
        self.store = Store(Path(directory))
        self.knowledge = Knowledge(root)

    def create(self, value: CreateProject, actor="owner"):
        if value.workflow not in self.knowledge.data["workflows"]:
            raise ValueError("Choose a workflow from discovery")
        return self.store.create(value, actor)

    def discover(self):
        return {"api_version": 1, "workflows": {key: val["purpose"] for key, val in
                self.knowledge.data["workflows"].items()}, **registry.capability_list(self.root),
                "model_policy": "Existing video role pins; no model names or downloads selected by the agent.",
                "skill_count": len(self.knowledge.data["skills"]),
                "review_policy": "All rendered takes are proposals. Only owner selection changes the active graph."}

    def engine_status(self):
        from tools.shot_engines import registry as inspect
        report = inspect(self.root)
        return {"hardware": report["hardware"], "routes": {
            name: {k: row[k] for k in ("available", "reason", "supports")}
            for name, row in report["routes"].items()},
            "note": "Discovery only. An available legacy route is not proof of adapter readiness."}

    def model_catalog(self, role):
        data = json.loads((self.root / "generation/models.lock.json").read_text(encoding="utf8"))
        if role not in data["roles"]:
            raise ValueError("Unknown video model role")
        rows = [dict(id=m["id"], adapter=m["adapter"], bits=m["bits"], devices=m["devices"],
                     priority=m["rank"][role], revision=m["revision"])
                for m in data["models"] if role in m["rank"]]
        return {"role": role, "models": sorted(rows, key=lambda m: -m["priority"]),
                "note": "Locked catalog, not device compatibility or installation proof; generation uses the local benchmark pin."}

    def context(self, project, query, stage):
        p = self.store.project(project)
        handoff = self.knowledge.handoff(query, p["workflow"], stage)
        bible = p["bible"]
        compact = json.dumps(bible, ensure_ascii=False)
        selected = self.store.selections(project, 12, 0)
        return {"project": project, "title": p["title"], "mode": p["mode"], "revision": p["revision"],
                "bible_excerpt": compact[:4000], "bible_truncated": len(compact) > 4000,
                "selected_takes": selected, "selections_page_limit": 12,
                **handoff, "capabilities": registry.capability_list(self.root)["operations"]}

    def import_asset(self, project, slot, path):
        # Owner CLI only. Remote transports have no arbitrary disk-read operation.
        SLUG.validate_python(slot)
        path = Path(path).expanduser().resolve(strict=True)
        kind = MEDIA.get(path.suffix.lower())
        if not kind or not path.is_file():
            raise ValueError("Choose a supported local image, audio or video file")
        self.store.project(project)
        info = subprocess.run([find_tool("ffprobe"), "-v", "error", "-protocol_whitelist", "file",
                               "-format_whitelist", "mov,matroska,webm,image2,png_pipe,jpeg_pipe,webp_pipe,wav,flac,mp3",
                               "-show_streams", "-of", "json", str(path)],
                              capture_output=True, text=True, timeout=30, check=True)
        streams = json.loads(info.stdout)["streams"]
        stream_kind = "audio" if kind == "audio" else "video"
        if not any(s["codec_type"] == stream_kind for s in streams):
            raise ValueError("File is not the declared media type")
        return self.store.import_take(project, slot, path, kind)

    def enqueue(self, project, spec: Render, actor="owner"):
        kinds = [self.store.take(project, x.take)["kind"] for x in spec.inputs]
        engine = registry.choose(self.root, spec, kinds)
        return self.store.enqueue(project, spec, actor, engine)

    def rederive(self, project, request: Rederive, actor="owner"):
        prior = self.store.take(project, request.take)
        recipe = prior["recipe"].get("operation")
        if not recipe:
            raise ValueError("Imported takes cannot be regenerated by this interface")
        data = {k: v for k, v in recipe.items() if k in Render.model_fields}
        # Resolve all named slots before enqueue; the transaction rejects selection races.
        with self.store.db() as db:
            for ref in data["inputs"]:
                if ref.get("slot"):
                    selected = self.store.current(db, project, ref["slot"])
                    if selected is None:
                        raise Conflict("Input slot no longer has a selection")
                    ref["take"] = selected
        if request.seed is not None:
            data["seed"] = request.seed
        if request.prompt is not None:
            data["prompt"] = request.prompt
        return self.enqueue(project, Render.model_validate(data), actor)

    def work_once(self):
        job = self.store.claim()
        if job is None:
            return None
        try:
            result = registry.execute(self.root, self.store, job)
        except registry.Deferred as exc:
            return self.store.finish(job, error=str(exc), deferred=True)
        except Exception as exc:
            return self.store.finish(job, error=f"{type(exc).__name__}: {str(exc)[:600]}")
        return self.store.finish(job, result=result)

    def update_bible(self, project, value: Bible):
        return self.store.update_bible(project, value, "owner")

    def select(self, project, slot, value: Selection):
        return self.store.select(project, slot, value)

    def feedback(self, project, value: Feedback, actor):
        return self.store.feedback(project, value, actor)
