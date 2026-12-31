# Phase 2.8 · Reference-guided video

Start with the [Phase 2.7 setup and local models](LTX-COMPACT.md). Use the
same checkout and Python version. On Windows replace `python3.12` with
`py -3.12`. FFmpeg and FFprobe must be on PATH. The reference commands use
the private environment and installed models only. They never install weights.

## Try one shot

Run these commands in the studio root. Supply an existing clip of your own.
The [example](../generation/sequence.example.json) asks for one 49-frame shot
under a cherry tree. Adapt the prompt and pose to match your reference.

    python3.12 video.py sequence generation/sequence.example.json --video input.mp4 --at 1.6 --out output/breeze --dry-run
    python3.12 video.py sequence generation/sequence.example.json --video input.mp4 --at 1.6 --out output/breeze --wait 3600

Omit `--at` for automatic selection or use `--image start.png` for a prepared
still. Without either, a shot with no explicit source starts from a local
text-to-video draft. A draft needs a cinematic model and costs an extra render.
Add `--bits 4` to require a compatible four-bit model for every role used.
Leave it off to use installed device defaults. A first run with a missing
role pin benchmarks installed candidates for that role. The image benchmark
uses a moving ball. The actual shot uses your reference. A failed benchmark
leaves the previous pin in place. See the benchmark subfolder for the log.

A dry run validates the plan and describes inputs without benchmarking or
rendering. It cannot establish that an exact video timestamp decodes or that
a model fits available memory. Run from a short output path on Windows.
Use one writer per output directory.

## Prepare a reusable reference

    python3.12 video.py keyframe --video input.mp4 --out output/still
    python3.12 video.py keyframe --prompt "A courier at a station, facing the camera" --style anime --out output/draft
    python3.12 video.py character add courier-v1 output/still/reference.png --description "Black jacket, rust scarf"
    python3.12 video.py character list
    python3.12 video.py auto --character courier-v1 --prompt "The courier waits on the platform" --camera locked --motion "A train passes in the background" --frames 25

Keyframe selection samples up to 12 frames and ranks detail, contrast,
clipping and stability. It cannot decide whether a pose fits the script.
Inspect `reference.png` and `keyframe.json`. Use a new output directory for
another selection. Character registration copies a normalized PNG to
`.characters` under STUDIO_LTX_ROOT and checks its SHA-256 when reused.
Use a new ID to keep a revision. A saved character image conditions the
whole opening frame, including its background. For a new composition,
supply a reference with that composition.

Single-shot `auto` and `generate` accept `--image` or `--character`. Add
`--end-image end.png` to target a final pose on native MLX or Diffusers LTX.
The renderer anchors frame 0 and frame N−1. Use 8k+1 frames at 24 fps.
The older Phosphene adapter lacks end conditioning. Use `--seed` for a
repeatable input seed. Sampling can still vary across devices.

## Plan several shots

Save this JSON next to the indicated assets. Use lowercase IDs. Keep media
paths inside the plan directory. CLI fallback paths resolve from the shell.

```json
{
  "version": 1,
  "defaults": {
    "style": "documentary",
    "look": "colour-board.png",
    "camera": "locked",
    "frames": 25,
    "retries": 1
  },
  "shots": [
    {
      "id": "platform",
      "character": "courier-v1",
      "prompt": "The courier waits for the train.",
      "pose": "Arms at sides.",
      "motion": "The scarf moves slightly in the wind.",
      "region": [0.4, 0.15, 0.6, 0.48],
      "travel": 0.1
    },
    {
      "id": "departure",
      "image": "doors-open.png",
      "end": "doors-closed.png",
      "prompt": "The train doors slide together.",
      "seed": 18
    }
  ]
}
```

- Plan fields override `defaults`. Each shot needs an ID and prompt. Use
  one source from `character`, `image`, `video` with optional `at`, or
  `keyframe` containing a draft prompt. Identical drafts with the same
  seed and pin share a frame within a sequence. CLI fallback images and
  videos fill only missing sources.
- Choose a [style](../generation/styles.json) and optionally a shared `look`
  still. The palette guides the prompt and supplies colour statistics for
  review. It does not transfer an artist's style or force exact colours.
- Camera choices are `locked`, `pan-left`, `pan-right`, `push-in`,
  `pull-back` and `track`. Camera, pose and motion are text instructions.
  Only the locked camera has a dedicated movement check.
- Use `region` for a textured feature such as a face or costume, with
  normalized left, top, right, bottom coordinates in the starting still.
  The centre crop to the pinned aspect ratio must retain that region.
  `travel` limits horizontal or vertical displacement as a fraction of
  the frame. Omit this limit for subjects meant to move across the shot.
  Both options can also be supplied as sequence flags. Character add accepts
  `--region` to save a reusable box.

