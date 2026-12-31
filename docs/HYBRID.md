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
- For AI runs, use the existing local video setup and compatible installed bundles. `video.py models` lists local bundles and `video.py catalog --role image-to-video` shows device recommendations. The hybrid command never provisions model weights. It delegates execution to the sequence runtime, which reuses validated per-role pins or benchmarks installed candidates. The first image-to-video benchmark is separate from the cinematic benchmark. The measured pin determines actual resolution. Hardware ranking uses total capacity. Use `--wait 3600` for live video memory pressure.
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
- `--native auto` can try a larger inference size for short generations when memory allows. For example, a 16 GiB MLX device may try 640×384 with 3 GiB of additional headroom. A 4 GiB CUDA device retains its measured size. The benchmark stays unchanged. Use `--native pinned` if the larger render runs out of memory.
- For optional tiled restoration, put a working realesrgan-ncnn-vulkan with its realesrgan-x4plus weights on PATH or set STUDIO_REALESRGAN to the executable. Automatic mode uses Lanczos when the executable is absent. Use `--upscaler lanczos` to bypass a broken installation or `--upscaler realesrgan` to require it.
- `--cadence auto` looks for regular two- or three-frame holds and attempts FFmpeg motion interpolation separately within each shot. Check hands, feet and occlusions for ghosting. Set `--cadence preserve` for deliberate holds or if interpolation introduces artifacts.
- For a side view with a left or right tracking walk and an opening image, optionally pass `--walk-box '1=.18,.02,.54,.94'`. Use your actual full-body bounds as fractions of image width and height in left, top, right, bottom order. This experimental guide uses a simple leg rig at low strength. It needs at least 17 frames and a compatible conditioning backend. A separate guide takes precedence over automatic pose guidance. Omit manual bounds when using a separate guide.
- Optional heel tracking needs MediaPipe in the active Python environment and a local Pose Landmarker task via `--pose-model PATH` or STUDIO_POSE_MODEL. A usable opening pose can also supply bounds. Stylized characters and occlusions can defeat detection. Check the feet manually when tracking is unverified.

### Sound and review

Production defaults to `--audio auto`. Scene words can add local rain, wind, shore, train and footstep effects to the available source sound. Review `auto-audio.json` for planned cues. Footsteps follow estimated beats unless the optional pose analysis finds a matching set of separated contacts. See `footstep_timing` for the actual method and zero-based frames per shot. For exact timing, edit a copy of the planned score and supply it with `--audio PATH`. Existing dialogue and local voice scores also work. Automatic sound adds no speech or music. Use `--audio source` to skip additional effects.

The production mix targets −21 dBFS RMS with peak headroom and a gain limit. It checks the final encoded audio for silence, quiet shots, peaks and timeline mismatch. Timing checks cannot prove that a footfall or a spoken word matches the picture.

Read `hybrid.json` and watch `finish/review.html`. A static background during a requested lateral tracking walk can trigger a generated take retry within `--max-renders`. Imported clips are never regenerated. Exit code 2 requests review. If the final encode was flagged, the master remains available. Inspect the events before accepting it. A technical pass alone does not establish creative quality.
