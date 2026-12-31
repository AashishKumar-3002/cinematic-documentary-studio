# Cinematic Documentary Studio

Rushes is the local creative workspace in this repository. Bring a chapter, script or idea, choose a studio, and prepare a production brief for your coding agent. Review the resulting cuts and keep timecoded feedback with the project. The browser also includes an image-sequence editor that exports silent WebM video.

## Backend — local production API and agent workflow

New backend-managed projects use a persistent take graph, typed operations, a local job worker and task-scoped skill discovery. The existing workflows and editor below remain available during migration. See [backend setup](docs/BACKEND.md) and the [agent entry point](hub/AGENT_API.md).

```sh
python -m pip install -r requirements/production.txt
python -m studio_backend discover
python -m studio_backend.benchmark --out output/backend-baseline
```

The benchmark runs the existing film pipeline, actual media assembly, audio and review using synthetic fixtures. For assisted/autonomous production, native models and agent access, see [headless production](docs/BACKEND_PRODUCTION.md). The frontend is not part of this workflow.

## Animate a character

Run `python studio.py motion preview --output output/lantern.mp4` for a six-second, two-character handoff. See [character motion](docs/CHARACTERS.md) for custom 2D skins, Blender rigs, voice input, contact checks and optional motion tools.

See [performance tools](docs/PERFORMANCE.md) for character preparation, performance capture, Blender motion transfer and generated in-between frames.

Use `python studio.py motion smooth input.mp4 --style anime --output candidate.mp4` to [review motion and preserve timing](docs/PERFORMANCE.md#phase-251--review-motion-before-accepting-a-shot).

## Produce a video locally

Use [Phase 7 long-form production](docs/LONGFORM.md) for chapters, reusable scenes and episode continuity. Plan the included example with `python3.12 video.py longform generation/examples/episode.json --quality preview --plan-only --out output/crossing`.

Use [automated production](docs/PRODUCE.md) to turn a prompt, script or supplied footage into a resumable local job. Start with `python3.12 video.py produce --prompt "Waves roll over a basalt shore." --plan-only --out output/shore`. Inspect the storyboard and run `python3.12 video.py produce --resume output/shore` when your local runtime is ready.

Run `python studio.py doctor --deep` to [discover and verify local engines](docs/RUNTIMES.md).

Choose [Phase 1 engine routing](docs/PHASE1.md) to benchmark alternatives, inspect hardware and enable optional local visual review.

Run `python studio.py engines` to see available tools. The [offline production guide](docs/LOCAL_CUT.md) covers mixed footage, cutout animation, drawings, stills and sound across all director studios. Render the hardest shot first, then reuse unchanged takes across revisions. No provider account, usage meter or generation cap is built into this path.

## Launch Rushes

Install Git and Python 3.11 or newer, then run these commands. On macOS or Linux, use `python3` if that is how your interpreter is installed.

```sh
git clone https://github.com/AashishKumar-3002/cinematic-documentary-studio.git
cd cinematic-documentary-studio
python studio.py dashboard
```

Open [Rushes on localhost](http://127.0.0.1:8765/). The dashboard uses the Python standard library. To use another port, run `python studio.py dashboard --port 8766`. Press Ctrl+C in the terminal to stop it.

| I want to | Start here |
| --- | --- |
| Turn a story into a video | In **Create**, choose a studio, paste the story, then create a project and copy its instructions into your agent. |
| Make a video from still images | In **Image sequence**, try the sample photos or import your own. Arrange frames, preview the crop and timing, then export. |
| Resume production or review footage | Open **Projects** for files and the next task. Open **Cut review** to choose a version and leave a timed note. Register project-relative video paths in the manifest's `outputs` list. |
| Find a look, technique or specialist | Browse **Library** or **Skills & tools**. Add a selection directly to your brief. |
| Work entirely in my agent | Follow the [agent quickstart](docs/AGENTS_SETUP.md) and [studio workflow guide](hub/START_HERE.md). |

## Optional local 3D and video tools

Run `python tools/video_local.py status` to inspect this computer. To install the optional pack in the checkout, run `python tools/video_local.py bootstrap` after core setup. This downloads third-party repositories, packages and a voice, then renders a short Blender test and provisions model environments. Budget several GB for downloads and additional space for model weights. [Hardware choices, model limits and shot commands](docs/LOCAL_VIDEO.md)

## Work from the CLI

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
| `director` | Creative intake, studio selection, shot planning and continuity |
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

| Location | What belongs here |
| --- | --- |
| [studio.py](studio.py) | Public CLI entry point. Run `python studio.py --help` to see every command. |
| [hub/dashboard/](hub/dashboard/) and [tools/dashboard.py](tools/dashboard.py) | Rushes frontend and local HTTP API |
| [hub/director/](hub/director/) and [hub/catalog.json](hub/catalog.json) | Studio recipes, craft vocabulary, workflows and skill packs |
| [.agents/skills/](.agents/skills/) | Canonical agent instructions, resources and licences |
| [workflows/](workflows/) and [templates/](templates/) | Production stages and editable handoff documents |
| [projects/](projects/) | Project source, production profiles, manifests and review records |
| [tools/](tools/) | Runtime setup, production adapters and validation |
| [Documentation index](docs/README.md) | Setup, production guides, integrations and product design |

Dependencies, models, credentials, downloads, transcripts and generated media remain local and outside Git. Generated agent bridges also stay local. Canonical skill paths remain stable to preserve engine resources.

## Validation and contribution

Use the [backend-only workflow](docs/BACKEND.md) without starting the frontend.
See [repository layout](docs/REPOSITORY.md) and [test commands](tests/README.md).
The complete offline suite needs `python -m pip install -r requirements/test.txt`.


```sh
python studio.py doctor
python tools/check_repository.py
python -m unittest discover -s tests -t . -v
```

These checks cover source integrity, hub contracts and installer/project behaviour. They do not judge storytelling quality or prove live host/account access. See [CONTRIBUTING.md](CONTRIBUTING.md). [YouTube integration](docs/PUBLISHING.md) performs external actions only when explicitly invoked and authorized.

Original contributions are [MIT licensed](LICENSE). Third-party tools, models and media retain their own terms; see [credits and notices](THIRD_PARTY_NOTICES.md). Thanks to [Moh4696/cinematic-skill](https://github.com/Moh4696/cinematic-skill) for the primary engine.