## Review multiple regions and poses

Use the [breeze settings](../generation/breeze.review.json) only for the example
framing with the near wrist on screen left. For other shots, copy the file
and mark the features in your own starting image. Use normalized left, top,
right, bottom coordinates. Here is how to review an existing take without
rendering or changing its selection.

    python3.12 video.py review clip.mp4 --camera locked --checks generation/breeze.review.json

For a sequence, put the same object in `defaults.checks` or a shot's
`checks`. The CLI supplies defaults. A shot-level object replaces the
whole default object. Each region needs a box and can have its own
`travel` limit. Up to 16 regions can be tracked. Pose rules measure how
far a part moves relative to an anchor, allowing both to move together.
A limit of 0.08 allows up to 8% of frame width horizontally and 8% of
height vertically. The third consecutive violation triggers a flag.
Reports include event names, first flagged frames, peak changes and scores.

For a free limb in a locked shot, add `"coupled": true` to a pose pair.
This flags `stuck_region:part:anchor` when the part stays nearly identical
to the opening frame while the anchor changes for about a third of a
second. The check compares fixed patches with frame zero using mean
absolute RGB differences of at most 1 and at least 8 respectively on
a 0–255 scale. Leave it off for a hand on a railing or other fixed contact.
Changing shadows or an object crossing the shoulder can also trigger this
signal. Inspect the result before choosing another take.

The tracker matches small patches on a 96 × 54 grid. Use textured details.
Occlusion, scale, camera rotation or lighting can confuse it. Boxes are
manual. These checks cannot establish skeletal accuracy or simulate physics.

## Compare the result with the prompt

    python3.12 video.py review clip.mp4 --prompt "Hold both hands still as the scarf moves" --vision advisory

For sequences, append `--vision advisory` or `--vision required` to use
the full prompt including camera, pose and action. Without the flag the
reviewer makes no Ollama requests. With it, Studio queries the local
Ollama service on 127.0.0.1 and checks for eligible installed vision
models. Set STUDIO_VISION_MODEL to an exact discovered name to restrict
selection. Studio never pulls a model for review. It submits five evenly
spaced frames and up to two flagged samples, with their original indices.

Advisory verdicts influence ranking and allow manual review. Unavailable
models are reported. Required mode stops before rendering if no model is
eligible. It accepts only a pass. A revise verdict can trigger a retry.
Uncertain evidence stops further seeds for that shot. Verify fine detail
and brief events such as blinks manually, as samples can miss them.

## Select takes and keep continuity across shots

    python3.12 video.py sequence plan.json --out output/film --takes 2
    python3.12 video.py sequence generation/continuity.example.json --video input.mp4 --at 1.6 --out output/continuity --dry-run

Use `takes` (1–16, default 1) to target several passing candidates. With
two takes and one retry, a fresh shot costs at most three renders. After
the budget runs out the best available passing take wins. Each passing take
starts at 100. The report shows deductions for reference error, tracked
appearance, palette, relative pose and optional vision verdict. Ties favour
earlier attempts. This score compares takes of the same shot. Failed takes
never enter the ranking. Use `--redo SHOT` for a fresh pool.

The [two-shot example](../generation/continuity.example.json) assigns a
`continuity.group` and a list of tracked region names. Keep those names
consistent within the group. Each shot may place its boxes differently.
The first selected shot supplies a fixed 4 × 4 average colour layout
per tracked patch. Later shots compare each frame against this anchor.
Three consecutive mean absolute RGB errors above `max_error` (default
32 on a 0–255 scale) trigger review. If the first shot fails, dependent
shots wait for a valid anchor. Changing the anchor rechecks subsequent
shots. Use separate groups for deliberate lighting or costume changes.
Similar colours can hide a change of identity.

## Inspect and retry

    python3.12 video.py review clip.mp4 --camera locked --region 0.4 0.15 0.6 0.48 --travel 0.1
    python3.12 video.py sequence plan.json --out output/film
    python3.12 video.py sequence plan.json --out output/film --redo departure

Review expects a single uninterrupted shot. It checks every frame at reduced
resolution for extended holds, low contrast, jumps, colour drift and optional
subject drift. It compares supplied first and last anchors and checks locked
camera motion on textured borders. Frame numbers start at zero. Region
tracking measures patch similarity and can lose the subject under occlusion,
changes of scale or pose. A technical pass still needs editorial review of
faces, hands, acting and intent. Review audio separately.

