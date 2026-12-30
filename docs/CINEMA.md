# Local cinema workflow

Use [hybrid rendering](HYBRID.md) for local key art, native scene guidance, reviewed animation and finishing in one command.

Use `direct --cinema` to plan photography, `cinema --edit` to finish a studio cut, or `cinema RECIPE` to compose a new sequence. Use Python 3.11 or newer with NumPy and Pillow, plus FFmpeg with libx264 and FFprobe on PATH or in tools/bin. The three example renders use CPU and local code. No model, account, network service or proprietary renderer is required. On Windows you can substitute `py -3.12` for `python3.12`.

## Run a short example

Run from the repository root. Give each render a new output folder.

```sh
python3.12 video.py cinema generation/examples/village.json --out output/rain
python3.12 video.py cinema generation/examples/harbour.json --out output/harbour
python3.12 video.py cinema generation/examples/watch.json --out output/watch
```

| Set | What to inspect | Runtime controls |
| --- | --- | --- |
| village | A four-second cel walk with planted steps, swinging sleeve, wind, reflections and stereo rain foley | seed, offset, effects |
| harbour | Five-second orbit around a fictional trading port. The geometry illustrates reconstruction techniques without making a historical claim. | seed, mm, camera, light |
| watch | A two-second macro and three-second product reveal. A continuous second hand runs through the cut. | macro, mm, offset |

These are reusable designed scenes. The harbour uses projected geometry and depth sorting, so check occlusions at new angles. Its sky stays at sunset. The watch uses a projected dial and procedural materials. The village uses an articulated side view. Harbour and watch are silent. Recipe output is 1280 × 720 at 24 fps before scaling.

## Direct a story or finish an existing master

```sh
python3.12 video.py direct --prompt "A crane shot of a village at night. Then a stranger walks through the rain." --cinema --out output/board
python3.12 video.py cinema --edit output/train/edit --look moon --bloom 0.25 --out output/train-finish
```

The first command writes a plan and storyboard. Use the [director workflow](DIRECTOR.md) for `--animatic` and `--render`. Rules infer framing, lens, focus, camera and lighting from the beat and studio. An explicit lens such as 40 mm takes priority at a cut. Continuous shots retain their lens and light. A generated model may interpret these words loosely. Flat animatics approximate the new camera moves.

The second command expects an existing 24 fps studio-master-v1 edit folder containing master.mp4 and timeline.json. It checks the source hash, dimensions, shot coverage, timing and audio layout. It keeps the native frame size by default, copies the audio bitstream and copies captions.srt if present. It reads the master once for picture processing and leaves the source project intact. For a first render, substitute your own edit path or run one of the examples above.

Global finishing controls apply after shot grades and joins.

- `--look neutral|moon|amber|jewel` applies a fixed RGB curve. The default is neutral.
- `--exposure` accepts −3 through 3 stops. `--bloom` accepts 0 through 1. These operate on display-referred material.
- `--restore` applies gentle spatial and temporal denoising and luma sharpening. Check fine lines and texture for softening or trails.
- `--scale 2` doubles both dimensions with Lanczos. It cannot recover missing detail. Combining both options denoises before scaling and sharpens afterwards.

## Compose local plates

Save a JSON file beside your assets. For example, use a completed AI clip, a transparent graphic exported by Blender and a timed title. Bloodshot and other engines can contribute rendered plates the same way. Render any native projects separately. Only supply trusted local media.

```json
{
  "version": 1,
  "shots": [
    {
      "beat": "reveal",
      "moving": true,
      "look": "amber",
      "layers": [
        {"src": "footage.mp4", "trim": 12},
        {"src": "foreground.mov", "opacity": 0.75},
        {"src": "title.png", "start": 12, "end": 60, "box": [0.08, 0.7, 0.4, 0.2]}
      ],
      "effects": [{"kind": "snow", "wind": -40, "amount": 0.5}]
    },
    {"beat": "reflect", "set": "harbour", "camera": "crane", "mm": 30}
  ]
}
```

Run `python3.12 video.py cinema path/to/recipe.json --out output/composite`. The first layer needs at least 84 frames at 24 fps, including its trim. The foreground needs 72. This cut runs for 156 frames after a 12-frame overlap.

- Use a set, layers, or both. Layers render back to front above the set or a black base. Use relative paths below the recipe, without links. Images can be PNG, JPEG or WebP. Videos can be MP4, MOV, MKV, WebM or AVI. Use an alpha-capable source and decoder for transparency. Layers are picture only. For a finished dialogue mix use `--edit`. Optional recipe-level `foley` accepts rain, train or click.
- The normalized box is left, top, width, height. Content fits the box, centered with its aspect ratio preserved. Frame numbers are zero-based, start inclusive and end exclusive. Video trim counts frames after conversion to 24 fps. Use offset for procedural time in frames.
- Use frames to override a beat. Defaults are action 36, detail 48, reveal 72, reflect 96 and establish 120. Incoming transition accepts cut, dissolve or auto. Auto dissolves into reflective beats and cuts elsewhere. Overlap is the smallest of 12 frames and one third of either neighboring duration, rounded down. A dissolve needs at least three frames on both sides.
- Harbour camera options include locked, track, orbit, crane, handheld, push-in and pull-back. The lens range is 15–120 mm. Light presets are day, sunset, night and studio. Shot look, exposure and bloom use the same ranges as the global controls.
- Effects include rain, snow, smoke and debris. Amount ranges from 0 to 5. Wind is horizontal speed in design pixels per second at 1920 × 1080. Smoke and debris accept a normalized origin pair. Debris bounces on a horizontal floor. These are screen-space effects without scene collision meshes or fracture simulation.

## Review before release

Open review.html beside master.mp4. The cinema.json report records the hash, frame count, dimensions, grade, shot boundaries and signal checks. Each decoded frame is measured at 96 × 54 in grayscale. Black, white, mean brightness jumps of 50 or more within a shot, and possible freezes are flagged. Freeze detection defaults on for procedural sets. Use `moving: true` on motion plates or `false` for intentional stills. A freeze means 12 consecutive pairs below 0.04 mean absolute luma change, or all pairs in a shorter shot.

Exit 0 means the automated checks passed. Exit 2 preserves a flagged render for review. Input or encoding problems stop the export. Review framing, joints, eye lines, character identity, timing and sound yourself. A camera move or rain can hide a stuck hand from whole-frame measurements. Keep the earlier region and pose checks enabled when approving generated takes.
