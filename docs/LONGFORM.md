# Phase 7 · Long-form, multi-scene production

Use `video.py longform` to build a whole episode out of independently resumable [production jobs](PRODUCE.md). Each scene can contain generated shots, footage or both. Chapters mark positions in a single 24 fps master. Nothing is uploaded.

## Try it locally

Run from the repository root with the studio Python environment, NumPy, Pillow, FFmpeg and FFprobe. On Windows replace `python3.12` with `py -3.12`.

```sh
python3.12 video.py longform generation/examples/episode.json --quality preview --plan-only --out output/crossing
python3.12 video.py longform --status output/crossing
python3.12 video.py longform --resume output/crossing --wait 3600
```

The [starter episode](../generation/examples/episode.json) exercises two chapters, three short scenes, a shared frame, a prop state change, automatic effects and a six-frame dissolve. Plan first. The printed JSON under `plans/` lists sources, dependencies and the maximum new take count, excluding drafts and calibration. Planning runs without inference. A new plan preview in an existing folder leaves the active edition unchanged. Run the edited script without `--plan-only` to apply it.

Rendering this example needs local cinematic and image-to-video models. Existing device checks and pins still apply. Leave precision automatic or specify `--bits 4` when creating the plan if both roles have compatible models. Use `--studio` to select a recipe such as documentary or anime. The default quality is production. Preview keeps the first finished scene's dimensions and fits other scenes without stretching. A larger export cannot recover all source detail.

For a weights-free test, save this as `story.json` next to two local 24 fps clips with motion.

```json
{
  "version": 1,
  "chapters": [
    {"title": "Departure", "scenes": [
      {"id": "dock", "text": "The train leaves.", "clips": {"1": "a.mp4"}}
    ]},
    {"title": "Arrival", "scenes": [
      {"id": "town", "text": "The doors open.", "clips": {"1": "b.mp4"}, "dissolve": 4}
    ]}
  ]
}
```

```sh
python3.12 video.py longform story.json --out output/route --quality preview --jobs 2 --vision off
```

## Write a script or direct the cut

Plain text and Markdown accept one action per line or a paragraph of sentences. Use `#` for chapters and `##` for scenes. Outside named scenes a blank line starts a new scene. Text splits at most every four actions by default. Unheaded scripts start another chapter after six scenes. Override with `--scene-beats` and `--chapter-scenes`. Text IDs follow scene order. Use stable JSON IDs for projects you expect to rearrange.

Version 1 JSON takes ordered `chapters`, each containing a title and a nonempty list of scenes. Every scene needs a unique portable lowercase `id` and action `text`. Paths are relative to the JSON folder. Keep assets inside it.

| Field | Effect |
| --- | --- |
| `context` | Common visual or narrative direction at episode or scene level. An opening pronoun can also carry the previous action. |
| `image`, `clips` | Opening still or supplied footage indexed by beat starting at 1. A scene with supplied footage uses cuts between beats. |
| `continue` | Use the preceding scene's last retained frame as opening art. The shared frame appears once. This needs a generated opening, with no opening dissolve or manual head trim. |
| `trim_in`, `trim_out` | Remove whole frames from the head or tail of the scene and trim sound and subtitle timing accordingly. |
| `dissolve` | Overlap the preceding scene by this many frames with a matching audio crossfade. Default 0 gives a cut. Transitions must leave a clean frame. |
| `audio` | Use `source`, `auto` for recognized local effects, or a scene-relative [score](../generation/examples/rooftop.audio.json) using local shot IDs such as `shot-001`. |
| `narration` | UTF-8 file with one spoken line per beat. A dash skips a beat. Keep lines within imported footage duration. Use separately from an authored score. |

The episode-level `bed` accepts a local audio file for continuous ambience or a soundtrack. It loops until the end. Set `bed_db` between -60 and 0, default -18. Dialogue, effects and other scene audio remain on the timeline. Check overlapping speech and subtitles manually at transitions. The editor handles two scenes at a time and stages 48 kHz stereo audio on disk, about 23 MB per minute, alongside the picture and scene jobs.

## Reuse characters, locations and props

Define `entities` as in the example. `present` selects visible IDs and defaults to all. `changes` updates declared state before the scene and persists even when an entity is off screen. Use optional world features for measured visual continuity, for example this entry inside an entity.

```json
"features": {"coat": {"box": [0.2, 0.35, 0.42, 0.69], "max_error": 32, "variant_by": "wardrobe"}}
```

Declare `wardrobe` in that entity's state or omit `variant_by`. Set scene `boxes` such as `{"mira": {"coat": null}}` for occlusion, or replace null with the correct normalized left, top, right, bottom for the framing. Boxes apply to each beat in the scene. Split scenes for changes of framing. The first passing feature supplies the reference for subsequent checks. Colour and edge comparisons can flag drift. They cannot prove identity or narrative accuracy.

Use a separate output directory for each episode. A subsequent script can introduce new entities and change inherited state. Give it a new episode ID in the same series. The previous verified edition provides the world, feature anchors, episode history and last action.

```sh
python3.12 video.py longform next.json --previous output/crossing --out output/crossing-next --plan-only
```

## Resume and revise

- On constrained hardware keep the default single worker. Two workers require `--jobs 2`, preview quality, vision off, independent supplied footage without authored sound or narration, four logical CPUs and at least 4 GiB available as reported by psutil. Otherwise the scheduler serializes jobs. Generation and restoration always run one scene at a time.
- Resume with `--resume DIR`. Keep trusted project files and sources in place. One producer holds the episode lock. A new take budget defaults to one per generated shot per recipe. Set `--max-renders` when creating the plan.
- Re-run the original script command with the same creative settings after edits. Add `--redo signal` to start a fresh scene with another seed. Repeat the flag for other IDs. Unchanged jobs are verified and reused. Changed visual anchors or frame handoffs can invalidate dependent jobs. Edit-only changes rebuild the master without new generation. Completed editions stay under `edits/`.
- `episode.json` records progress, the active edition and checksums. Open the printed `review.html` beside `master.mp4`, optional `captions.srt`, `cinema.json`, `delivery.json` and `continuity.json`. Review scene flags, faces, motion, dialogue and story by eye and ear. Artistic approval remains pending.
- Exit 0 covers plan, status and technical pass. Exit 2 means review. A rejected take blocks delivery, while a flagged finished scene carries its warning into the episode. Exit 75 means deferred, 130 interrupted, 1 failed. Other independent scenes can finish after a rejected take.

## Verify locally

Run `python3.12 -m unittest tests.production.test_episode`. Set the environment variable `STUDIO_TEST_LONGFORM=1` to include a five-minute synthetic three-chapter test with generated test patterns and noise. It checks 7,200 frames and 14,400,000 samples per channel without model downloads.