`sequence.json` lists selected MP4 paths relative to the output directory.
Each attempt keeps the job, review evidence and available media. These are
individual shots ready for editing. A failed visual check gets a new seed,
up to `retries` additional attempts per invocation (default one). Use zero
for a single attempt. A runtime or memory failure interrupts the run.
Resume with the same command. Unchanged accepted shots are reused after a
file hash check. Changing the prompt, asset, pin or original region/travel options creates
a separate result. Changing named checks, vision settings or continuity
can reuse verified generation receipts and rescore the existing MP4s. A failed explicit redo retains the prior good selection.
Exit codes are 0 for success, 2 for a visual review flag or CLI usage error,
75 for memory deferral and 1 for other handled errors.

### Recover a completed render after a review interruption

If decoding stopped after a render, keep the attempt directory intact and
repeat the original sequence command with `--review-only` appended. Use the
same input, pin, output directory and settings. For example, after running
the example above:

    python3.12 video.py sequence generation/sequence.example.json --video input.mp4 --at 1.6 --out output/breeze --review-only

This mode never benchmarks, renders or retries. It verifies the saved job,
model, input and MP4 hashes, then reviews the existing take. A passing
take can be selected even after an interrupted review. This mode also
rechecks already selected and earlier verified attempts. If none pass,
the sequence returns exit code 2 and keeps the MP4s. The previous
selection moves to superseded.json. To recheck a completed example with
additional checks, preserve the original flags and append
`--checks generation/breeze.review.json --review-only`. The durable file is `work/render/generated.mp4` under the attempt,
even if the worker originally printed a temporary path. A normal rerun also
tries to finish an interrupted review before spending another seed. Normal
runs can generate a replacement if the review flags a take.

## Control motion and retries

For the same framing as the breeze example, try the
[controlled version](../generation/breeze.controlled.json) on existing takes.
Keep the same source, timestamp, bits and output folder as the original
run. The example includes the original head box and travel limit.

    python3.12 video.py sequence generation/breeze.controlled.json --video input.mp4 --at 1.6 --bits 4 --out output/breeze --review-only

This rechecks original unmasked takes without inference. A previously
selected still overlay can no longer pass as a successful arm correction.
If the original takes all fail, the result is `needs_review`. It is safe to
inspect the rejected preview. To try one fresh take with connected body
motion and automatic reference anchors, use the same command with
`--redo breeze --max-renders 1 --no-history` in place of `--review-only`.
The old files remain available. A new render may still need review.

### Anchors and motion regions

- Set `anchors` in defaults or on a shot. The default `auto` reuses the
  fitted reference at the end of a locked shot when the shot has relative
  pose checks or a zero subject travel limit. Native MLX and Diffusers LTX
  support this. Other adapters stay first-frame only. An explicit `end`
  image takes priority over automatic controls. Use `first` to disable
  automatic end anchoring or `hold` to require the reference at both ends
  of a locked shot. Omit overrides when providing a separate end image.
- Optional `motion_regions` is an array of up to 16 boxes. Each uses
  normalized left, top, right and bottom edges in the **output** frame.
  The CLI equivalent is repeated `--motion-region LEFT TOP RIGHT BOTTOM`.
  Use only on locked shots without a different final image. The editor
  retains generated video inside the union of boxes and the cropped
  reference elsewhere, feathering boundaries. It copies the audio and
  saves a separate H.264 MP4. The original stays in `work/render`.
- This is post-processing. The model still generates the entire frame.
  Check seams and objects crossing a boundary. A static patch can hide
  generation errors. Review the composite and the original separately.
  For a tracked pose pair, the generated area must fully cover both
  regions and their enclosing rectangle, including room for feathering.
  A mask crossing that rectangle is rejected before take reuse or generation.
  For people, prefer an unmasked shot and review the whole silhouette.

### Generation, evidence and local feedback

    python3.12 video.py sequence plan.json --out output/film --max-renders 1

Use `--max-renders N` to cap new takes **per shot** on this invocation.
A prompt draft or missing model benchmark can still cost additional work.
Use `--review-only` to guarantee no inference. A normal run can immediately
reuse a passing selection. Use `--redo SHOT` for a fresh set of takes.

Each new attempt records `strategy.json` and the actual job. The next take
responds to measured defects with targeted directions. Repeated position
drift under automatic control can add a middle reference on a locked shot
of at least 17 frames. Frozen motion backs off automatic conditioning.
Manually specified endpoints, pinned steps, memory checks and verdict
limits remain in force. Semantic evaluation still uses the original
direction. The controls guide inference and cannot guarantee a pose.

