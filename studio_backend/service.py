"""Shared operation boundary. Transports must not write project state directly."""
from pathlib import Path
import json
import subprocess
import tempfile
import shutil
import os

from tools.studio_runtime import find_tool
from .contracts import CreateProject, Bible, Render, Selection, Feedback, Slug, Rederive, RunDraft, ProductionRun, ProductionStep, StepInput, ReviewOptions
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
        from .pipeline import Pipeline
        self.pipeline = Pipeline(self)

    def create(self, value: CreateProject, actor="owner"):
        if value.workflow not in self.knowledge.data["workflows"]:
            raise ValueError("Choose a workflow from discovery")
        return self.store.create(value, actor)

    def discover(self):
        from .finishing import catalog as finishing_catalog
        try:
            finishing_providers = [finishing_catalog.public(row) for row in finishing_catalog.discover().values()]
        except (OSError,ValueError,RuntimeError,ImportError) as exc:
            finishing_providers = [{"reason": f"Local finishing discovery unavailable: {exc.__class__.__name__}"}]
        return {"api_version": 1, "workflows": {key: val["purpose"] for key, val in
                self.knowledge.data["workflows"].items()}, **registry.capability_list(self.root),
                "model_policy": "Video role pins; audio execution policies select installed providers. Downloads and local paths require owner configuration.",
                "audio_direction": {"plan": "audio.plan", "render": "video.audio-direct",
                                    "schema": "AudioDirection", "resource_modes": ["auto","low","balanced","quality"],
                                    "provider_modes": ["auto","prefer","strict"],
                                    "downloads": "Opt-in request and owner machine permission; no model installation by agents."},
                "finishing": {"operation": "video.finish", "options": "Render.finishing", "resolution": ["source","720p","1080p","4k"],
                              "providers": finishing_providers, "styles": ["general","cinematic","documentary","anime","illustration","commercial"],
                              "note": "Configuration is not inference proof. Use video.py finish catalog/benchmark. No agent model installation or arbitrary model paths."},
                "skill_count": len(self.knowledge.data["skills"]),
                "review_policy": "Owner review by default. Owner-authorized autonomous runs may select drafts, not claim creative approval.",
                "production_runs": {"policies": ["manual", "technical-preview", "local-vision"], "schema": "ProductionRun"}}

    def engine_status(self):
        from tools.shot_engines import registry as inspect
        report = inspect(self.root)
        return {"hardware": report["hardware"], "routes": {
            name: {k: row[k] for k in ("available", "reason", "supports")}
            for name, row in report["routes"].items()},
            "note": "Discovery only. An available legacy route is not proof of adapter readiness."}

    def model_catalog(self, role):
        from tools import video_catalog
        data = video_catalog.load()
        if role not in data["roles"]:
            raise ValueError("Unknown video model role")
        rows = [dict(id=m["id"], adapter=m["adapter"], bits=m["bits"], devices=m["devices"],
                     priority=m["rank"][role], revision=m["revision"], repo=m["repo"],
                     source=m.get("source", "repository-lock"), tasks=m["tasks"], audio=bool(m.get("audio")))
                for m in data["models"] if role in m["rank"]]
        saved = None if os.getenv("STUDIO_VIDEO_CATALOG") else video_catalog.snapshot()
        summary = {"provider":"huggingface", "refreshed_at":saved["refreshed_at"],
                   "indexed":len(saved["index"]), "candidates":len(saved["models"])} if saved else None
        from .workflows import inventory
        return {"role": role, "workflows": inventory(role), "models": sorted(rows, key=lambda m: -m["priority"]), "index":summary,
                "note": "Offline lock plus locally discovered candidates. Not hardware or quality proof; generation uses a local benchmark pin. Refresh with video.py catalog --online."}

    def model_status(self, role, bits=None):
        catalog = self.model_catalog(role)
        python = registry.video_python(self.root)
        if not python:
            return {**catalog, "configured": False, "reason": "Provision the local video runtime explicitly"}
        # Check only: no downloads, benchmark, role pin mutation or network requests.
        # Verify full pin content even on disk-heavy models.
        with tempfile.TemporaryDirectory(dir=self.store.directory) as tmp:
            report = Path(tmp)/"report"
            cmd = [str(python), "-Es", str(self.root/"video.py"), "check", "--role", role, "--report-dir", str(report)]
            if bits is not None:
                if bits not in (4,8,16):
                    raise ValueError("Use 4, 8 or 16 bits")
                cmd += ["--bits", str(bits)]
            try:
                process = subprocess.run(cmd, cwd=self.root, capture_output=True, timeout=300, text=True,
                                         env=dict(os.environ,HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1"))
            except subprocess.TimeoutExpired:
                return {**catalog, "configured": True, "check": {
                    "status":"deferred", "render_ready":False,
                    "reason":"Pin verification timed out. Run video.py check locally."}}
            path = report/"report.json"
            if not path.is_file():
                return {**catalog, "configured": False, "reason": (process.stderr or process.stdout)[-400:]}
            data = json.loads(path.read_text(encoding="utf8"))
            return {**catalog, "configured": True, "check": {k:data[k] for k in (
                "hardware", "status", "model", "saved_default", "backend", "installed", "render_ready",
                "hardware_compatible", "render_blockers", "candidates", "recommendations",
                "pin_valid", "pin_blockers", "benchmark_ready", "any_benchmark_ready", "waiting_for_memory", "reason") if k in data}}

    def voices(self):
        from tools import neural_voice
        return {"aligned": [{"id":name,"present":(neural_voice.home()/name/"model.onnx").is_file()}
                            for name in neural_voice.CATALOG["voices"]],
                "aligned_runtime": neural_voice.runtime().is_file(), "qwen_ready": neural_voice.qwen_ready(),
                "note":"Presence is not hash or inference proof. No downloads; choose a local named cast."}

    def context(self, project, query, stage, budget=10000):
        if not 4000 <= budget <= 16000:
            raise ValueError("Context budget must be 4000–16000 characters")
        p = self.store.project(project)
        handoff = self.knowledge.handoff(query[:1000], p["workflow"], stage)
        bible = p["bible"]
        compact = json.dumps(bible, ensure_ascii=False)
        domains = {
            "brief": {"direction"}, "research": {"direction"}, "story": {"direction", "production"},
            "development": {"direction", "production"}, "screenplay": {"direction"},
            "direction": {"direction", "visuals", "production"}, "visuals": {"visuals", "production", "review"},
            "narration": {"audio"}, "review": {"review", "finishing", "assembly"},
            "release": {"finishing", "assembly"}, "learn": {"review"},
        }.get(stage, set())
        capabilities = registry.capability_list(self.root,domains)["operations"]
        selections = self.store.selections(project, 100, 0)
        terms = set(query.lower().split())
        selections.sort(key=lambda r: (not bool(terms & set(r["slot"].replace("-", " ").split())), r["slot"]))
        selected = selections[:12]
        # Include only recent version-specific review notes for current selected takes.
        with self.store.db() as db:
            events = [json.loads(r["detail"]) for r in db.execute(
                "SELECT detail FROM event WHERE project=? AND operation='take.feedback' ORDER BY seq DESC LIMIT 30", (project,))]
        ids = {r["take"] for r in selected}
        feedback = [{"take": r["take"], "decision": r.get("decision"), "note": r.get("note", "")[:300]}
                    for r in events if r.get("take") in ids][:4]
        context = {"project": project, "title": p["title"], "mode": p["mode"], "revision": p["revision"],
                   "bible_excerpt": compact[:4000], "bible_truncated": len(compact) > 4000,
                   "selected_takes": selected, "selections_page_limit": 12,
                   **handoff, "capabilities": capabilities, "recent_feedback": feedback,
                   "budget_chars": budget, "context_truncated": False}
        def length():
            return len(json.dumps(context, ensure_ascii=False, separators=(",", ":")))
        # Preserve the lead skill, stage contract and Bible, dropping optional detail first.
        for field, minimum in (("recent_feedback", 0), ("selected_takes", 2), ("skills", 1),
                               ("lead_resources", 1), ("guides", 1), ("capabilities", 1)):
            while length() > budget and len(context[field]) > minimum:
                context[field].pop()
                context["context_truncated"] = True
        if length() > budget:
            context["bible_excerpt"] = context["bible_excerpt"][:max(0, len(context["bible_excerpt"])-(length()-budget)-100)]
            context["bible_truncated"] = True
            context["context_truncated"] = True
        return context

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

    def import_scene(self, project, slot, path):
        # Explicit, owner-only local trust action. Agents cannot register code or paths.
        SLUG.validate_python(slot)
        path = Path(path).expanduser().resolve(strict=True)
        kind = {".blend":"scene.blender", ".blood":"scene.bloodshot"}.get(path.suffix.lower())
        if not kind or not path.is_file():
            raise ValueError("Choose a trusted self-contained .blend or tracked .blood source")
        return self.store.import_take(project, slot, path, kind, actor="owner")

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
        if recipe.get("context_from_bible"):
            data["context"] = ""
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

    def draft_run(self, project, request: RunDraft):
        p = self.store.project(project)
        if p["revision"] != request.expected_revision:
            raise Conflict("Bible changed; refresh the draft")
        # A draft performs no rendering and does not authorize unattended selection.
        common = dict(prompt=request.prompt, production=request.production, frames=request.frames,
                      bits=request.bits, timeout_seconds=request.timeout_seconds)
        cap = "production.episode" if request.production.format == "episode" else "production.film"
        steps = [
            ProductionStep(id="plan", operation=Render(capability="production.plan", slot="storyboard", **common)),
            ProductionStep(id="film", operation=Render(capability=cap, slot="picture" if request.tracks or request.finishing else "master", **common),
                           sources=[StepInput(step="plan"), *[StepInput(take=r.take, slot=r.slot) for r in request.footage]])
        ]
        if request.sound or request.tracks:
            if not request.sound or len(request.tracks) != (len(request.sound.layers) or 1):
                raise ValueError("Provide sound options and one managed track per layer")
            steps.append(ProductionStep(id="mix", operation=Render(capability="video.sound", slot="sound-picture" if request.finishing else "master",
                sound=request.sound), sources=[StepInput(step="film"),
                *[StepInput(take=r.take, slot=r.slot) for r in request.tracks]]))
            steps.append(ProductionStep(id="mix-review", operation=Render(capability="video.review",
                slot="mix-review", prompt=request.prompt, review=ReviewOptions(require_audio=True)),
                sources=[StepInput(step="mix")]))
        if request.finishing is not None:
            steps.append(ProductionStep(id="finish", operation=Render(capability="video.finish",slot="master",
                finishing=request.finishing,timeout_seconds=request.timeout_seconds),
                sources=[StepInput(step="mix" if request.tracks else "film")]))
        return ProductionRun(title=request.title, expected_revision=request.expected_revision,
                             policy=request.policy, steps=steps)

    def work_once(self):
        self.pipeline.advance_all()
        job = self.store.claim()
        if job is None:
            return None
        try:
            result = registry.execute(self.root, self.store, job)
        except registry.Deferred as exc:
            result = self.store.finish(job, error=str(exc), deferred=True)
        except KeyboardInterrupt:
            self.store.finish(job, error="Worker interrupted")
            raise
        except Exception as exc:
            result = self.store.finish(job, error=f"{type(exc).__name__}: {str(exc)[:600]}")
        else:
            result = self.store.finish(job, result=result)
        self.pipeline.advance_all()
        return result

    def export(self, project, take, destination, allow_stale=False):
        row = self.store.take(project, take)
        if row["stale"] and not allow_stale:
            raise Conflict("Take is stale; explicitly allow stale preview export")
        if not self.store.valid_blob(row["blob"]):
            raise ValueError("Artifact blob is missing or corrupt")
        destination = Path(destination).expanduser().resolve()
        destination.mkdir(parents=True, exist_ok=False)
        output = destination / ("artifact" + row["extension"])
        shutil.copyfile(self.store.blobs / row["blob"], output)
        result = {"project":project,"take":take,"kind":row["kind"],"sha256":row["blob"],
                  "selected":row["selected"],"stale":row["stale"],"artifact":output.name,
                  "recipe":row["recipe"],"inputs":row["inputs"]}
        (destination/"manifest.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
        return {**result,"directory":str(destination)}

    def report_page(self, project, take, offset=0, chars=8000, revision=None):
        row = self.store.take(project, take)
        receipt = row["recipe"].get("receipt", {})
        if row["kind"] == "report":
            path = self.store.blobs / row["blob"]
            expected = row["blob"]
        elif receipt.get("report"):
            path = self.store.directory / receipt["report"]
            expected = receipt.get("report_sha256")
            if not path.resolve().is_relative_to(self.store.jobs.resolve()):
                raise ValueError("Invalid receipt path")
        else:
            raise KeyError("No report for this take")
        page = self.knowledge.page(path, offset, chars, revision)
        if expected and expected != page["sha256"]:
            raise Conflict("Saved report changed")
        return {"take": take, **page}

    def job_log(self, project, job, chars=4000):
        if not 1 <= chars <= 12000:
            raise ValueError("Log limit must be 1–12000 characters")
        self.store.job(project, job)
        path = self.store.jobs / job / "engine.log"
        if not path.is_file():
            return {"job": job, "text": "", "available": False}
        with path.open("rb") as f:
            f.seek(max(0, path.stat().st_size - chars*4))
            data = f.read(chars*4).decode("utf8", errors="replace")[-chars:]
        return {"job": job, "text": data, "available": True}

    def update_bible(self, project, value: Bible):
        return self.store.update_bible(project, value, "owner")

    def select(self, project, slot, value: Selection):
        return self.store.select(project, slot, value)

    def feedback(self, project, value: Feedback, actor):
        return self.store.feedback(project, value, actor)
