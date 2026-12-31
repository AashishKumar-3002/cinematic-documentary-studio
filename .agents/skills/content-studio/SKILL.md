---
name: content-studio
description: Route studio requests to the best-fit lead and supporting skills, then complete and verify the requested content work. Use for new productions, narrow edits, research, reviews, release preparation, and resuming projects.
---

# Content studio

For a project managed by the Rushes backend, start with [Agent API](../../../hub/AGENT_API.md) or call the MCP `discover` and `task_context` tools. Use `skill_search`, `skill_page` and `guide_page` for task-relevant source instructions; do not load whole packs by default. Submit render proposals via the shared backend and inspect their job status, takes and review records. Preserve user selection and approval boundaries. If a needed capability is not connected, disclose the gap and use the existing workflow only with the user's agreement. The following existing guidance applies to legacy content projects and remains canonical.

Locate the studio root containing `hub/catalog.json` and `studio.py`. Read `hub/START_HERE.md` and `AGENTS.md`. When invoked through an installed bridge, use its recorded studio root. Read the selected workflow guide and project profile once the request calls for production.

## Understand intent first

- For a new video from plain language, a chapter, script or visual reference, read [video-director](../video-director/SKILL.md) before choosing a workflow. Use its studio recipe and `studio.py direct` for creative intake and project creation. This takes priority over generic length routing and `new` below. Keep narrow edits and existing projects on their current handoffs.

- Interpret the latest request in context. Identify what the user wants done now and what they expect back. Distinguish creating a video, adapting existing material, revising, reviewing, researching, packaging, and resuming. Preserve explicit constraints and use prior preferences only when they apply to this job.
- For a new or repurposed video, derive short-form or long-form from the stated format, duration, intended use, or confirmed project brief. Keep length, aspect ratio, and destination independent. If the choice is still open and materially changes the deliverable, ask “Do you want a short-form or long-form video?” Reuse an answer already given. When the user delegates the choice, pick a suitable format and state the assumption.
- Ask about other missing information only if it blocks the work or materially changes the result. Continue independent work while waiting, such as inspecting source material. Keep project creation and format-dependent production pending until the choice is resolved. Research, edits, and reviews can often proceed without a new format decision.
- Use `python studio.py route --intent <intent>` with `--format short-form` or `--format long-form` once known. Add `--kind explainer` for a new long-form explainer. The conversation interprets intent. This command resolves the workflow or signals that a format choice is still needed. Follow the returned workflow if one is selected, then choose the skills for the requested outcome.

## Select skills for the request

1. **Define the outcome.** Infer the deliverable, the material available, the audience and constraints, and the checks that would demonstrate quality. Distinguish a new production from a revision, review, or release task. Inspect the current artifact and its dependencies for a revision.
2. **Choose and read the lead skill.** Use the [capability map](../../../docs/CAPABILITIES.md), `hub/catalog.json`, and available skill descriptions to identify the skill that owns the main outcome. Respect an explicit tool or skill choice. For a multi-stage job, choose a lead for each stage that needs specialist guidance. Cinematic-film is the primary documentary engine.
3. **Fill specific gaps.** Check whether the lead skill covers the evidence, assets, implementation and verification the deliverable needs. Add a supporting skill only when it owns a concrete contribution, such as verifying claims, aligning graphics to speech, or checking a render. Read the chosen skills and the relevant runtime guides. Check inputs, installed tools, and any dependencies that could affect the result. Search with find-skills if the available skills leave a material capability gap.
4. **Execute and reassess.** Use the selected skills to produce the requested artifact, then check the actual result against the quality criteria. Change the selection if the source, renderer, or review exposes a concrete need. Keep routine routing brief. For multi-stage work, record the lead, useful support, and verification in the project handoff so another session can resume. Ask only when an unresolved choice or missing input materially changes the result.

## Start or resume

- For an end-to-end video, follow the [studio production engine](../../../workflows/production-engine.md). Use its opportunity slate, research and asset checks, editorial script pass, second-by-second direction, cut review, release, and learning loop. Use the selected format guide for execution details.
- Use `studio.py queue` to resume the slate and see current sign-offs. Record the user's explicit script, final cut, and release decisions against the submitted versions with `studio.py gate`. During a review wait, advance independent work on other candidates. Record each feedback item in the project and apply studio-self-improvement for durable lessons.
- For an existing project, read `project.json`, the current artifacts and version-specific review notes. Report what exists, what was actually reviewed and the next action. Older projects without a manifest remain valid; use their existing guide rather than silently migrating or rebuilding them.
- For a new project, use `python studio.py new <slug> --workflow <workflow>` from the studio root. This creates editable handoff documents, not an automatic film. Update the brief and profile for the user; bundled voice/channel preferences are defaults, not universal requirements.
- Use `python studio.py plan <workflow>` to see stage handoffs for multi-stage work. Choose other renderers for a concrete creative or technical reason. Read supplemental `STUDIO.md` before scripts.
- For a genuine capability gap, use find-skills after checking the bundled catalogue. Compare task fit and public adoption, then inspect the source before an authorized project-local installation.

## Connect the work

For recurring topic research, use the [background monitor](../../../docs/MONITORING.md) to collect public feed leads. Review the local inbox with assess-format-demand before selecting a story. State the watch interval, expiry, source coverage and where results appear.

Carry claim IDs from research into the script and beat table. Carry asset IDs and rights into visual plans and credits. Tie narration anchors to actual word timing, visual emphasis and purposeful sound. Templates are editable handoff documents; adapt them into the selected engine's native schema rather than assuming every renderer reads them.

Keep `project.json` current: stage, next action, output paths and review records with version, artifact, reviewer, date and decision. Record facts separately from hypotheses. A file existing, a successful command or a complete checklist is not editorial approval. If inputs change after review, mark downstream reviews stale and identify the affected outputs; do not claim automated dependency invalidation.

Report each meaningful milestone with outputs, review result, open questions and next step. Prefer a representative voice/visual workprint before expensive rendering. Follow the chosen production skill's applicable review gates and the user's existing authorization; do not invent extra permissions.

## Completion

Review the actual render and delivery package, including factual support, media credits, captions, phone legibility and narration/sound balance. Record unresolved defects honestly. Publishing is a separate external action requiring explicit user direction. After publication, use dated actual metrics to propose the next experiment; never promise views.

Keep free local tools as the baseline; caches, downloaded media, models and credentials remain inside the workspace and outside Git. Do not rebuild the Lake Nyos learning example on skill load. This router installs no software and publishes nothing.

Use studio-self-improvement when the user gives lasting feedback or a review reveals a recurring issue. Save a scoped change in the owning skill, profile, template, or tool and check it on a representative case.
