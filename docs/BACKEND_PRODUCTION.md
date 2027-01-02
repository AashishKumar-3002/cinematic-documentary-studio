# Headless production backend (B2–B7)

No frontend server, Node build, cloud account or paid generation service is
needed. Existing GPU/model environments and role pins remain independent of
the backend. The backend is a modular Python service because the existing
inference, finishing and native renderer integrations already work through
Python; no rewrite in Rust or another runtime is required for these workflows.

## 1. Verify the entire local production path

macOS/Linux (run from the checkout):

```sh
python3.12 -m venv .cache/backend-venv
source .cache/backend-venv/bin/activate
python -m pip install -r requirements/production.txt
python -m studio_backend discover
python -m studio_backend.benchmark --out output/backend-baseline
```

Windows PowerShell:

```powershell
py -3.12 -m venv .cache/backend-venv
. .cache/backend-venv/Scripts/Activate.ps1
python -m pip install -r requirements/production.txt
python -m studio_backend.benchmark --out output/backend-baseline
```

Install FFmpeg/FFprobe on PATH first. Choose a fresh output directory each run.
The deterministic benchmark imports two moving test clips, creates a storyboard,
runs the existing native film pipeline, attaches a test tone, executes actual
video/audio review, and exports **master.mp4**, **visual-review.json**,
**benchmark.json**, and the isolated SQLite/artifact store. These are synthetic
test patterns, not an anime/film-quality demonstration.

### Actual generation on your machine

```sh
python -m studio_backend models --role cinematic --check --bits 4
python -m studio_backend.benchmark --neural --bits 4 --frames 49 --out output/backend-neural
```

The check reports `pin_valid`, `pin_blockers`, `benchmark_ready` and
`render_ready` separately; an installed bundle is not sufficient for default
generation. If the pin is stale, benchmark that already installed model with
`video.py benchmark --role ROLE --model MODEL --pin --wait 3600`. No download
is needed. The backend benchmark prints the engine's structured failure reason
directly and retains the complete local report and log. Memory pressure that
returns during worker admission is treated as a temporary condition; direct
neural jobs wait up to 600 seconds by default (at most half of their overall
timeout). Set `--memory-wait 0` to fail fast, or e.g.
`--memory-wait 3600 --timeout 7200` to allow longer waiting. The shared
Render contract exposes `memory_wait_seconds` for API/MCP callers.

The second command uses the existing local device/role pin. Omit `--bits` to
use the pin's precision; optionally choose a role or use `--image ORIGINAL.png`
for image-to-video, with an independently verified image-to-video role pin.
The backend never installs a model in response to generation. Use the existing
`video.py auto` setup only for the required role after reviewing model licences
and the download plan. Native MLX on Apple Silicon and CUDA/CPU routes on Windows
are determined by the established video runtime, not by backend hardcoding.

Set `STUDIO_VISION_MODEL` to an installed local Ollama vision model and add
`--vision required` for advisory semantic review. Missing/unverified vision
is a review blocker, not a pass. Read the benchmark report for elapsed time,
model revision, source/output resolution, cadence, audio presence and quality
findings. Passing technical evidence does not establish professional visuals,
sound, continuity or storytelling.

## 2. One service for both modes

```mermaid
flowchart TD
    A["CLI / REST / local MCP"] --> B["Project bible + scoped context"]
    A --> C["Typed production plan"]
    C --> D["Durable step/job scheduler"]
    B --> D
    D --> E["Existing engine adapters"]
    E --> F["Verified artifacts + receipts"]
    F --> G["Review and bounded retry"]
    G --> D
    G --> H["Selected takes / draft master"]
```

| Policy | Behavior |
| --- | --- |
| manual | Every step waits for owner review and selection. Agents can propose plans and record feedback, not approve. |
| technical-preview | Owner explicitly authorizes an autonomous project to select technical-pass drafts and continue; no creative approval or publishing. |
| local-vision | Owner explicitly authorizes autonomous drafts only after technical checks and an independently executed local vision pass on video; uncertainty, missing models, audio-only material, or flagged native quality pauses for human review. |

Every run freezes the bible revision, sources, output slots, recipe, and per-step
attempt budget. Dependencies must refer to earlier steps or immutable takes;
cyclic, cross-project, stale or incompatible inputs fail before execution.
Named inputs track selections. Changed Bible revisions or accepted dependencies
block further work until the owner revises the plan. Multiple worker processes
share the transactional queue; one active job per store prevents GPU races.
Unsuccessful direct neural steps can retry with bounded seed variants; native
production already applies its own shot/take review and regeneration limits.
Deferred memory admission does not burn through seeds or busy-loop.

