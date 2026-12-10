# Project handoff

Start with project.json and brief.md. Fill research records before factual scripting. Carry claim/asset IDs into beats and credits. Record actual narration timings in the selected engine's native audio/timing files; timing.json is the hub handoff name, not a universal renderer schema.

Use editorial-review.md for the separate script pass and direction.csv for the second-by-second picture, narration, and sound plan. Record the user's script, final-cut, and release sign-offs with `python studio.py gate`.

Update project.json stage, next_action, outputs and reviews at milestones. A review entry uses stage, artifact, version, reviewer, date and decision; record what was actually reviewed. If an input changes, flag downstream reviews stale. Use review.csv for timestamped corrections.

Source text is shareable only when rights/privacy permit. Downloaded research belongs in the ignored workspace research/ or learned/ directories; generated media belongs in this project's ignored assets/, audio/, out/ or release/ directories. Do not paste secrets into the manifest. No template file is evidence of completed work.
