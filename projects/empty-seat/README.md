# The Empty Seat project handoff

Read [the brief](brief.md), [the shot plan](direction.csv) and [project state](project.json). Use the [anime production setup](../../workflows/anime-fiction.md) to rebuild the window render or set up a second episode with the same cast and look.

The Sculta setup proof uses [editable scene sources](forma/) and tests the mesh-to-motion-to-render handoff with a rigid head-turn proxy and a separately timed window reveal. Run `./projects/empty-seat/forma/proof-windows.ps1` from the repo root after installing the tools. Open `.cache/empty-seat/forma/setup-proof.mp4` to review it.

The earlier Blender check also saves an editable scene and two images. At frame 1 the reflection is empty. At frame 289 the figure appears in the glass while the seat stays empty. Both proofs use simple geometry. Finished character design, facial rigging, and sound belong to the production pass.

The vertical look test uses new art inspired by the two public reference covers. It tests expressive 3D-style faces, warm light against cold rain, and a cut timed to the window reveal. The local edit combines three original storyboard panels, camera moves, a rain layer and synthesized foley. Rebuild with `python projects/empty-seat/look-test/render.py` when the generated board is in `.cache/empty-seat/look-test/storyboard.png`. The prior Sculta test covers actual proxy rig motion. The vertical look test establishes a target for the production rig and lighting. [Kyu Gatha reference](https://www.instagram.com/reel/DhR1FiBMU3W/) · [Moh Frame reference](https://www.instagram.com/reel/DhWAWoUK0U9/)

The second test applies the [timed analysis of both reels](look-test/reel-analysis.md) in a 12-second anime cut. The ticket changes on screen, the edit cuts wide to establish the empty bus, and the passenger's eyes move before the window reveal. Rebuild with `python projects/empty-seat/look-test/anime_motion.py` using the generated `anime-board.png` and the three local Kokoro lines in `.cache/empty-seat/anime-motion/`. This proof uses localized 2D deformation of the original artwork as its character animation method.

Use editorial-review.md for the separate script pass and direction.csv for the second-by-second picture, narration, and sound plan. Record the user's script, final-cut, and release sign-offs with `python studio.py gate`.

Update project.json stage, next_action, outputs and reviews at milestones. A review entry uses stage, artifact, version, reviewer, date and decision; record what was actually reviewed. If an input changes, flag downstream reviews stale. Use review.csv for timestamped corrections.

Source text is shareable only when rights/privacy permit. Downloaded research belongs in the ignored workspace research/ or learned/ directories; generated media belongs in this project's ignored assets/, audio/, out/ or release/ directories. Do not paste secrets into the manifest. No template file is evidence of completed work.
