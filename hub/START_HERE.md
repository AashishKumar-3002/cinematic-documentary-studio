# Start here

For new backend-managed projects, see [Agent API](AGENT_API.md) and [Backend architecture](../docs/BACKEND.md). These use a shared operation boundary, immutable take graph and task-scoped skill retrieval. The existing authoring workflows below remain available for legacy projects.

This is a content-production workspace and skill hub. Its purpose is to turn an idea into a researched, written, narrated, animated and reviewed release package, while keeping the work resumable across agent sessions.

| Your starting point | Next step |
| --- | --- |
| Local dashboard | Run `python studio.py dashboard` and open [Studio](http://127.0.0.1:8765/). Choose Custom production for an unlisted format and combine supporting skills. |
| First-time setup | [Agent installation](../docs/AGENTS_SETUP.md), then [runtime setup](../docs/SETUP.md) only for tools you need |
| Idea, chapter, script or reference | Use [Video director](../.agents/skills/video-director/SKILL.md) and the [Universal Video Generation Bible](../docs/DIRECTOR.md). Run `python studio.py bible --html` for the optional offline desk. |
| An existing project | Read its `project.json`; `python studio.py status my-story` shows recorded state and artifact existence |
| A tutorial or repository to learn from | Use Learn; keep source material private and review proposed reusable instructions before installation |
| A specific animation need | Select a pack using `python studio.py list`; see the [capability map](../docs/CAPABILITIES.md) |
| The Lake Nyos example | Follow [PILOT.md](../docs/PILOT.md); it predates the hub project manifest and is not auto-migrated |

Describe what you want in plain language, for example **“Turn these notes into a video about [topic].”** The agent identifies the current deliverable. If the video length is undecided and affects the work, it asks about short-form or long-form before choosing a production workflow.

Use `python studio.py direct` for creative intake. The simpler `python studio.py route --intent create` supports format routing, including `--kind fiction` and `--kind campaign` at either length. A narrow request such as `--intent review` proceeds to skill selection for the existing artifact.

## One pipeline, explicit handoffs

For a complete video, follow the [production engine](../workflows/production-engine.md). Run `python studio.py queue` to see candidates and the script, final-cut, and release sign-offs for active projects.

Describe the outcome in plain language. The studio guide chooses the skill that owns the job and adds specialist help for specific gaps. It checks the finished artifact against the request. See [routing examples](../docs/CAPABILITIES.md#routing-examples) for edits, explainers, repurposing, and release preparation.

```mermaid
flowchart LR
    A[Brief] --> B[Research and rights]
    B --> C[Story and payoff]
    C --> D[Narration and timing]
    D --> E[Visuals and sound]
    E --> F[Versioned review]
    F --> G[Release package]
    G --> H[Audience learning]
    H --> A
    F --> C
```

`hub/catalog.json` connects stages, skills, packs and handoff artifacts. `python studio.py plan documentary` prints that contract. The [project templates](../templates/content-project/) give research, writing and production a shared vocabulary: claim IDs, asset IDs, spoken anchors, versions and review decisions.

These are authoring workflows, not a universal rendering API. The agent writes engine-specific code and native inputs after editorial choices. A short needs a narrower story than a documentary, even when both use the same stages. Use [workflow guides](../workflows/README.md) for the differences.

## What is installed where

- `.agents/skills/`: canonical instructions and upstream resources, kept together to preserve relative paths and licences.
- `hub/`: routing catalogue and this entry point.
- `workflows/`: outcome-focused playbooks.
- `templates/`: reusable handoff documents.
- `projects/`: per-project source, preferences and editable production work.
- `tools/`: existing runtime adapters; use them through their documented launchers.
- `docs/`: setup, capability details, provenance, architecture and research decisions.
- `.cache/`, `models/`, `learned/`, `output/`, virtual environments: private/generated local data, excluded from Git.

The repo keeps stable engine paths instead of moving vendored scripts for cosmetic neatness. Agent-specific installations are small local bridges pointing at this checkout; they neither duplicate vendor libraries nor pretend those libraries work without the checkout.

## Honest progress

Update `project.json` after a milestone. A review record includes stage, artifact, version, reviewer, date and decision. Keep the next action concrete. Record rendering commands and input versions in review notes. A status report does not infer quality from nonempty files. If the script changes, identify timing/scene/render outputs that need rechecking. Automatic hash-based invalidation is future work.

Publishing, paid calls and account changes are never implied by creating a project or installing a skill.