The planning interface preserves requested actions and uses the existing story
or episode planner. It does not magically write a professional screenplay from
a single sentence. An agent can author a detailed production plan using
`task_context`, canonical skills, and project continuity. The owner can edit that
proposal before submission. The film/episode adapter verifies that its recipe
matches the approved storyboard report before rendering; Bible context is
included without splitting constraints into new action beats.

## 3. Start a production without a frontend

```sh
python -m studio_backend new harbour --title "Harbour" --workflow fiction --mode autonomous
python -m studio_backend draft-run harbour generation/examples/backend-run-request.json > run.json
python -m studio_backend start-run harbour run.json
python -m studio_backend work --loop
```

The example is an original two-beat scene requesting manual review by default.
The draft is only structured JSON and does not enqueue or download anything.
Use `--mode assisted` for an assisted project; use a manual policy for either mode.
For unattended draft selection the owner must explicitly edit the request's
`policy` to `technical-preview` or `local-vision` and create the project with
`--mode autonomous`. Review the run's actual job budget and model prerequisites.

In a separate terminal:

```sh
python -m studio_backend runs harbour
python -m studio_backend run harbour RUN_ID
python -m studio_backend jobs harbour
python -m studio_backend log harbour JOB_ID
python -m studio_backend takes harbour
python -m studio_backend report harbour TAKE_ID
```

If a step is waiting for approval, save a decision JSON with its actual take ID:

```json
{"take":"REPLACE_WITH_ACTUAL_64_CHARACTER_TAKE_ID","action":"accept","note":"Reviewed the storyboard or actual take."}
```

```sh
python -m studio_backend decide harbour RUN_ID STEP_ID decision.json
python -m studio_backend export harbour TAKE_ID output/harbour-export
```

Export creates a fresh folder with the verified media/report bytes and a
manifest, not an external upload. For stale historical preview export the owner
must explicitly use `--allow-stale`. To produce an episode, set
`production.format` to `episode` and provide a chapter/scene script in the prompt.
Optional managed footage input refs can be mapped to global beat numbers via
`production.clip_beats`; omitted mappings use input order. A managed opening
image can be supplied if the first beat does not already have footage.

## 4. Connected capabilities

| Capability | Inputs and purpose |
| --- | --- |
| production.plan | Exact prompt/script, project context, studio, format and max-shot budget → storyboard report |
| production.film | Prompt, matching optional storyboard, opening image and/or numbered footage → native resumable film |
| production.episode | Script, matching optional storyboard and optional managed footage → native chapter/scene assembly and continuity |
| video.generate / video.animate | Prompt or reference image plus prompt → device-role-pinned local video |
| video.hold / video.compose | Image or ordered video takes, optional trims → conform/assembly |
| video.finish | Video and optional reference → existing quality/fidelity finishing; explicit upscaler |
| video.sound | Video + audio asset → synchronized replace or limited mix |
| audio.speech | Explicit named aligned or local Qwen CustomVoice; existing local voice runtime |
| character.performance | Typed motion/expression, optional image background and speech stem → procedural rig blocking |
| video.lipsync | 24 fps video with audio mix, isolated speech stem, tracked face/mouth boxes; optional supplied mouth atlas or authorized SHA-pinned local ONNX model → review candidate |
| video.native | Owner-trusted self-contained Blender scene or tracked Bloodshot source → optional native renderer |
| video.review | Video → sampled technical and optional local vision report; checks actual audio amplitude when required |

All capability input schemas are available from authenticated `GET /v1/schema`
or in the MCP `enqueue`/run tool schemas. Discover distinguishes a configured
adapter from real inference proof. No free-form shell arguments, external URLs,
arbitrary agent disk paths, forced model names or paid calls are accepted.
The backend's procedural character route is not a general automatic character
rigging system. Lipsync uses explicit track boxes and returns needs-review even
when technical processing completes.

Native code and source files are sensitive: only the owner can register one
using `python -m studio_backend import-scene PROJECT SLOT FILE --trusted`.
Blender disables script autoexec; imported scenes must be self-contained.
Bloodshot launcher must be explicitly trusted/configured and verifies the
tracked source. A precompiled Bloodshot binary may be used only after setting its
existing path plus `STUDIO_BLOODSHOT_BINARY_SHA256` and
`STUDIO_BLOODSHOT_SOURCE_SHA256` to operator-verified digests. Neither renderer
is required for core video production. Arbitrary executable web compositions
(Remotion/HyperFrames/Three.js), model provisioning, and publishing stay
operator-controlled legacy tools; import their rendered media into this graph.
No untrusted project code is executed by the agent API.

