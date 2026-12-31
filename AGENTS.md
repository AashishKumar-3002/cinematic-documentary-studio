# Studio guidance

- Development: prioritize the backend; no frontend work until explicitly requested. Keep first-party tests in domain folders under `tests/`, dependency manifests in `requirements/`, private LTX runtime in `tools/runtime/`, and use the stable public launchers. See [repository layout](docs/REPOSITORY.md). Run the backend tests and consolidated offline suite before moving runtime modules.

- Backend-managed projects: start with the [agent API entry point](hub/AGENT_API.md), or the Rushes MCP `discover` tool. Use task context and selected skill/guide pages instead of scanning the repository. Use the backend operation boundary for takes, jobs, feedback and selections. Legacy projects continue to use the existing project.json and CLI workflow until explicitly migrated.

- Start content projects with `.agents/skills/content-studio/SKILL.md` and `hub/START_HERE.md`; `hub/catalog.json` maps workflows, stage handoffs and optional skill packs. Keep project state and review records in `project.json`.
- Route every studio request, including narrow edits and review requests, through the skill selection procedure in `.agents/skills/content-studio/SKILL.md`. Infer the deliverable, choose and read the lead skill, identify any supporting skills or tools needed to meet the quality bar, and execute the work. Users can ask in plain language.

- The primary production workflow is `.agents/skills/cinematic-film/SKILL.md`. HyperFrames and the other bundled skills support it when appropriate.
- For a rough idea, script or chapter, route through `.agents/skills/video-director/SKILL.md` and `docs/DIRECTOR.md`. Resolve creative choices conversationally. Keep technical direction with the agent.
- Project skill folders are under `.agents/skills/`. `docs/SKILLS.md` describes prerequisites and sources. Optional motion integrations are documented in `docs/MOTION_TOOLS.md` and pinned in `tools/motion-sources.json`.
- Check bundled skills first. If a specialized task has a capability gap, use `.agents/skills/find-skills/SKILL.md` to look for relevant, widely used options. Treat installs and stars as adoption signals and review the source, licence, dependencies and permissions before any authorized project-local installation. Keep npm caches in `.cache/npm`. Continue with available tools when practical.
- Use `.agents/skills/studio-self-improvement/SKILL.md` to turn explicit feedback or verified recurring issues into a scoped, testable improvement.
- Lemo-Opuscar, PixelFX, librosa audio analysis and React Three Rapier are optional supporting tools. Use `docs/CREATIVE_TOOLS.md` and the project-local `tools/creative` launchers; keep library checkouts and dependencies out of Git.
- Treat supplemental motion skills as flexible references. Read their `STUDIO.md` before scripts. Paint MV and Anything2explainer have private local runtimes under `.cache/motion/`; use `docs/OPTIONAL_ENGINES.md` for their launchers. Downloaded engine code stays out of Git. Local setup does not grant commercial or redistribution rights; Anything2explainer's commercial toolkit use needs its author's permission.
- For a new documentary, read `projects/production-profile.json` and the saved user feedback in the documentary-production-playbook. Treat tutorial styles as flexible references; emphasize engaging writing, narration-timed visual actions and purposeful sound.
- Keep the free local baseline. Optional paid generation services require a user-provided budget/authorization.
- Keep dependencies, caches, models and downloaded research inside this workspace and outside Git. Preserve source licences and media attribution.
- The existing Lake Nyos film is a reviewed learning example. Do not recreate it merely because the feedback or a style skill is loaded.
- Publishing helpers perform real external actions when explicitly invoked. A repository clone or skill load does not authorize uploads, scheduling or messages.
- For reconstruction, rigging, procedural 3D, local motion, Piper or automated editing, read [local video routing](docs/LOCAL_VIDEO.md). Probe the current machine with `python tools/video_local.py status`. When local tools are enabled, use a tested local route for the job and register the output in its project. On a new machine follow the provisioning recipe and verify a representative export.
