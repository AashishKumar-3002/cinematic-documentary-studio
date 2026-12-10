# Studio guidance

- Start content projects with `.agents/skills/content-studio/SKILL.md` and `hub/START_HERE.md`; `hub/catalog.json` maps workflows, stage handoffs and optional skill packs. Keep project state and review records in `project.json`.

- The primary production workflow is `.agents/skills/cinematic-film/SKILL.md`. HyperFrames and the other bundled skills support it when appropriate.
- All 35 project skill folders are under `.agents/skills/`; `docs/SKILLS.md` describes their prerequisites and sources. Optional motion integrations are documented in `docs/MOTION_TOOLS.md` and pinned in `tools/motion-sources.json`.
- Lemo-Opuscar, PixelFX, librosa audio analysis and React Three Rapier are optional supporting tools. Use `docs/CREATIVE_TOOLS.md` and the project-local `tools/creative` launchers; keep library checkouts and dependencies out of Git.
- Treat supplemental motion skills as flexible references. Read their `STUDIO.md` before scripts. Paint MV and Anything2explainer have private local runtimes under `.cache/motion/`; use `docs/OPTIONAL_ENGINES.md` for their launchers. Downloaded engine code stays out of Git. Local setup does not grant commercial or redistribution rights; Anything2explainer's commercial toolkit use needs its author's permission.
- For a new documentary, read `projects/production-profile.json` and the saved user feedback in the documentary-production-playbook. Treat tutorial styles as flexible references; emphasize engaging writing, narration-timed visual actions and purposeful sound.
- Keep the free local baseline. Optional paid generation services require a user-provided budget/authorization.
- Keep dependencies, caches, models and downloaded research inside this workspace and outside Git. Preserve source licences and media attribution.
- The existing Lake Nyos film is a reviewed learning example. Do not recreate it merely because the feedback or a style skill is loaded.
- Publishing helpers perform real external actions when explicitly invoked. A repository clone or skill load does not authorize uploads, scheduling or messages.
