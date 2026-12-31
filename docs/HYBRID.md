# Hybrid rendering

Run `python3.12 video.py hybrid` from the repo root. On Windows use `py -3.12`. Use a new output folder each time. The command applies photographic direction, prepares each source, reviews rendered takes, assembles accepted footage and finishes the master. The existing `direct`, `sequence` and `cinema` commands remain available separately.

## Two reference shots

The two prompt files work with your own stills. For the supplied example pack, unpack the two PNGs into a directory called references. They are original AI-generated opening frames provided separately from the repository. The harbour is fictional. These examples each use one 49-frame shot at 24 fps.

```sh
python3.12 video.py hybrid --studio anime --file generation/examples/rain-walker.txt --image references/rain-walker.png --frames 49 --wait 3600 --out output/walk
python3.12 video.py hybrid --studio documentary --file generation/examples/harbour-dawn.txt --image references/harbour-dawn.png --frames 49 --wait 3600 --out output/port
```

On a Mac with the existing 4-bit MLX bundle, add `--bits 4` to require 4-bit generation. Leave precision automatic on machines with different installed models. Use `--plan-only` and a different destination to inspect the decisions before rendering. Planning skips image and video generation and cannot include an audio score. The optional local story planner still runs if explicitly requested. The preliminary plan in a planning folder lacks rendered guides and generated art. Use the hybrid command for the full run.

## How selection works

| Input on a beat | Result |
| --- | --- |
| `--clip 2=shot.mp4` | Review the supplied 24 fps footage at its existing duration. |
| `--image opening.png` or `--art 3=location.png` | Use the image for the first beat or numbered cut. Skip draft generation. |
| A continuous beat or a world match | Condition on the final frame of the accepted predecessor. |
| `--image-model PATH` | Create missing art with a local SD or SDXL Diffusers directory, then animate the selected image. |
| No artwork and no scene | Make a short cinematic draft, rank frames and animate the chosen reference with the image-to-video pin. |
| `--scene 1=scene.blend` or `--scene 1=film.blood` | Render geometry, materials, lighting and movement in the original application. For anime or illustration with eligible installed guidance and at least 17 frames, use that render as motion guidance. Supplying art also requests guidance. |
| `--guide 1=scene.blend`, `--guide 1=film.blood` or `--guide 1=movement.mp4` | Require native MLX or Diffusers LTX conditioning. Feed interior frames every eight frames with strength 0.35 by default. Supply a separate opening image for a different look or start from the first frame of the guide. |
| `--overlay 1=title.png` | Center and fit a transparent PNG or an alpha MOV, MKV or WebM over that beat during finishing. Audio comes from the assembled edit. |

Beat numbers start at 1. Use one action per line and `--transition cuts` for independent images. Use `--world`, `--audio` and `--checks 1=checks.json` for existing continuity, performance and pose policies. Draw boxes for the actual reference. The wrist positions in another project may cover empty space here.

### Runtime and quality

- Native and footage runs need NumPy, Pillow, FFmpeg with libx264 and FFprobe. Supply trusted local scenes only. Blender runs with auto-execution disabled. Bloodshot uses the existing trusted film binary or registered checkout. The film name must match. Author the native scene at 24 fps. Blender renders frames 1 through the requested count. Video guides and Bloodshot output must already have that exact count. Missing requested engines stop the job.
- For AI runs, use the existing local video setup and compatible installed bundles. `video.py models` lists local bundles and `video.py catalog --role image-to-video` shows device recommendations. The hybrid command uses installed generation models. Only an explicit `--install` can download a restoration checkpoint. It delegates execution to the sequence runtime, which reuses validated per-role pins or benchmarks installed candidates. The first image-to-video benchmark is separate from the cinematic benchmark. The measured pin determines actual resolution. Hardware ranking uses total capacity. Use `--wait 3600` for live video memory pressure.
- Optional still generation uses a trusted local Diffusers directory with model_index.json and safetensors. Set `STUDIO_IMAGE_MODEL` or supply `--image-model`. Standard StableDiffusionPipeline and StableDiffusionXLPipeline layouts are supported. Custom scripts are refused. The separate worker exits before video inference. It uses MPS, CUDA with offload on smaller cards, or CPU. Memory estimates do not guarantee a successful render. Image generation and video precision are separate. `--art-variants 2` creates two candidates and scores contrast, clipping and detail. Check the selected image under art/.
- `--max-renders 2` allows a second generated take on rejection. The default is one. Draft and benchmark work is separate. Rejected takes stay in takes/. Automatic vision review uses an eligible local Ollama vision model as a required check if discovered. Otherwise the report records technical checks only. Use `--vision required` to stop when no reviewer is available, `--vision advisory` to record feedback or `--vision off` for no semantic model. The vision review samples shots before overlays. It cannot certify every frame.
- Finishing uses the moon curve on all-night sequences and neutral otherwise. Override with `--look neutral`, `--look amber` or `--look jewel`. Optional `--scale 2` uses Lanczos. `--restore`, `--exposure` and `--bloom` use [cinema controls](CINEMA.md).

