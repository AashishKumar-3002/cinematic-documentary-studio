# Backend foundation (B1)

Rushes now has a local server, a typed operation boundary, an immutable take graph,
a durable queue and a scoped knowledge interface. This is a migration slice, not a
claim that the entire legacy production system or its quality issues are solved.

## Architecture

| Layer | New home / responsibility | Existing infrastructure |
| --- | --- | --- |
| Creative intelligence | `studio_backend/knowledge.py`, project bible, task context | All 40 canonical skills, hub catalog, production guides |
| Production orchestration | `contracts.py`, `service.py`, `store.py` | Existing story, production and episode planners (not yet migrated) |
| Execution | `adapters/` registry and isolated worker | FFmpeg cut room; local video role pins; other engine discovery |
| Post-production | Hold/conform, trim, cuts, proposal/feedback records | Existing editor, shot review, sound, enhancement, RIFE and longform tools remain |
| Interface | `api.py`, `mcp_server.py`, `__main__.py` | Phase 8 frontend is unchanged |

The single shared backend accepts requests from the owner CLI, HTTP clients, and
local MCP agents. They share the same SQLite database. Engines never write that
database; they return managed artifacts and receipts. This keeps domain logic
out of the future desktop/browser UI and avoids replacing proven Python inference
integrations with a new runtime.

```mermaid
flowchart TD
    A["CLI / REST / MCP"] --> B["Typed operations"]
    B --> C["Project graph and job queue"]
    B --> D["Task-scoped knowledge"]
    C --> E["Local worker and registry"]
    E --> F["Existing engines"]
    F --> G["Content-addressed artifacts"]
    G --> C
```

## Run locally

Python 3.11 or 3.12, Git, and FFmpeg/FFprobe are needed for the manual demonstration.
Use an independent virtual environment; the existing video runtime keeps its own
environment, pins and weights.

macOS/Linux:

```sh
python3.12 -m venv .cache/backend-venv
source .cache/backend-venv/bin/activate
python -m pip install -r requirements/backend.txt
python -m studio_backend discover
```

Windows PowerShell:

```powershell
py -3.12 -m venv .cache/backend-venv
. .cache/backend-venv/Scripts/Activate.ps1
python -m pip install -r requirements/backend.txt
python -m studio_backend discover
```

### Validate the full local loop

```sh
python -m studio_backend.demo
python -m unittest discover -s tests/backend -t . -v
```

The smoke demo creates its **own** isolated store beneath
`.cache/studio-backend/demos/`. It uses synthetic silent color cards, imports a design,
renders a hold, composes a cut, selects a revised design, checks staleness through
the graph and regenerates the shot as a new proposal. It does not download models or
claim to validate film quality.

### Use the CLI

```sh
python -m studio_backend new my-project --title "My video" --workflow custom
python -m studio_backend context my-project "Plan a cinematic scene" --stage direction
python -m studio_backend engines
python -m studio_backend models --role cinematic
python -m studio_backend import my-project reference /path/to/your-image.png
```

The import prints a take ID. Select it explicitly:

```sh
python -m studio_backend select my-project reference TAKE_ID
```

Write a JSON file named `shot.json` with the actual TAKE_ID:

```json
{
  "capability": "video.hold",
  "slot": "opening",
  "inputs": [{"take": "TAKE_ID", "slot": "reference"}]
}
```

```sh
python -m studio_backend submit my-project shot.json
python -m studio_backend work
python -m studio_backend jobs my-project
python -m studio_backend takes my-project
python -m studio_backend selections my-project
python -m studio_backend history my-project
```

`work` consumes one queued job; `work --loop` polls for new jobs. For long-lived
interactive use run the worker in a dedicated terminal. Job success is technical
completion, not visual approval. Select a take only after review. To replace a
selection, supply `--expected CURRENT_TAKE_ID`; stale descendants will be marked.
Use `undo PROJECT SLOT CURRENT_TAKE_ID` to restore the previous selection. To
rebuild one descendant, submit `rederive PROJECT recipe.json` with
`{"take":"OLD_SHOT_TAKE_ID"}`. Optional seed and prompt overrides create variants.
Only named slot dependencies are resolved forward; explicit pinned historical inputs
remain pinned. Upstream stale inputs must first be replaced.

