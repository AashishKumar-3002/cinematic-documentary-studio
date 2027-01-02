# Rushes — Local-first Creative Studio

**Build videos on your own hardware, with control over every stage of production.**

Rushes connects creative direction, generation, animation, continuity, audio, editing and quality review in one local production system. Start with an idea, a script, an episode, existing footage or reference artwork. Work with an AI agent, operate the production tools yourself, or authorize the backend to execute a plan and regenerate rejected drafts.

The project is not limited to documentaries: it is intended for cinematic films, stylized and anime-inspired animation, educational videos, explainers, motion graphics, product videos and multi-scene productions. The creative brief defines the style, duration and delivery target; the device and available engines determine what can actually be rendered.

[Quickstart](#quickstart) · [Architecture](#architecture) · [Production workflows](#production-workflows) · [Agent integration](#agent-integration) · [What works today](#what-works-today) · [Documentation](#documentation)

> **Development status:** Backend-first, under active development. The local production API, persistent job orchestration and agent interface are implemented. End-to-end technical validation is not the same as professional-quality footage; neural quality and compatibility still need testing on each target device. The existing browser workspace is not yet wired to the new backend.

## Why Rushes?

| Principle | What it means in practice |
| --- | --- |
| **Local-first** | Media, project state, model weights and execution stay on your machine by default. Core production does not require a paid generation API or subscription. |
| **Creative control** | Use references, production briefs, storyboards, camera and motion direction, selected takes and explicit review decisions. |
| **Engine-independent production** | A shared backend routes supported jobs to appropriate local engines. Native models and optional renderers can be configured independently. |
| **Continuity across scenes** | Persist project bibles, approved assets, continuity constraints, versions and dependencies instead of starting every shot from nothing. |
| **Agent-ready** | Give AI assistants typed tools and task-specific context instead of requiring them to read the entire repository. |
| **No generation quota** | There is no artificial lifetime generation cap in the local backend. Actual capacity is limited by compute, memory, storage, runtime support and model licences. |

Optional third-party models may require an initial download, access approval or separate terms. Network access is needed to provision those components; installed local paths can run without a cloud generation service.

## Quickstart

Start with the backend. **No frontend, Node build, model download or cloud account is needed for the deterministic benchmark.** Install Git, Python 3.12 and FFmpeg/FFprobe on PATH.

```sh
git clone https://github.com/AashishKumar-3002/rushes.git
cd rushes
```

### macOS / Linux

```sh
python3.12 -m venv .cache/backend-venv
source .cache/backend-venv/bin/activate
python -m pip install -r requirements/production.txt
```

### Windows (PowerShell)

```powershell
py -3.12 -m venv .cache/backend-venv
. .cache/backend-venv/Scripts/Activate.ps1
python -m pip install -r requirements/production.txt
```

### Verify local production

```sh
python -m studio_backend discover
python -m studio_backend engines
python -m studio_backend.benchmark --out output/backend-baseline
```

The benchmark imports two synthetic moving clips, creates a storyboard, runs the film pipeline, mixes test audio and evaluates the result. It writes `master.mp4`, `visual-review.json` and `benchmark.json` alongside an isolated project store. Use a new output directory for subsequent runs.
See [Production continuity and independent sound](docs/PRODUCTION_CONTINUITY.md) for brief planning, review and remixes. For recurring subjects, use the [visual continuity director](docs/VISUAL_CONTINUITY_DIRECTOR.md) to bind approved visual anchors to managed shots and review their continuity before assembly.

This checks that the production stages are connected and can create actual media. It does not generate a film-quality scene or measure artistic quality. See [backend production setup](docs/BACKEND_PRODUCTION.md).

## Production workflows

Two creative workflows share the same project state, tools and production backend.

| AI-assisted | Autonomous |
| --- | --- |
| Collaborate with an agent on a brief, storyboard and shot plan. | Prepare a production plan and explicitly authorize its execution policy. |
| Inspect proposed takes, provide feedback and approve selections. | Execute dependency-ordered jobs, independently review drafts and retry within the configured budget. |
| Regenerate a shot without unnecessarily rebuilding unrelated work. | Pause for missing models, resource pressure, stale inputs, failed review or unresolved creative decisions. |

Autonomous execution is bounded. Technical and local semantic passes may authorize draft selection only under an owner-approved policy; they are not artistic approval or permission to publish.

### Create a project

The following example uses the included harbour scene request. It drafts a plan without downloading models or starting a render.

```sh
python -m studio_backend new harbour --title "Harbour at dawn" --workflow fiction --mode assisted
python -m studio_backend draft-run harbour generation/examples/backend-run-request.json > run.json
```

On Windows use PowerShell 7 for UTF-8 output; if using Windows PowerShell 5.1, pipe the draft command to `Set-Content -Encoding utf8 run.json` instead of redirecting with `>`. Inspect and edit `run.json`, then start the run when the required model roles and engines are ready:

```sh
python -m studio_backend start-run harbour run.json
python -m studio_backend work --loop
```

In another terminal, inspect the run and its generated takes:

```sh
python -m studio_backend runs harbour
python -m studio_backend jobs harbour
python -m studio_backend takes harbour
```

For decisions, scoped regeneration, exporting selected takes and autonomous policy configuration, follow the [production workflow](docs/BACKEND_PRODUCTION.md#3-start-a-production-without-a-frontend). For chapters and episodes, see the [long-form guide](docs/LONGFORM.md).

### Produce a video locally

The backend reuses existing local video runtimes. To inspect model candidates and the device's capabilities:

```sh
python video.py catalog
python video.py check --role cinematic
python -m studio_backend models --role cinematic --check
```

The [revision-locked model catalog](generation/models.lock.json) distinguishes cinematic, animation, preview, synchronized-audio and image-to-video roles. Recommendations consider total system memory, accelerator memory, model capabilities, quantization and runtime support. Execution additionally checks current resource pressure. Successful local benchmarks pin a model and recipe for that device and role.

For a matching installed and benchmarked cinematic role, run:

```sh
python -m studio_backend.benchmark --neural --frames 49 --out output/backend-neural
```

To configure models for the first time, follow the [model provisioning guide](docs/LTX-COMPACT.md), which documents native Apple Silicon MLX and other local runtime options, dry-run downloads, licence review and device-specific pins. The backend never downloads models automatically in response to a generation request. Specific quantized models, inference speeds, output resolution and joint audio support depend on the selected runtime and hardware.

## Architecture

```mermaid
flowchart TD
    A["Owner CLI"] --> C["Shared production service"]
    B["Local AI agent · MCP or REST"] --> C
    UI["Future integrated browser / desktop UI"] -.-> C
    C --> K["Creative intelligence · project bible and scoped skills"]
    K --> P["Production orchestration · plans, dependencies and persistent queue"]
    C --> P
    P --> E["Execution · hardware-aware engine registry and local worker"]
    E --> F["Post-production · conform, sound, finishing and review"]
    F --> Q{"Review decision"}
    Q -->|Accepted draft or owner selection| G["Versioned takes and video master"]
    Q -->|Rejected / retry allowed| P
    Q -->|Unresolved| H["Human review or blocked state"]
    G --> C
```

| Layer | Responsibility |
| --- | --- |
| Creative intelligence | Maintain the brief, creative constraints, project bible, relevant skills and storyboards. |
| Production orchestration | Validate the plan, resolve dependencies, persist jobs, schedule execution, resume checkpoints and enforce review policies. |
| Execution engines | Generate or render the requested assets and shots through typed local adapters. |
| Post-production | Assemble media, synchronize audio, apply finishing, inspect technical defects and optionally request local semantic review. |
| Interface | Expose the same operation boundary through CLI, authenticated loopback REST and local stdio MCP. The existing UI remains separate. |

New backend projects use a SQLite take graph and content-addressed media in `.cache/studio-backend/`. Takes are immutable; changes to selected dependencies or the bible invalidate downstream selections. The worker is deliberately separate from the client and returns verified artifacts, logs and receipts. Projects can therefore resume across sessions without an agent reconstructing production state.

## Agent integration

A local agent does not need to load the entire repository. Its workflow is to discover available capabilities, retrieve only relevant project context and skill pages, propose a typed operation or production plan, then inspect job state and artifacts.

```text
discover → task_context → draft_run / enqueue → run_status → review → next decision
```

- **CLI:** Inspect projects, submit jobs, run workers and manage approved takes directly.
- **REST:** A token-authenticated loopback server for local clients.
- **MCP:** Local stdio tools for compatible coding agents and desktop assistants.
- **Skills:** Existing canonical skill instructions, guides and resources remain intact; the backend supplies bounded, stage-specific context with paginated retrieval.

For HTTP clients, set owner and agent tokens as described in [backend setup](docs/BACKEND.md#http-server-and-external-agents), then run:

```sh
python -m studio_backend serve --port 8787
```

Run `python -m studio_backend work --loop` in a separate terminal to consume jobs. For MCP client configuration and permissions, begin with the [agent entry point](hub/AGENT_API.md) and [agent setup](docs/AGENTS_SETUP.md). Local MCP does not expose the machine to hosted ChatGPT or other remote agents; that requires a separate secured connection. Do not expose the loopback server through an unauthenticated public tunnel.

## What works today

| Area | Current implementation |
| --- | --- |
| Planning and orchestration | Persistent storyboards, film and episode plans, revisioned bibles, job state, bounded retry and review policies. |
| Local generative video | Text-to-video and reference-image-to-video via pre-benchmarked model roles; inference quality is device-dependent. |
| Native rendering and animation | Typed procedural character performances; optional trusted Blender and Bloodshot scenes. Broader rigging, guides and motion tools have separate legacy workflows. |
| Audio and performance | Local speech adapters, synchronized audio replacement/mixing, mouth-atlas and authorized local neural lip-sync candidates. |
| Editing and finishing | Image holds, ordered clip composition, conform, quality/fidelity finishing and long-form scene assembly. [Finishing director](docs/FINISHING_DIRECTOR.md): local restoration, cut-aware interpolation and audio-preserving export. |
| Quality evaluation | Technical media verification, motion and audio checks, optional local vision review, rejected take history and manual approval. |
| Local agent access | Shared typed operations, scoped context, artifact export, CLI, REST and MCP. |

All supported operations are discoverable through the backend. Optional HyperFrames, Remotion, Three.js and other legacy engines can produce media for import; arbitrary executable project code is not accepted through the agent API.

**Current priorities:** Validate real neural production on different devices, improve facial and motion stability, continuity, audio and visual fidelity, and evaluate complete original productions before integrating a new interactive editor. Automated checks do not certify professional-quality output. The backend regression suite passed on Linux, macOS and Windows; real MLX/CUDA inference and the optional neural/native engines require their own tests.

## Launch Rushes

The existing browser workspace can still be launched independently:

```sh
python studio.py dashboard
```

Open [http://127.0.0.1:8765/](http://127.0.0.1:8765/). It provides creative briefs, project browsing, cut review and an image-sequence editor with silent WebM export. It is not yet the new backend's interactive editing interface. See the [current interface inventory](docs/PRODUCT.md).

## Production example

![Frames from the reviewed Lake Nyos animated documentary pilot](docs/assets/pilot-preview.jpg)

The existing Lake Nyos pilot demonstrates a 5-minute, 29-second code-rendered documentary with local narration, credited archive imagery and release preparation at 1920 × 1080 / 30 fps. It predates the new backend and is not a neural generation benchmark. See the [pilot and rebuild guide](docs/PILOT.md).

## Documentation

| I want to… | Start here |
| --- | --- |
| Run and test the backend | [Headless production](docs/BACKEND_PRODUCTION.md), [backend setup](docs/BACKEND.md), [test guide](tests/README.md) |
| Connect an AI agent | [Agent API](hub/AGENT_API.md), [agent setup and legacy skill bridges](docs/AGENTS_SETUP.md) |
| Configure local models and runtimes | [Model provisioning](docs/LTX-COMPACT.md), [runtime inventory](docs/RUNTIMES.md), [local video tools](docs/LOCAL_VIDEO.md) |
| Plan and produce a film or episode | [Direction](docs/DIRECTOR.md), [resumable production](docs/PRODUCE.md), [long-form](docs/LONGFORM.md) |
| Work with references, characters and motion | [Reference video](docs/REFERENCE-VIDEO.md), [characters](docs/CHARACTERS.md), [performance](docs/PERFORMANCE.md), [hybrid rendering](docs/HYBRID.md) |
| Find knowledge and specialist tools | [Capability map](docs/CAPABILITIES.md), [skills](docs/SKILLS.md), [workflow guides](workflows/README.md) |
| Understand the repository | [Repository structure](docs/REPOSITORY.md), [full documentation index](docs/README.md) |

## Repository structure

```text
studio_backend/   Shared API, project state, production controller, worker and adapters
tools/            Engine implementations, runtime setup and existing production tools
generation/       Model catalog, generation schemas and examples
hub/              Agent API, workflow catalog and legacy dashboard
.agents/skills/   Canonical skills, guides and upstream resources
workflows/        Production handoffs and creative workflows
projects/         Project source, manifests and examples
templates/        Editable production templates
requirements/     Separate backend, runtime and test dependencies
tests/            Domain-grouped regression and integration tests
docs/             Architecture, usage and production reference guides
editor/           Existing editor, preserved during backend development
```

`studio.py` and `video.py` remain public CLI entry points; `ltx_ready.py` is a compatibility launcher. The local caches, model weights, generated media, credentials and private runtime dependencies are excluded from Git.

## Development and contribution

```sh
python -m unittest discover -s tests/backend -t . -v
python -m unittest tests.infrastructure.test_layout -v
python tools/check_repository.py
```

Install `requirements/test.txt` for the full offline suite, then run `python -m unittest discover -s tests -t . -v`. See [contributing](CONTRIBUTING.md) for source, media and testing requirements. Explicit neural smoke runs require independently provisioned models.

Original contributions are [MIT licensed](LICENSE). Third-party engines, models, skills and media retain their own terms; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Thanks to the upstream projects that make local media production possible. Publishing and paid external services require explicit authorization.
