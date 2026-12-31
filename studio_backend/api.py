"""Loopback HTTP API; all endpoints use the same services as MCP and CLI."""
import secrets

from fastapi import FastAPI, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .contracts import CreateProject, Bible, Render, Selection, UndoSelection, Feedback, Rederive, RunDraft, ProductionRun, RunDecision
from .service import Studio
from .store import Conflict


def create_app(studio: Studio, owner_token: str, agent_token: str | None = None):
    if len(owner_token) < 32 or (agent_token is not None and
                                (len(agent_token) < 32 or agent_token == owner_token)):
        raise ValueError("Use distinct bearer tokens of at least 32 characters")
    app = FastAPI(title="Rushes Production API", version="0.1.0", docs_url=None, redoc_url=None,
                  openapi_url=None)

    @app.middleware("http")
    async def loopback(request: Request, call_next):
        # Host check prevents DNS rebinding. No browser cross-origin requests yet.
        host = request.headers.get("host", "").split(":")[0]
        if host not in {"127.0.0.1", "localhost"} or request.headers.get("origin"):
            return JSONResponse({"error": "Local same-client API only"}, status_code=403)
        return await call_next(request)

    bearer = HTTPBearer(auto_error=False)
    def actor(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
        if credentials is None:
            raise HTTPException(401, "Bearer token required")
        token = credentials.credentials
        if secrets.compare_digest(token.encode(), owner_token.encode()):
            return "owner"
        if agent_token and secrets.compare_digest(token.encode(), agent_token.encode()):
            return "agent"
        raise HTTPException(401, "Bearer token required")

    def owner(who: str = Depends(actor)):
        if who != "owner":
            raise HTTPException(403, "Owner permission required")
        return who

    @app.exception_handler(KeyError)
    async def missing(request, exc):
        return JSONResponse({"error": str(exc)}, 404)

    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse({"error": str(exc)}, 409)

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return JSONResponse({"error": str(exc)}, 422)

    @app.get("/v1/schema")
    def schema(who=Depends(actor)):
        return app.openapi()

    @app.get("/v1/discover")
    def discover(who=Depends(actor)):
        return studio.discover()

    @app.get("/v1/engines")
    def engines(who=Depends(actor)):
        return studio.engine_status()

    @app.get("/v1/models")
    def models(role: str = "cinematic", check: bool = False, bits: int | None = None, who=Depends(actor)):
        return studio.model_status(role,bits) if check else studio.model_catalog(role)

    @app.get("/v1/voices")
    def voices(who=Depends(actor)):
        return studio.voices()

    @app.get("/v1/skills")
    def skills(q: str = Query(max_length=1000), workflow: str | None = None, stage: str | None = None,
               limit: int = Query(5, ge=1, le=12), who=Depends(actor)):
        return studio.knowledge.search(q, workflow, stage, limit)

    @app.get("/v1/skills/{skill}")
    def skill_page(skill: str, resource: str = "SKILL.md", offset: int = 0,
                   chars: int = Query(8000, ge=1, le=12000), revision: str | None = None, who=Depends(actor)):
        return studio.knowledge.read(skill, resource, offset, chars, revision)

    @app.get("/v1/guides")
    def guides(q: str = Query("", max_length=1000), who=Depends(actor)):
        return studio.knowledge.guides(q)

    @app.get("/v1/guide")
    def guide_page(guide: str, offset: int = 0, chars: int = Query(8000, ge=1, le=12000),
                   revision: str | None = None, who=Depends(actor)):
        return studio.knowledge.guide_page(guide, offset, chars, revision)

    @app.post("/v1/projects", status_code=201)
    def create(value: CreateProject, who=Depends(actor)):
        return studio.create(value, who)

    @app.get("/v1/projects")
    def projects(limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0), who=Depends(actor)):
        return studio.store.list_projects(limit, offset)

    @app.get("/v1/projects/{project}")
    def project_info(project: str, who=Depends(actor)):
        return studio.store.project(project)

    @app.put("/v1/projects/{project}/bible")
    def bible(project: str, value: Bible, who=Depends(owner)):
        return studio.update_bible(project, value)

    @app.get("/v1/projects/{project}/context")
    def context(project: str, q: str = Query(max_length=1000), stage: str = "brief", budget: int = Query(10000, ge=4000, le=16000), who=Depends(actor)):
        return studio.context(project, q, stage, budget)

    @app.get("/v1/projects/{project}/takes")
    def takes(project: str, slot: str | None = None, limit: int = Query(30, ge=1, le=100),
              offset: int = Query(0, ge=0), who=Depends(actor)):
        return studio.store.list_takes(project, limit, offset, slot)

    @app.get("/v1/projects/{project}/takes/{take}")
    def take_info(project: str, take: str, who=Depends(actor)):
        return studio.store.take(project, take)

    @app.get("/v1/projects/{project}/takes/{take}/media")
    def media(project: str, take: str, who=Depends(actor)):
        row = studio.store.take(project, take)
        path = studio.store.blobs / row["blob"]
        if not path.is_file():
            raise HTTPException(404, "Media missing")
        return FileResponse(path, filename=row["id"]+row["extension"])

    @app.get("/v1/projects/{project}/selections")
    def selections(project: str, limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0), who=Depends(actor)):
        return studio.store.selections(project, limit, offset)

    @app.put("/v1/projects/{project}/selections/{slot}")
    def select(project: str, slot: str, value: Selection, who=Depends(owner)):
        return studio.select(project, slot, value)

    @app.post("/v1/projects/{project}/selections/{slot}/undo")
    def undo(project: str, slot: str, value: UndoSelection, who=Depends(owner)):
        return studio.store.undo(project, slot, value.expected)

    @app.post("/v1/projects/{project}/feedback")
    def feedback(project: str, value: Feedback, who=Depends(actor)):
        return studio.feedback(project, value, who)

    @app.get("/v1/projects/{project}/events")
    def events(project: str, after: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100), who=Depends(actor)):
        return studio.store.events(project, after, limit)

    @app.post("/v1/projects/{project}/jobs", status_code=202)
    def enqueue(project: str, value: Render, who=Depends(actor)):
        return studio.enqueue(project, value, who)

    @app.post("/v1/projects/{project}/rederive", status_code=202)
    def rederive(project: str, value: Rederive, who=Depends(actor)):
        return studio.rederive(project, value, who)

    @app.get("/v1/projects/{project}/jobs")
    def jobs(project: str, limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0), who=Depends(actor)):
        return studio.store.list_jobs(project, limit, offset)

    @app.get("/v1/projects/{project}/jobs/{job}")
    def job_status(project: str, job: str, who=Depends(actor)):
        return studio.store.job(project, job)

    @app.post("/v1/projects/{project}/jobs/{job}/cancel")
    def cancel(project: str, job: str, who=Depends(actor)):
        return studio.store.cancel(project, job, who)

    @app.get("/v1/skills/{skill}/resources")
    def skill_resources(skill: str, q: str = Query("", max_length=1000), who=Depends(actor)):
        return studio.knowledge.resources(skill, q)

    @app.get("/v1/projects/{project}/takes/{take}/report")
    def report(project: str, take: str, offset: int = 0, chars: int = Query(8000, ge=1, le=12000),
               revision: str | None = None, who=Depends(actor)):
        return studio.report_page(project, take, offset, chars, revision)

    @app.get("/v1/projects/{project}/jobs/{job}/log")
    def log(project: str, job: str, chars: int = Query(4000, ge=1, le=12000), who=Depends(actor)):
        return studio.job_log(project, job, chars)

    @app.post("/v1/projects/{project}/jobs/{job}/retry", status_code=202)
    def retry(project: str, job: str, who=Depends(owner)):
        return studio.store.retry(project, job, who)

    @app.post("/v1/projects/{project}/run-draft")
    def draft(project: str, value: RunDraft, who=Depends(actor)):
        return studio.draft_run(project, value)

    @app.post("/v1/projects/{project}/runs", status_code=201)
    def create_run(project: str, value: ProductionRun, who=Depends(actor)):
        return studio.pipeline.create(project, value, who)

    @app.get("/v1/projects/{project}/runs")
    def runs(project: str, offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100), who=Depends(actor)):
        return studio.pipeline.list(project, offset, limit)

    @app.get("/v1/projects/{project}/runs/{run}")
    def run_status(project: str, run: str, offset: int = Query(0,ge=0), limit: int = Query(30,ge=1,le=100), who=Depends(actor)):
        return studio.pipeline.status(project, run,offset,limit)

    @app.get("/v1/projects/{project}/runs/{run}/plan")
    def run_plan(project: str, run: str, offset: int = 0, chars: int = Query(8000,ge=1,le=12000), revision: str|None = None, who=Depends(actor)):
        return studio.pipeline.plan_page(project,run,offset,chars,revision)

    @app.post("/v1/projects/{project}/runs/{run}/steps/{step}/decision")
    def decide(project: str, run: str, step: str, value: RunDecision, who=Depends(owner)):
        return studio.pipeline.decide(project, run, step, value)

    @app.post("/v1/projects/{project}/runs/{run}/resume")
    def resume_run(project: str, run: str, who=Depends(owner)):
        return studio.pipeline.resume(project, run)

    @app.post("/v1/projects/{project}/runs/{run}/cancel")
    def cancel_run(project: str, run: str, who=Depends(owner)):
        return studio.pipeline.cancel(project, run)

    return app
