"""A local stdio MCP bridge. Never gives agents shell, arbitrary paths or approval rights."""
from mcp.server.fastmcp import FastMCP

from .contracts import CreateProject, Render, Feedback, Rederive, RunDraft, ProductionRun
from .service import Studio


def build_server(studio: Studio):
    mcp = FastMCP("Rushes", instructions=(
        "Start with discover and task_context. Read only the relevant canonical skills via skill_page. "
        "Use enqueue to create proposals; polls are explicit. Do not claim a proposal is approved. "
        "The owner controls selections and the worker. No publishing or remote providers."))

    @mcp.tool()
    def discover() -> dict:
        """List workflows and callable local capabilities with their availability."""
        return studio.discover()

    @mcp.tool()
    def engine_status() -> dict:
        """Discover hardware and legacy runtime routes; this does not install or benchmark."""
        return studio.engine_status()

    @mcp.tool()
    def model_catalog(role: str = "cinematic") -> dict:
        """Read the existing role model catalog. Runtime pin selection remains device-aware."""
        return studio.model_catalog(role)

    @mcp.tool()
    def model_status(role: str = "cinematic", bits: int | None = None) -> dict:
        """Check the configured local video runtime, device and saved role pin without downloads."""
        return studio.model_status(role, bits)

    @mcp.tool()
    def voices() -> dict:
        """Discover installed named voice packs and runtime availability."""
        return studio.voices()

    @mcp.tool()
    def projects(offset: int = 0) -> list[dict]:
        """List projects, 30 at a time."""
        return studio.store.list_projects(30, max(0, offset))

    @mcp.tool()
    def create_project(value: CreateProject) -> dict:
        """Create a project. Owner supplies the creative bible via CLI or HTTP."""
        return studio.create(value, "agent")

    @mcp.tool()
    def task_context(project: str, query: str, stage: str = "brief", budget: int = 10000) -> dict:
        """Get a bounded brief excerpt, current dependencies, stage contract and relevant skill descriptors."""
        return studio.context(project, query[:1000], stage, budget)

    @mcp.tool()
    def skill_search(query: str, workflow: str | None = None, stage: str | None = None) -> list[dict]:
        """Discover task-matched skills; does not load their instructions."""
        return studio.knowledge.search(query[:1000], workflow, stage)

    @mcp.tool()
    def skill_page(skill: str, resource: str = "SKILL.md", offset: int = 0,
                   chars: int = 8000, revision: str | None = None) -> dict:
        """Read a bounded page of a canonical skill or its local text reference."""
        return studio.knowledge.read(skill, resource, offset, chars, revision)

    @mcp.tool()
    def guide_search(query: str = "") -> list[str]:
        """Discover canonical guides by topic."""
        return studio.knowledge.guides(query[:1000])

    @mcp.tool()
    def guide_page(guide: str, offset: int = 0, chars: int = 8000, revision: str | None = None) -> dict:
        """Read a bounded page from a canonical documentation or workflow guide."""
        return studio.knowledge.guide_page(guide, offset, chars, revision)

    @mcp.tool()
    def project_bible(project: str) -> dict:
        """Read the full creative bible when the task requires it."""
        p = studio.store.project(project)
        return {"revision": p["revision"], "bible": p["bible"]}

    @mcp.tool()
    def takes(project: str, slot: str | None = None, offset: int = 0) -> list[dict]:
        """List take candidates, their selection and staleness, 30 at a time."""
        return studio.store.list_takes(project, 30, max(0, offset), slot)

    @mcp.tool()
    def inspect_take(project: str, take: str) -> dict:
        """Read the exact recipe, input relations, media hash, and review state."""
        return studio.store.take(project, take)

    @mcp.tool()
    def enqueue(project: str, value: Render) -> dict:
        """Queue an isolated render using a registered capability. Returns a durable job ID."""
        return studio.enqueue(project, value, "agent")

    @mcp.tool()
    def rederive(project: str, value: Rederive) -> dict:
        """Rerun an existing recipe against current selected dependencies, optionally varying seed or prompt."""
        return studio.rederive(project, value, "agent")

    @mcp.tool()
    def job_status(project: str, job: str) -> dict:
        """Poll a compact job status; successful outputs are proposed takes."""
        row = studio.store.job(project, job)
        spec = row.pop("spec")
        row.update(capability=spec["capability"],slot=spec["slot"])
        return row

    @mcp.tool()
    def feedback(project: str, value: Feedback) -> dict:
        """Attach version-specific review notes or rejection; approval is owner-only."""
        return studio.feedback(project, value, "agent")

    @mcp.tool()
    def history(project: str, after: int = 0) -> list[dict]:
        """Read recent operation history, 30 items after the cursor."""
        return studio.store.events(project, max(0, after), 30)

    @mcp.tool()
    def skill_resources(skill: str, query: str = "") -> list[str]:
        """Find relevant canonical text references without including their contents."""
        return studio.knowledge.resources(skill, query[:1000])

    @mcp.tool()
    def draft_run(project: str, value: RunDraft) -> dict:
        """Draft a storyboard-to-film/episode recipe. Does not enqueue or authorize a run."""
        return studio.draft_run(project, value).model_dump(mode="json")

    @mcp.tool()
    def create_run(project: str, value: ProductionRun) -> dict:
        """Start a manual-review production plan; only owner CLI/HTTP can authorize autonomous draft selection."""
        return studio.pipeline.create(project, value, "agent")

    @mcp.tool()
    def runs(project: str, offset: int = 0) -> list[dict]:
        """List durable runs, 30 per page."""
        return studio.pipeline.list(project, max(0, offset))

    @mcp.tool()
    def run_status(project: str, run: str, offset: int = 0) -> dict:
        """Read step status, jobs, candidate takes, review blocks and attempt budgets."""
        return studio.pipeline.status(project, run,max(0,offset))

    @mcp.tool()
    def run_plan_page(project: str, run: str, offset: int = 0, chars: int = 8000, revision: str | None = None) -> dict:
        """Read the immutable production recipe only when needed, with bounded paging."""
        return studio.pipeline.plan_page(project,run,offset,chars,revision)

    @mcp.tool()
    def report_page(project: str, take: str, offset: int = 0, chars: int = 8000, revision: str | None = None) -> dict:
        """Read a bounded page of an immutable take report or verified recipe output."""
        return studio.report_page(project, take, offset, chars, revision)

    @mcp.tool()
    def job_log(project: str, job: str, chars: int = 4000) -> dict:
        """Inspect a bounded tail of a local job log for a specific failure or deferral."""
        return studio.job_log(project, job, chars)

    return mcp
