---
name: content-studio
description: Start, route or resume a content project in this studio, choosing a workflow and coordinating research, script, narration, visuals, review and release artifacts.
---

# Content studio

Locate the studio root containing `hub/catalog.json` and `studio.py`. Read `hub/START_HERE.md`, then the selected guide in `workflows/`. Read `AGENTS.md` and the project's profile before production. When invoked through an installed bridge, use its recorded studio root rather than the current working directory.

## Start or resume

- Infer the intended deliverable from the user's request; ask only for information that changes the work. Use documentary, explainer, short or repurpose as appropriate. Do not turn a short request into a full channel strategy.
- For an existing project, read `project.json`, the current artifacts and version-specific review notes. Report what exists, what was actually reviewed and the next action. Older projects without a manifest remain valid; use their existing guide rather than silently migrating or rebuilding them.
- For a new project, use `python studio.py new <slug> --workflow <workflow>` from the studio root. This creates editable handoff documents, not an automatic film. Update the brief and profile for the user; bundled voice/channel preferences are defaults, not universal requirements.
- Use `python studio.py plan <workflow>` and `hub/catalog.json` to select skills by stage. Load only relevant guidance. Cinematic-film remains the primary documentary engine; choose other renderers for a concrete creative or technical reason. Read supplemental `STUDIO.md` before scripts.
- For a genuine capability gap, use find-skills after checking the bundled catalogue. Compare task fit and public adoption, then inspect the source before an authorized project-local installation.

## Connect the work

Carry claim IDs from research into the script and beat table. Carry asset IDs and rights into visual plans and credits. Tie narration anchors to actual word timing, visual emphasis and purposeful sound. Templates are editable handoff documents; adapt them into the selected engine's native schema rather than assuming every renderer reads them.

Keep `project.json` current: stage, next action, output paths and review records with version, artifact, reviewer, date and decision. Record facts separately from hypotheses. A file existing, a successful command or a complete checklist is not editorial approval. If inputs change after review, mark downstream reviews stale and identify the affected outputs; do not claim automated dependency invalidation.

Report each meaningful milestone with outputs, review result, open questions and next step. Prefer a representative voice/visual workprint before expensive rendering. Follow the chosen production skill's applicable review gates and the user's existing authorization; do not invent extra permissions.

## Completion

Review the actual render and delivery package, including factual support, media credits, captions, phone legibility and narration/sound balance. Record unresolved defects honestly. Publishing is a separate external action requiring explicit user direction. After publication, use dated actual metrics to propose the next experiment; never promise views.

Keep free local tools as the baseline; caches, downloaded media, models and credentials remain inside the workspace and outside Git. Do not rebuild the Lake Nyos learning example on skill load. This router installs no software and publishes nothing.

Use studio-self-improvement when the user gives lasting feedback or a review reveals a recurring issue. Save a scoped change in the owning skill, profile, template, or tool and check it on a representative case.