The bible can be updated by the owner with
`python -m studio_backend bible PROJECT bible.json`:

```json
{
  "expected_revision": 0,
  "brief": "Create an original video about a coastal town.",
  "style": "Naturalistic lighting and deliberate camera movement.",
  "continuity": {"location": "Harbour at dawn"},
  "constraints": ["Use locally available engines"],
  "acceptance": ["Stable character appearance", "Appropriate pacing", "Clear audio if required"]
}
```

### HTTP server and external agents

Generate two distinct random secrets using
`python -c "import secrets; print(secrets.token_urlsafe(32))"`. Set
`RUSHES_OWNER_TOKEN` and optionally `RUSHES_AGENT_TOKEN` in the server terminal
using your OS's environment-variable syntax. Do not commit them.

```sh
python -m studio_backend serve --port 8787
```

The server binds only to 127.0.0.1. Every API request requires
`Authorization: Bearer <token>`. The agent credential cannot select takes or edit
the bible. Both clients can read project state and submit jobs; an owner runs
`python -m studio_backend work --loop` in another terminal. The server blocks
cross-origin and non-loopback Host requests; it is not an internet service.

Example endpoints (see authenticated `GET /v1/schema` for OpenAPI schemas):

| Endpoint | Purpose |
| --- | --- |
| GET /v1/discover | Connected operations, workflow and policy |
| GET /v1/engines | Existing machine and engine discovery |
| GET /v1/models?role=cinematic | Existing revision-locked catalog, not a benchmark |
| GET /v1/skills?q=anime | Ranked skill descriptors |
| GET /v1/skills/video-director | Paged canonical skill |
| GET /v1/guides?q=director | Relevant guide names |
| GET /v1/guide?guide=docs/DIRECTOR.md | Paged guide |
| POST /v1/projects | Create a persistent project |
| GET /v1/projects/{id}/context?q=camera&stage=direction | Task handoff and bounded brief |
| POST /v1/projects/{id}/jobs | Queue a typed operation |
| GET /v1/projects/{id}/jobs/{job} | Poll status and output take ID |
| GET /v1/projects/{id}/takes/{take}/media | Retrieve authenticated artifact |
| POST /v1/projects/{id}/rederive | Selectively generate a replacement proposal |
| PUT /v1/projects/{id}/selections/{slot} | Owner-only active take replacement |
| GET /v1/projects/{id}/events | Audit log |

MCP uses the official Python SDK over **local stdio**, not public HTTP tunneling.
For a desktop or coding agent which supports local MCP process configuration,
use an absolute path to your backend venv's Python. Set `cwd` to the repository
if the client supports it; alternatively launch this module from the checkout.
For clients without a cwd setting, use the interpreter with
`-c "import sys; sys.path.insert(0, '/absolute/repo'); from studio_backend.__main__ import main; main(['mcp'])"`.
A typical local MCP client entry (replace paths; client settings formats vary):

```json
{
  "mcpServers": {
    "rushes": {
      "command": "/absolute/repo/.cache/backend-venv/bin/python",
      "args": ["-m", "studio_backend", "mcp"],
      "cwd": "/absolute/repo"
    }
  }
}
```

On Windows use the venv's `Scripts/python.exe`. Set `RUSHES_DATA` consistently
across the server, CLI, and worker if using a custom store. When the client is
connected, ask it to call `discover`, `projects` and `task_context` rather than
reading this repository. See [agent contract](../hub/AGENT_API.md).
Browser-hosted ChatGPT cannot automatically reach your Mac's localhost or spawn
this process. A separately secured connection/authentication design is needed
for cloud-hosted agents; do not expose this local server publicly.

## Connected execution

