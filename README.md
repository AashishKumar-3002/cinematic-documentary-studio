# Cinematic Documentary Studio

**From a plain-English chapter to a directed, reviewed video.**

A content studio and skill hub for your local coding agent. Develop films, anime, short dramas, ads, documentaries, explainers and edits. Cinematic-film is the primary documentary engine. The local planning tools are free. Your agent and optional generation services may have separate costs.

## Open the local dashboard

Run `python studio.py dashboard` with Python 3.11 or newer and open [Studio](http://127.0.0.1:8765/). Use `--port 8766` to choose another port. Stop the server with Ctrl+C.

Choose a studio or combine skills in Custom production. Creating a project saves your source under its private folder and prepares the brief for your agent. Register project-relative MP4 or WebM paths in the project's `outputs` list to review local cuts. Select a cut, pause on a moment and add a timed note. Notes stay in `project.json` and travel with the agent handoff. Usage counts come from project manifests. Image sequence exports stills as a silent WebM in a compatible browser.

See the [product inventory](PRODUCT.md), [interface specification](DESIGN.md) and [UX audit](docs/UX_AUDIT.md).

## Start with a story

Tell your agent what happens, paste a chapter or attach a script. For example, “A woman hears her late father on the intercom. Make it a short animated drama. Help me choose the look.” The director offers choices that change the experience, then handles the technical planning and specialist handoffs.

Run `python studio.py bible --html` and open the printed path for the offline **Director’s desk**. Explore studio recipes, search camera, lighting and performance techniques, or step through an eight-second example. The [Universal Video Generation Bible](docs/DIRECTOR.md) explains the creative interview, production files and cut review. Generation and rendering use separate tools selected for each project.

## Start here

Requires Git and Python 3.11+. The hub CLI has no third-party dependencies.

For recurring research, the [background topic monitor](docs/MONITORING.md) collects public feed updates into a local inbox. Scheduler setup supports Windows Task Scheduler, Linux systemd user timers and macOS launchd agents.

```sh
git clone https://github.com/AashishKumar-3002/cinematic-documentary-studio.git
cd cinematic-documentary-studio
python studio.py list
```

**Connect your agent.** Codex uses the existing `.agents/skills/`. Other local agents can use project-local bridges:

```sh
python studio.py install --agent claude --pack core --dry-run
python studio.py install --agent claude --pack core
# Also: --agent cursor, --agent copilot, or --target /your/skills/directory
```

Bridges point at this checkout; they are not self-contained cloud-agent uploads. The installer downloads nothing. See [agent setup](docs/AGENTS_SETUP.md).

**Start a project.**

```sh
python studio.py new my-story --workflow documentary --title "My documentary"
python studio.py plan documentary
python studio.py status my-story
```

Tell your agent: **Use content-studio. Work on projects/my-story. Turn the topic into an engaging, evidence-backed animated documentary. Use free local tools and report each milestone.**

The scaffold is editable source, not an automatic film. The agent researches, writes and authors engine-specific scenes. [Start here](hub/START_HERE.md) explains the handoffs; [workflow guides](workflows/README.md) adapt the process to each outcome.

**Install only the runtimes you need.**

| Platform | Core setup | Check |
| --- | --- | --- |
| Windows PowerShell | `./tools/setup.ps1` | `./tools/setup.ps1 -CheckOnly` |
| macOS/Linux bash | `bash tools/setup.sh` | `bash tools/setup.sh --check-only` |
| macOS/Linux zsh | `zsh tools/setup.zsh` | `zsh tools/setup.zsh --check-only` |

Setup keeps packages, models and caches inside the workspace. Narration models total about 354 MB. Unix requires FFmpeg/FFprobe; Windows setup can prepare them. See [runtime prerequisites](docs/SETUP.md). Windows is the tested production baseline; complete Unix film rebuilds and live agent discovery are not yet verified.

## How the work connects

```mermaid
flowchart LR
    A[Brief] --> B[Research and rights]
    B --> C[Script and payoff]
    C --> D[Narration and timing]
    D --> E[Visuals and sound]
    E --> F[Versioned review]
    F --> G[Release package]
    G --> H[Audience learning]
    H --> A
```

Claim and asset IDs carry evidence and rights into scripts, beats and credits. Actual spoken anchors connect narration to visual actions and sound. `project.json` records stage, outputs, reviews and next action so another session can resume. File existence is not approval; stale downstream reviews are currently marked manually.

## Capabilities by purpose

| Pack | Purpose |
| --- | --- |
| `core` | Story, native film, narration, synchronized graphics and release preparation |
| `research` | Topic research, retrieval and learning from references |
| `html` | HyperFrames, capture, kinetic type and Remotion inserts |
| `illustration` | Styles, atmosphere, whiteboard, pixel and painted treatments |
| `3d` | Procedural scenes, exploded views and supporting assets |
| `optional-engines` | Private Lemo/Anything2explainer adapters with separate terms |

Use `python studio.py install --agent claude --pack research` to add a pack, or `--pack all` for every bridge. See the [capability map](docs/CAPABILITIES.md), [skill catalogue](docs/SKILLS.md), and [research/roadmap](docs/HUB_RESEARCH.md).

Optional tools are not all required. Local installation does not grant commercial or redistribution rights. Private engines retain upstream restrictions. Paid calls and publishing require separate authorization.

## Production example

![Frames from the Lake Nyos pilot](docs/assets/pilot-preview.jpg)

The reviewed Lake Nyos pilot is 5 minutes 29 seconds, 1920 x 1080 at 30 fps. It demonstrates code-rendered animation, local narration, credited archive imagery and release packaging. Its feedback guides future writing, delivery and synchronized visual/sound emphasis.

Follow [PILOT.md](docs/PILOT.md) to inspect or deliberately rebuild it. It predates the hub manifest; setup does not migrate or recreate it. New stories require original research and scene authoring.

## Repository map

```text
studio.py           Hub CLI: list, plan, new, status, install, doctor
hub/                Start page and routing catalogue
workflows/          Outcome-focused production guides
templates/          Editable handoff documents
.agents/skills/     Canonical skills, resources and licences
projects/           Project source and production profiles
tools/              Runtime setup and production adapters
docs/               Setup, capabilities and research decisions
```

Dependencies, models, credentials, downloads, transcripts and generated media remain local and outside Git. Generated agent bridges also stay local. Canonical skill paths remain stable to preserve engine resources.

## Validation and contribution

```sh
python studio.py doctor
python tools/check_repository.py
python -m unittest discover -s tools/tests -v
```

These checks cover source integrity, hub contracts and installer/project behaviour. They do not judge storytelling quality or prove live host/account access. See [CONTRIBUTING.md](CONTRIBUTING.md). [YouTube integration](docs/PUBLISHING.md) performs external actions only when explicitly invoked and authorized.

Original contributions are [MIT licensed](LICENSE). Third-party tools, models and media retain their own terms; see [credits and notices](THIRD_PARTY_NOTICES.md). Thanks to [Moh4696/cinematic-skill](https://github.com/Moh4696/cinematic-skill) for the primary engine.