## Blender proof without neural weights

Build the example in an empty Blender 4.x background session. The example is a small brass orrery with orbiting bodies, a moving camera and reflected area lights. It uses CPU Cycles and requires no external assets.

```sh
blender -b --factory-startup --python-exit-code 1 --python generation/examples/orrery.py -- output/orrery.blend
python3.12 video.py hybrid --studio ad --prompt "Camera orbit around a turning miniature brass orrery with an illuminated sun and a jade planet." --scene 1=output/orrery.blend --frames 49 --restore --bloom 0.25 --out output/orrery
```

## Read the result

Inspect hybrid.json for requested routes, actual pins, source hashes, shot scores and vision status. `planned` only records the proposed routes. Check takes/sequence.json for rejected attempts, contact-sheet.html for selected shots and finish/review.html for final playback. The assembled edit stays in edit/. The finished video is finish/master.mp4. A flagged final encode stays available for inspection. A rejected source shot blocks assembly. A technical pass still requires human review of poses, feet, hands, motion, lighting, scene continuity and audio.

## Phase 6.2 production delivery

The default is `--quality preview`. For a new take on Apple Silicon with a working 4-bit MLX installation, run

```sh
python3.12 video.py hybrid --studio anime --file generation/examples/rain-walker.txt --image references/rain-walker.png --frames 49 --bits 4 --quality production --audio auto --max-renders 2 --wait 3600 --out output/anime62
```

To finish an existing 24 fps clip without rerunning inference, use

```sh
python3.12 video.py hybrid --studio anime --file generation/examples/rain-walker.txt --clip 1=output/anime61/finish/master.mp4 --quality production --audio auto --out output/refinish62
```

On Windows use `py -3.12` and omit `--bits 4` unless the installed backend supports it. Choose a fresh destination for each run. Use the original take to avoid grading an already finished clip twice.

### Picture and motion

- Production fits the whole frame into 1920×1080 or 1080×1920 at 24 fps. Different aspect ratios have black borders. Compare `source_size` and `output_size` in hybrid.json. Upscaling cannot recover missing anatomy or guarantee native HD detail.
- `--native auto` reuses an eligible measured production size or estimates a conservative size when no calibration is available. Use `--native benchmark` to test larger sizes or `--native pinned` to keep the role pin. See Phase 6.3 below.
- `--upscaler auto` prefers installed PyTorch restoration for the selected style, then an existing realesrgan-ncnn-vulkan installation on PATH or at STUDIO_REALESRGAN. If neither is available it exports a Lanczos copy flagged for review. Use `--upscaler neural` to require the style model, `--upscaler realesrgan` to require NCNN with its realesrgan-x4plus weights, or `--upscaler lanczos` to request a resize explicitly.
- `--cadence auto` looks for regular two- or three-frame holds and attempts FFmpeg motion interpolation separately within each shot. Check hands, feet and occlusions for ghosting. Set `--cadence preserve` for deliberate holds or if interpolation introduces artifacts.
- For a side view with a left or right tracking walk and an opening image, optionally pass `--walk-box '1=.18,.02,.54,.94'`. Use your actual full-body bounds as fractions of image width and height in left, top, right, bottom order. This experimental guide uses a simple leg rig at low strength. It needs at least 17 frames and a compatible conditioning backend. A separate guide takes precedence over automatic pose guidance. Omit manual bounds when using a separate guide.
- Optional heel tracking needs MediaPipe in the active Python environment and a local Pose Landmarker task via `--pose-model PATH` or STUDIO_POSE_MODEL. A usable opening pose can also supply bounds. Stylized characters and occlusions can defeat detection. Check the feet manually when tracking is unverified.

### Sound and review

