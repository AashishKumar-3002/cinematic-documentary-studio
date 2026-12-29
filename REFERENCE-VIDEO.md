# Phase 2.8 · Reference-guided video

Start with the [Phase 2.7 setup and local models](LTX-COMPACT.md). Use the
same checkout and Python version. On Windows replace `python3.12` with
`py -3.12`. FFmpeg and FFprobe must be on PATH. The reference commands use
the private environment and installed models only. They never install weights.

## Try one shot

Run these commands in the studio root. Supply an existing clip of your own.
The [example](generation/sequence.example.json) asks for one 49-frame shot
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
- Choose a [style](generation/styles.json) and optionally a shared `look`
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
file hash check. Changing a prompt, asset, pin or review constraint creates
a separate result. A failed explicit redo retains the prior good selection.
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
take is selected as usual. A flagged take returns exit code 2 and retains
the MP4. The durable file is `work/render/generated.mp4` under the attempt,
even if the worker originally printed a temporary path. A normal rerun also
tries to finish an interrupted review before spending another seed. Normal
runs can generate a replacement if the review flags a take.

## Offline checks

    python -m unittest test_reference_video test_video_catalog test_ltx_ready test_video_models test_video_registry tools.tests.test_local_video_ai

The reference tests use generated FFmpeg media and substitute the inference
step. Validate real model performance on each target machine.
