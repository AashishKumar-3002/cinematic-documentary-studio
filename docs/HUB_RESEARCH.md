# Why this hub is structured this way

Research and repository assessment, 11 December 2026. This is an implementation decision record, not a learned tutorial skill or a claim of measured channel growth.

## Problems observed here

The repository had 34 useful skill folders, several isolated runtimes and a detailed pilot, but its README foregrounded rebuilding that pilot. There was no shared new-project contract, stage router, preferred-agent setup or way to distinguish artifact presence from review. Existing scripts rely on stable relative paths, so moving vendor folders would risk breaking working tools.

## Patterns researched

| Primary source | Relevant pattern | Studio decision |
| --- | --- | --- |
| [Agent Skills specification](https://agentskills.io/specification) | Small discovery metadata; on-demand full instructions and resources | One guide skill routes to relevant specialists; preserve SKILL.md packages and their resources |
| [Vercel skills CLI](https://github.com/vercel-labs/skills) | Discovery and installation are explicit operations | Listable packs, previewable local install and a custom destination; no new package dependency required |
| [Claude skills](https://code.claude.com/docs/en/skills) and [Copilot skills](https://docs.github.com/en/copilot/concepts/customizations/agent-skills) | Host-specific discovery locations | Project-local bridges and explicit filesystem requirements; no promise of hosted-agent compatibility |
| [Dartmouth's video review process](https://services.dartmouth.edu/TDClient/1806/Portal/KB/Article/173797/EdMedia-Video-Review-and-Approval-Process) | Feedback attached to timecodes and successive versions | Version/artifact/timecode review records; no paid review-service dependency |
| [YouTube retention guidance](https://support.google.com/youtube/answer/9314415) | Video-level key moments and comparisons | Dated observations, traffic context and hypotheses in the learning stage; no universal growth scores |

These sources inform workflow design. They do not validate this implementation or demonstrate that a particular storytelling method increases views.

## Implemented foundation

One `studio.py` entry point lists capabilities, plans workflow stages, scaffolds editable projects, reports recorded state and installs local bridge skills. `hub/catalog.json` connects all skills to packs and stage contracts. Project artifacts carry claim IDs, source/asset rights, script questions, spoken anchors, visual/sound roles, versioned reviews and release/learning records. The new guide skill instructs agents to maintain those connections across sessions.

Canonical engines and their paths remain in place. The public surface is reorganized around outcomes and setup, rather than a physical shuffle of working vendor code. The pilot remains a documented legacy example. No live render, upload or migration is triggered by hub commands.

## Next improvements, ordered by the problem they solve

1. **Stale-output detection:** fingerprint script, narration, timing and scene inputs. Mark dependent outputs stale after edits so an old render cannot masquerade as current. Requires engine-specific dependency contracts; current marking is manual.
2. **Evidence and rights preflight:** validate claim/asset references and missing licence fields without claiming automated fact-checking or legal clearance. Start with schema validation, then editorial review.
3. **Local project dashboard:** show the same manifest, current version, open review notes and next action in a browser. Build on the CLI data rather than introducing a second status database.
4. **Renderer adapters:** define a small input/output contract for native film, HTML and selected inserts. Preserve editable native projects and don't pretend arbitrary tools accept the same schema.
5. **Reusable owned asset index:** deduplicate rights-cleared assets, track licence provenance and record usage by project. Keep original media private where distribution rights are absent.
6. **Release/learning feedback:** connect authorized platform analytics to the project's original hypothesis and version. Compare like traffic contexts; distinguish observed outcomes from causal claims.
7. **Platform/host verification:** clean-machine Windows/macOS/Linux runs and actual agent discovery tests. Current filesystem tests cannot prove a live host loaded a bridge or that a full film rebuilt on every platform.

Avoid adding another renderer, model provider or skill merely to enlarge the catalogue. Add capability when a real project exposes a missing handoff or production need. A dashboard and more installed tools alone will not improve writing, narration or trustworthiness.

## Verification of this foundation

The complete 26-test suite passed on the original Windows workspace. The four hub tests also passed under Ubuntu/WSL Python 3.10.12 (the documented production baseline remains Python 3.11+). These exercise catalogue coverage, stage handoffs, project isolation, dry runs, native discovery, bridge updates, collision preflight and protection of edited bridges. All 35 bridge skills were written to an ignored local validation directory. The new router passed the skill validator; source-publication checks, whitespace checks and authored navigation links passed. No live agent-host discovery, fresh-machine dependency install, new film render or upload was performed by this restructuring.