| Capability | Inputs | Execution |
| --- | --- | --- |
| video.hold | One image | Existing cut room, silent 3-second 720p/24 |
| video.compose | Ordered video takes, optional frame ranges | Existing cut room, 720p/24 conform with source audio or silence |
| video.generate | Prompt; role, seed, frames, optional bits | Existing video.py generate, pre-benchmarked role pin |
| video.animate | One image and prompt | Existing video.py generate, image-to-video role pin |

For genuine neural generation the existing model environment and role pin must
already work on your machine. `video.py catalog` and `video.py check` remain the
original ways to inspect and provision it. If image-to-video lacks a benchmark
pin, explicitly benchmark that role using the existing `video.py auto` workflow
after inspecting its download plan and licences. The backend **never** runs
setup, install, auto or model downloads on behalf of a render request.
`configured` means the runtime was found, not that its models fit memory or passed
inference. LTX inference was not tested on the user's Mac or Windows GPU in B1.
The deterministic conform is intended to verify connected execution, not production-quality
upscaling or motion. Existing higher-quality finishing paths have not been migrated.

## Data and guarantees

- Default state: `.cache/studio-backend/` (already ignored by Git); SQLite is the
  authoritative state for new backend projects. Blobs are SHA-256 addressed and
  takes identify immutable content, recipes and relations. Different execution
  receipts can identify distinct takes even if their media bytes deduplicate.
- The op log records creation, revisions, selections, user notes and job state.
  Selection changes are optimistic-concurrency checked. Undo applies to selections,
  not arbitrary database edits. A stale take remains inspectable.
- A single worker job runs per store; the pending queue has backpressure at 32
  jobs, not a generation quota. Jobs have bounded wall-clock timeouts, local logs
  and explicit failure/deferred states. Queued jobs can be cancelled. Running
  cancellation and unattended crash recovery are not implemented; after verifying
  that all worker/engine processes stopped, use `recover PROJECT JOB --worker-stopped`.
  Raw files and receipts are retained; no automatic garbage collection.
- The backend has no payment, publishing, user-account, arbitrary command or
  arbitrary disk-read API. Owner imports are available via CLI; the local process
  is not an OS-level sandbox for untrusted third-party engines or media.
- Skill retrieval uses catalog names, frontmatter, stage rules and task vocabulary.
  It is deterministic, offline and paginated, not a neural semantic search. It
  returns at most five default descriptors and no full skill bodies until asked.
  Guide pages and skill pages are bounded by character count, not a guaranteed
  tokenizer-specific budget. All 40 original skills and upstream resources remain.
- Both modes use the same take model; autonomous scheduling is not implemented
  beyond the manually started job worker. Owner selection and approval are distinct
  from technical checks. The bible revision is attached to a render recipe; slot
  changes propagate staleness. Automatic semantic invalidation from changing
  arbitrary bible fields is future work.

## Backend-only roadmap (frontend frozen for now)

1. **B2 — Production orchestration:** adapt story/director, episode/continuity, native
   image models, sound/voice, animation and existing production jobs into the
   registered operation API; align old project.json/episode.json with a reversible
   importer. Migrate legacy state writers only after equivalence tests.
2. **B3 — Production quality:** register neutral quality checks, semantic vision,
   temporal consistency and corrective strategies; verify actual footage on
   Apple M4 and Windows RTX 3050. Implement selection/re-derivation with actual
   character images and multi-shot video, not just synthetic media.
3. **B4 — Autonomous controller:** create goal-directed plans, checkpointed
   execution, bounded retries, explicit review gates and budget policies.
   Agent-assisted and autonomous operation share the same API and graph.
4. **B5 — Backend packaging and operational reliability:** make the CLI, worker,
   local API and MCP reproducibly installable and testable on both platforms.
   Once legacy routes have parity, migrate remaining engine modules by domain
   behind stable entry points. No model re-downloads or breaking script moves.

Frontend integration is explicitly deferred. All backend milestones must be
usable and verifiable from the CLI, API or local MCP without a UI.

See [the consolidated tests](../tests/README.md) and the [repository layout](REPOSITORY.md) for validation. Existing scripts,
skills, editor and project manifests remain available; they are not silently
rewritten by this release.