Production defaults to `--audio auto`. Scene words can add local rain, wind, shore, train and footstep effects to the available source sound. Review `auto-audio.json` for planned cues. Footsteps follow estimated beats unless the optional pose analysis finds a matching set of separated contacts. See `footstep_timing` for the actual method and zero-based frames per shot. For exact timing, edit a copy of the planned score and supply it with `--audio PATH`. Existing dialogue and local voice scores also work. Automatic sound adds no speech or music. Use `--audio source` to skip additional effects.

The production mix targets −21 dBFS RMS with peak headroom and a gain limit. It checks the final encoded audio for silence, quiet shots, peaks and timeline mismatch. Timing checks cannot prove that a footfall or a spoken word matches the picture.

Read `hybrid.json` and watch `finish/review.html`. A static background during a requested lateral tracking walk can trigger a generated take retry within `--max-renders`. Imported clips are never regenerated. Exit code 2 requests review. If the final encode was flagged, the master remains available. Inspect the events before accepting it. A technical pass alone does not establish creative quality.

## Phase 6.3 detail and restoration

### Reuse an existing cut

Run from the studio PyTorch environment with NumPy, Pillow, FFprobe and FFmpeg with libx264. Start with the original hybrid project so the enhancer can read the edit before the previous resize.

```sh
python3.12 video.py enhance output/anime62 --style anime --install --compare --out output/anime63
```

The source stays intact. Open `output/anime63/review.html`, compare the original edit on the left with the result on the right in `compare.mp4`, then inspect `master.mp4` at full size. The fitted picture can have borders. Check `fidelity.content_size` in `cinema.json` for the active dimensions.

- A hybrid folder supplies `edit/master.mp4`, its timeline, and available storyboard references and style. Passing the edit folder alone skips the storyboard. Enhancement uses a neutral grade and preserves cadence. Finish-only overlays, interpolation, colour grading and mix normalization are skipped. The first audio stream is copied for AAC or encoded to AAC otherwise. Silent input stays silent.
- A single upright, square-pixel 24 fps video is treated as one shot. Use `--reference opening.png` for a matching first frame. For example, run `python3.12 video.py enhance clip.mp4 --style general --install --compare --out output/restored`. Prefer the highest quality original source. No video generation model runs during enhancement.
- The first `--install` fetches the selected Real-ESRGAN weights and optionally the Phase 6.4 detector, about 2.5 MB for anime and illustration or 4.9 MB for other styles. The release, license link, byte counts and SHA-256 digests are in [enhancement.lock.json](../generation/enhancement.lock.json). PyTorch is a prerequisite. To prepare offline runs, use `python3.12 video.py enhance --style anime --install` and repeat with `--style general`. Verified files are reused under `.cache/enhancement` or `STUDIO_ENHANCE_ROOT`. A corrupt file must be moved aside before reinstalling.
- The default device order is CUDA, MPS, CPU. Override with `--enhance-device cpu`, `mps` or `cuda`. Inference processes overlapping tiles and reduces tile size on memory errors. The enhancement device is independent of the generation backend.

### Generate and finish a new shot

```sh
python3.12 video.py hybrid --studio anime --file generation/examples/rain-walker.txt --image references/rain-walker.png --frames 49 --bits 4 --quality production --native benchmark --upscaler neural --install --compare --audio auto --max-renders 2 --wait 3600 --out output/walk63
```

On Windows use `py -3.12` and omit `--bits 4` unless a compatible 4-bit generation model is installed. Use `--native benchmark` for a short image-to-video trial at each eligible size, largest first, stopping at the first pass. For example, 16 GiB MLX can try 768×448 for up to 49 planned frames with at least 4 GiB of spare budget. A 4 GiB CUDA card keeps its role size. Plans containing imported clips skip enlargement. The trial checks model identity, dimensions, conditioning and motion. A short probe cannot guarantee a longer render will fit.

The production calibration cache accounts for the runtime, model digest, precision, base size and planned maximum frame count. Reuse still depends on live headroom. The role pin stays intact. Production assembly encodes the decoded YUV420 frames at x264 CRF 0, so reserve space for a larger intermediate. Final delivery uses CRF 14.

### Inspect the result

Restoration preserves some source texture and smooths changes in inferred detail only where adjacent frames agree. History resets at shot boundaries. A matching reference supplies limited fine texture in aligned areas. For local contour enhancement, pass a MediaPipe task with `--pose-model PATH` or repeat `--detail-box '1=.31,.04,.42,.18'` using the actual face or hand bounds on the first frame of the numbered shot. These controls sharpen visible edges. They cannot repair a malformed limb or restore hidden features.