For local neural lipsync configure `STUDIO_LIPSYNC_MODEL` and
`STUDIO_LIPSYNC_SHA256` after reviewing the model's licence; inference is in
the existing isolated voice runtime. For an atlas, supply mouth images in
`atlas_shapes` order and the exact per-frame viseme sequence. Audio packets in
the original synchronized video are verified unchanged.

## 5. Retry, cancel, inspect, recover

- `cancel PROJECT JOB` cancels a queued job or requests cancellation of a running
  job. The worker checks this request and terminates its subprocess tree; Windows
  cleanup uses taskkill and is best effort. No cancelled result is selected.
- On a failed/deferred standalone job use `retry PROJECT JOB` to create a new
  attempt ID. On a blocked production run use `resume-run PROJECT RUN_ID`.
  Native film/episode resumes its existing validated checkpoint when present.
  Prior logs are retained. Successful take receipts and selected artifacts are
  immutable. Use a new plan after a Bible revision or exhausted attempt budget.
- After a worker crash, confirm all engine processes have stopped then
  `recover PROJECT JOB --worker-stopped`. Automatic orphan termination is not
  claimed. Retry or resume after recovery; a recovered job counts as an attempt.
- `cancel-run PROJECT RUN_ID` cancels its outstanding work; completed proposals
  and previously selected takes remain inspectable.
- A native scene/episode blocked before a verified final delivery is not called
  successful. Native checkpoints remain in the managed job folder for inspection.

## 6. Binding to an agent

Use the shared local API/CLI/MCP; see [agent entry point](../hub/AGENT_API.md)
and [local setup](BACKEND.md). Tools expose draft_run, create_run, runs,
run_status, job_status, job_log, report_page, and bounded task_context. The
agent response should carry run/step/take identifiers plus evidence and review
blockers, not dump repository contents. Local stdio MCP is intended for local
clients (e.g. Claude Desktop or a coding agent). ChatGPT web or a remote agent
needs a separately secured remote connector; this release does not expose a
public endpoint or enable unauthenticated tunnels.

## 7. Validation and remaining acceptance

```sh
python -m unittest discover -s tests/backend -t . -v
python -m unittest tests.infrastructure.test_layout -v
python tools/check_repository.py
```

The backend regression suite exercises actual FFmpeg footage, the existing film
and episode integrations, procedural animation, atlas sync, sound, review,
transactional run recovery, authority checks and draft selection.
Run the neural benchmark separately on the actual Mac M4 and RTX 3050, with
the installed model pins and available memory. Real MLX/CUDA, Qwen/Piper,
local semantic vision, Blender/Bloodshot and ONNX lipsync inference require
their own local verified runtimes and are not certified by CPU fixtures.

The original project.json, episode manifests, canonical skills and legacy
scripts stay intact. New backend projects can import existing rendered assets;
a full lossless migration of arbitrary legacy editable projects or web code
bundles is not implied. The frontend is intentionally untouched. Video quality
is an empirical constraint, not a promise of professional film generation from
every prompt on every device.

### Explicit direct-neural quality and per-shot review

The CLI, REST and MCP `video.generate`/`video.animate` contract accepts
`generation: {"quality":"production","steps":50,"negative_prompt":"unintended blur"}`.
Omit overrides to use profile defaults. Preview remains the default for existing
clients. Production selects an experimental profile using the pinned recipe, total memory,
device and frame count. MLX preserves its distilled schedule, LTX supports streamed
and NF4 execution, and Wan and joint CUDA AV use sequential offload. The profile
records the requested native dimensions and steps. Only expanded Wan accepts
direct sampler overrides. This does not change the independent native
`production.film`/`production.episode` hybrid quality options.