When nothing passes, `sequence.json` can include `best_rejected` with a
relative video path, seed, events, review path and rank. Inspect this
candidate manually. Smaller ranks favour fewer severe problems, fewer
flag types, less accumulated event duration and lower pose and colour
changes. Rejected media cannot win the passing pool. A failed render
without a verified playable video has no preview.

The output folder's `.feedback` index keeps up to eight selected take
references per matching configuration. New shots can start with the
highest-scoring verifiable strategy for matching runtime, pin, length,
pose, action, style, camera and review settings. The original shot
description, seed and media stay specific to each shot. The index stores
no model weights or prompt text. Review-only runs, rejected shots,
uncertain vision reviews and composites do not train this preference.
Use `--no-history` to bypass both reads and writes. Cache reuse for the
same shot remains independent.

## Phase 2.9 · From shots to a scene

Try this seven-second example from the repository root with Python 3.11 or 3.12, NumPy, Pillow, FFmpeg and FFprobe. Choose a fresh folder. It renders four procedural clips and runs real review and assembly without a model or network connection.

    python3.12 -m tools.scene_study output/keeper-scene

Watch `output/keeper-scene/edit/master.mp4`. The wide shot cuts to the raised hand. The close-up continues through the release, then cuts back to the lake. The four source lengths are 36, 33, 33 and 67 frames. One shared frame is removed, giving 168 frames at 24 fps. The example is silent. Inspect the plan in `edit.json`, review evidence in `review/` and the edit decisions in `edit/timeline.json`.

### Continue motion or change the angle

A shot with `continue_from` uses the **last decoded frame of the preceding selected shot**. It takes precedence over the command-line fallback. Use it only when both shots share one exposure. Supply an independent opening image for a cut. This example uses a local opening take, a generated continuation and a cut to another camera.

```json
{
  "version": 1,
  "shots": [
    {"id":"lift", "clip":"lift.mp4", "frames":33, "prompt":"A hand rises."},
    {"id":"release", "continue_from":"lift", "frames":33, "retries":0,
     "prompt":"The palm opens and the butterfly lifts off."},
    {"id":"lake", "image":"lake.png", "frames":49, "prompt":"A wide view of lights over water."}
  ]
}
```

Use the usual sequence environment for generation. On Windows replace `python3.12` with `py -3.12`. Use a new destination after `--assemble` on each export.

    python3.12 video.py sequence plan.json --out output/takes --dry-run
    python3.12 video.py sequence plan.json --out output/takes --assemble output/cut-01 --max-renders 1 --wait 3600

- `clip` uses the supplied footage itself. `video` still extracts a reference image for generation. Keep clip paths inside the plan directory. Use upright square-pixel MP4, MOV or MKV at 24 fps with even dimensions of at least 32 pixels and an exact frame count of at least two. Generated shots still require 8k+1 frames.
- A local clip is copied into the review cache and checked once per new selection. It can follow another shot with `continue_from` when it repeats that shot's last frame. It accepts review checks and skips benchmarks, generation, masks and retries.
- A continuation cannot specify its own opening image, character, draft or reference video. A failed predecessor blocks dependent shots while independent cuts can proceed. Changed upstream video bytes invalidate continuation inputs. The handoff carries appearance from one frame. It cannot preserve exact velocity or guarantee character identity.
- The sequence must pass before assembly. A retained earlier take after a failed redo still needs review. Check `sequence.json` for flagged shots. Run again with the same takes folder and `--redo SHOT` to regenerate selectively.

### Export a passing sequence again

    python3.12 video.py assemble output/takes --out output/cut-02

This command does no inference. It verifies saved selections, review results and media hashes. Cuts retain every frame. Continuations require matching aspect ratios and discard the shared first frame. The exporter checks the overlap and the first kept frame for a visible jump with a coarse RGB comparison. Inspect the seam at playback speed as well.

The first shot sets the canvas. Different sizes at cuts are scaled to fit with padding. Available source audio is conformed to stereo 48 kHz and trimmed with the picture. Missing tracks leave silence at the correct times. Use `--silent` on the standalone command to discard all audio. The output is a new folder with an H.264 MP4 and a timeline containing zero-based start and exclusive end frames, source hashes and join measurements. The studio's editorial and release approvals remain separate.

Run the focused tests with `python -m unittest tests.production.test_video_scene`.

## Offline checks

    python -m unittest tests.quality.test_video_strategy tests.quality.test_video_checks tests.production.test_reference_video tests.engines.test_video_catalog tests.engines.test_ltx_ready tests.engines.test_video_models tests.engines.test_video_registry tests.engines.test_local_video_ai

The reference tests use generated FFmpeg media and substitute the inference
step. Validate real model performance on each target machine.