Large colour shifts, clipping or excessive edge changes can reduce enhancement strength or revert a frame to Lanczos. Review `fidelity.shots` and `events` in `cinema.json` under the output folder (under `finish/` for hybrid). The edge measurements compare the encoded picture against a Lanczos resize at the same scale. They can also respond to noise, grading and titles. Inspect rain, outlines, moving hands, feet and frame-to-frame shimmer by eye. Exit code 2 preserves a flagged master for review. A technical pass leaves creative approval pending.

## Phase 6.4 · Face fidelity

Start with the saved project. This reads the native edit and the matching full-size opening art from its plan. It never calls a video generator. The original directory is read-only. Use a fresh destination.

```sh
python3.12 video.py enhance output/anime62 --style anime --faces required --upscaler regional --install --compare --out output/face64
```

Open `output/face64/review.html`. Each face strip shows the opening crop, source frame and encoded output at the largest measured encoding change. Also inspect the worst native frame listed in `cinema.json`. The strip is evidence for visual inspection. A technical pass still needs creative approval. Exit code 2 leaves a reviewable export when finishing checks flag a concern. If take review fails before assembly, inspect the rejected take and its review in `takes`.

### Choose the least expensive intervention

- `--upscaler regional` runs the existing 4× network on padded face crops only. It resizes the surrounding scene with Lanczos. This is useful for a quick low-memory check. Only use it for shots with faces. It flags shots with no safe region to process.
- `--upscaler neural` restores the whole frame and adds the same tracked reference refinement. Use this for the complete scene. Anime and illustration share one checkpoint. Other styles use the general model.
- `--faces auto` (default) looks for up to eight opening faces. A shot with no detection can still pass other checks. `--faces required` expects an opening face in each shot, including imported clips. Use auto for mixed scenes, or `--faces off` to skip. No faces are named or recognized by biometric identity.
- If a detector misses a profile or follows background art, repeat `--face-box '1=0.31,0.16,0.39,0.33'` for each intended face in that shot. Replace the example coordinates. Use one-based shot numbers and normalized left, top, right, bottom in the uncropped opening image (or first frame without artwork). This overrides automatic boxes for that shot.
- For a standalone 24 fps video use `--reference opening.png` for matching art. Without a reference the source opening frame becomes the baseline. Only substantially higher-resolution art contributes extra texture. If the original face is already wrong, a sharper export can still be wrong.
- `--install` permits retrieval of the style weights and, for illustration or anime, the optional [MIT-licensed anime detector](https://github.com/nagadomi/lbpcascade_animeface/tree/4433ab1ae1166ea75acfe99eb0f18709dac329a0) (247 kB). The XML retains its licence. Files are verified against the lockfile. Without this flag the workflow uses the local cache and bundled OpenCV frontal and profile detectors. The video setup already installs OpenCV. Use `--enhance-device cpu` to keep inference off a busy GPU. Windows users can replace `python3.12` with `py -3.12`.

### Prevent detail loss during a new render

```sh
python3.12 video.py hybrid --studio anime --file generation/examples/rain-walker.txt --image references/rain-walker.png --frames 49 --bits 4 --quality production --native benchmark --faces required --face-min-px 40 --upscaler neural --install --audio auto --max-renders 2 --wait 3600 --out output/walk64
```

The default minimum of 40 pixels on the shorter axis is a review heuristic. Required mode projects the reference through the renderer's actual center crop. It excludes undersized or clipped candidates inside the device's existing RAM, VRAM and timing limits. A 4 GiB GPU keeps its pinned dimensions. If no eligible size works, change the composition or use a different reference. Existing media can still be inspected at its actual resolution. Auto mode records low-resolution concerns during finishing.

Framing stays unchanged unless you request `--face-framing closer`. That creates a separate, up to 2× tighter opening crop for a single subject. It can remove feet or other important action. Use it for independent portrait shots without guides, overlays, world continuity or preconfigured regions. For repeated subjects keep a high-quality opening image for each angle and use the existing character library and world records.

Take review tracks immutable opening templates in native frames and reports sustained drift, contrast loss in eye or mouth bands, overlap and loss of tracking. Failed takes use the existing retry budget with face-specific guidance. A detected box is an estimate. Large turns, occlusion, stylized eyes and changing expressions can fool it. Small, brief changes such as blinks are allowed. Only matching high-frequency luminance is transferred from aligned art. Low confidence and motion suppress that transfer. Whole faces are never pasted onto frames. The encoded check compares corresponding face crops separately from global edge energy. No method here guarantees a correct identity, anatomy or recovery of missing features.