An explicit `video.review` may set
`review: {"motion":"moving","vision":"required","sharpness":"required"}`.
The new moving-region signal is conservative evidence, not object recognition.
The local-vision orchestration policy uses it for production direct takes,
and pauses for a human when a required reviewer is unavailable instead of
burning a generation retry. Receipts retain generation profiles and review
signals. The production benchmark supports bounded multi-shot tests, external
footage, optional supplied audio, and evidence retention (see
[LTX-COMPACT.md](LTX-COMPACT.md#production-quality-validation-after-the-compatibility-pin)).

### Verify a shared installation

The Hub index lists provider claims. Rushes derives candidate tasks from known
Diffusers component layouts. Expanded single-transformer Wan can qualify for
both text and opening-image input. Each role keeps its own benchmark pin.
For a managed installation with a matching revision receipt, use the existing
model ID from the cinematic benchmark in MODEL.

```bash
python video.py benchmark --role image-to-video --model "$MODEL" --pin --wait 120
python -m studio_backend.benchmark --neural --image references/tram.png \
  --quality production --frames 49 --vision off --out output/validation/tram-reference \
  --prompt "A red tram approaches the fixed camera. The bridge remains stationary."
```

Use a fresh output directory. An image selects the image-to-video pin.
A moving shot with at least four sampled intervals is flagged for review if fewer
than a quarter show a luma change of 12 or more in at least 0.1% of the 96×54
proxy. This can miss very small movements or count camera shake as activity.
Check actual direction, subject identity and timing manually. Test two shots
with repeated --shot prompts and separately test --role sync-audio on a
qualified joint audio/video runtime. Listen for alignment with visible events.

### Extending Diffusers execution

Match trusted component layouts in tools/pipeline_contracts.py. Compatible
checkpoints reuse the existing family setup and tools/diffusers_runtime.py
for loading and inference. Choose the interface by argument and return format
(frames, first image, timed conditions, or joint audio/video). Keep hardware
setup, specialized encoders, chunk scheduling and encoding in the caller.
Never import a class supplied directly by a Hub tag. A new runtime such as
MLX uses its own execution protocol. Qualify every requested role separately.

### Local ComfyUI workflows

Run a trusted ComfyUI server on 127.0.0.1 (port 8188, override with
RUSHES_COMFY_PORT). Install the required nodes and weights yourself. Review
all nodes and avoid external API or paid nodes. A local server can still run
networked or executable custom nodes. Only expose graphs you trust to agents.
Use a separate owner-controlled directory outside imported projects.

Export an API-format graph with one MP4 output at 24 fps and literal controls
for prompt, seed and frame count. Replace these illustrative node IDs and
fields with those in your export. Registration checks node availability
against the server. It does not run inference or verify installed weights.

```bash
export RUSHES_COMFY_WORKFLOWS="$HOME/.rushes/workflows"
python -m studio_backend.workflows my-shot graph.json --quality production \
  --role cinematic --bind prompt=6.text --bind seed=3.seed \
  --bind frames=5.length --output 9
python -m studio_backend models --role cinematic
python -m studio_backend.benchmark --neural --workflow my-shot \
  --quality production --vision off --attempts 2 --frames 49 \
  --shot "A red tram advances down a bridge at dawn." \
  --shot "Side view of the red tram arriving at the platform at dawn." \
  --out output/workflow-run
```

Select a graph in REST/MCP with generation.workflow. For image jobs register
a separate image-to-video role graph with --bind image=10.image and use
--image or one --shot-image per shot. For sync-audio use a joint AV graph,
omit external sound and inspect audible events against the action. Optional
bindings are steps and negative_prompt. The graph owns precision, resolution
and memory. Each take records the graph digest. Timeout or cancellation stops
the Rushes worker. Check prompt-id.txt and the ComfyUI queue for remote work
that may still be running before restarting or leaving a rental.

The same protocol can test local HunyuanVideo, multi-transformer Wan or LTX
graphs if their installed nodes and controls match. No vendor API keys or
provider-specific model downloads are included. These are candidate workflows
until real renders have been inspected.

### Validation and retry budget

Use --attempts 1 (default) for the first run. A larger value (up to 8) allows
that many generation attempts per shot, including failures. Each generated
shot is checked before selection on retry-enabled benchmarks. Inspect the
original job logs and retained takes in state. A reviewer outage requires
manual review. No process should interpret a technical pass as creative approval.

On a qualified device, test the same two prompts above without --workflow
for the pinned runtime. Repeat with two original opening frames, then test
--role sync-audio separately with a joint model and a door opening and closing.
Check that the creak and latch align with the visible movement. Inspect the
master and per-shot reports for identity, direction, duplicate frames, focus,
cuts and audio. Record actual hardware, model revision, timings, attempts,
and human verdict. Independent prompts or references do not guarantee continuity.

### Generation prompt boundary

A project Bible is not a script for a generative model. The backend inherits
only descriptive style and continuity text into video/film generation. The
brief, acceptance criteria, production constraints, revision metadata and
managed anchor IDs remain project direction/review data, rather than being
serialized into every model prompt. Put the specific visual action, intended
dialogue (if any), and desired environmental sound or silence in each shot
prompt. Explicit caller-supplied generation context remains supported. Older
queued jobs with a complete automatic Bible snapshot are projected at the
adapter boundary; truncated legacy snapshots are omitted. Previously rendered
takes are immutable; an old approved storyboard with different embedded context
must be planned and approved again before generating new footage.
