# Character performance

Use Python 3.10+, Pillow, FFmpeg and FFprobe for the included 6.25-second shot. The example contains speech timing, so you can see the mouth shapes without a voice file. All commands use local files and require fresh output paths. Bloodshot is optional.

```sh
python studio.py motion preview --scene tools/character-demo/acting/acting.json --cast tools/character-demo/acting/cast.json --speaker Sol --cues tools/character-demo/acting/timing.json --count 150 --output output/acting.mp4
```

## Phase 2.6 character motion

Try the four-second **Lantern Keeper** study from the repository root with Python, NumPy, Pillow, FFmpeg and FFprobe. Choose a fresh folder. It needs no GPU, account, weights or Bloodshot.

```sh
python -m tools.character_study output/keeper
```

Watch `output/keeper/lantern-keeper.mp4` at 24 fps. The keeper lifts a hand, opens the fingers, releases a butterfly and lowers the arm. The feet stay planted while the head, shoulder, elbow, hair and scarf respond. The renderer also writes `first.png` and `sequence.json` for an optional image-to-video pass. This is an original procedural animation. The scene and cast are in `tools/character_study.py`.

### Guide the middle of a generated shot

With an existing local video environment and compatible image-to-video pin, try a dry run before inference.

```sh
python video.py sequence output/keeper/sequence.json --out output/keeper-ai --dry-run
```

Remove `--dry-run` to generate. The 97-frame example costs more memory than the 49-frame test. The guide video must match the frame count and run at 24 fps. Keep framing and aspect consistent with the opening image. Each guide is centre-cropped to the pinned resolution. Its colours, style and background can influence the result. For motion from another performer, first retarget to the intended character and render that performance.

Use an optional shot field such as `"guidance": {"video":"acting.mp4","every":8,"strength":0.55}`. Paths are relative to the plan. The interval must be a positive multiple of eight strictly inside the shot, and the weight must be above zero and at most one. Omit the video only with a locked camera to reintroduce the opening image. A moving guide defaults to an open ending. Supply an explicit end image when the last pose matters.

For the existing breeze test, substitute the actual source video path below. The preset keeps seed 46 and the original review boxes. It uses weights 1, 0.4, 0.4 and 1 at frames 0, 16, 32 and 48. Those boxes apply to that composition only.

```sh
python video.py sequence generation/breeze.guided.json --video SOURCE.mp4 --at 1.6 --bits 4 --out output/phase26 --max-renders 1 --wait 3600
```

Native MLX and Diffusers LTX accept the interior image conditions. Other adapters stop before rendering the shot. No regions are pasted from a still. Guidance and region compositing are mutually exclusive. Guided jobs skip strategy history and fingerprint the source, settings and extracted inputs for review. A changed guide gets a separate cache. Use `--review-only` to check an existing guided job again. Image guidance cannot guarantee joint positions. Check the full take, even when automatic review passes.

### Direct and check joint motion

A pose check normally limits the change in relative position. To direct a reach, add a `path` to the pair in `checks.pose`. Define both boxes in `checks.regions`. For a 49-frame shot, the following example moves the wrist right by 10% of output width and up by 8% of output height relative to the shoulder, then returns.

```json
{"part":"wrist","anchor":"shoulder","limit":0.04,"coupled":true,
 "path":[[0,0,0],[24,0.10,-0.08],[48,0,0]]}
```

Keys use zero-based frame numbers and eased interpolation. Start at zero displacement and end at the final frame. The reviewer compares both axes on every decoded frame and flags three consecutive out-of-tolerance frames as `pose_path`. It records the largest error, frame, target and measured displacement. The existing stuck-region and travel checks remain independent. Leave room for intentional travel. These are small patch trackers and can lose the subject when it turns or is obscured.

### Capture depth for Blender

Use a local MediaPipe Pose Landmarker task, MediaPipe, OpenCV and a clear constant-rate full-body recording. Use the count printed by track in the second command. The example assumes 97 frames.

```sh
python studio.py motion track take.mp4 --world --model pose.task --actor Lead --fps 24 --output tracked.json
python studio.py motion bind body.glb --scene tracked.json --actor Lead --count 97 --fps 24 --output performance.blend
```

Use the existing upright, unrigged T-pose GLB facing negative Y. The extra worldPose keys preserve hip-relative 3D landmark directions. Blender bakes pelvis yaw and parent-relative bone rotations, checks alignment and keeps destination bone lengths. Translation remains in the screen plane. Occluded or degenerate landmarks can stop capture or binding. The capture does not recover absolute depth, axial limb twist or finger articulation.

### Add constraints to a 2D scene

For the built-in puppet, actor `fingers` keys set five curls from thumb to little finger, each from 0 (open) to 1 (closed). Use `hand` or `back`. Actor `wind` drives fixed-length hair and scarf chains with values from -4 to 4. These drawing controls are separate from custom sprite artwork and Blender. Foot plants lock the first position in the interval and solve the knee again. Scene contacts check distances in stage pixels after grips and foot plants. They report violations without moving the actors. The second endpoint can also be another actor or `["props","name"]`.

```json
{
  "actors": {
    "Lead": {
      "origin": [400,436],
      "fingers": {"hand": [[0,1,1,1,1,1],[24,0,0,0.1,0.2,0.3]]},
      "wind": [[0,0],[12,1.5],[24,0.2]],
      "plants": [{"foot":"near","from":0,"to":24,"blend":4}]
    }
  },
  "contacts": [{"a":["Lead","nearFoot"],"b":["Lead","farFoot"],"min":20}]
}
```

## Direct the actor

Set a single motion or schedule gestures with inclusive frame numbers. Leave enough time for the hands to settle. The first and last frames return to rest. Overlaps fail validation. Explicit joint keys take priority, then prop grips lock the hands.

```json
{
  "actors": {
    "Sol": {
      "origin": [480, 436],
      "gestures": [[0, 40, "listen"], [48, 90, "shrug"]],
      "expressions": [[0, "focused"], [42, "surprised"], [65, "happy"]]
    }
  }
}
```

The new gestures are point, salute, shrug, guard, duck, bow, listen, celebrate, offer, think and push. The original idle, wave, reach, nod and walk stay available through motion. Expression changes blend over four frames. Choose neutral, happy, surprised, angry, worried, tired or focused. The built-in 2D character uses these to change brows, eyes and mouth.

## Use a voice recording

Copy acting.json and cast.json into a working directory and record line.wav beside them. For a different duration adjust the count and keys. Put Rhubarb Lip Sync on PATH (tested with 1.14.0).

```sh
python studio.py motion sync line.wav --output cues.json
python studio.py motion preview --scene acting.json --cast cast.json --count 150 --speaker Sol --cues cues.json --audio line.wav --output spoken.mp4
```

The phonetic recognizer estimates mouth shapes without a transcript. Review the timing by ear. Preview pads or trims audio to the shot. For a puppet take use `"speech":{"Sol":"cues.json"}` and include sound in your final mix separately. Speech overrides amplitude. Custom skins can provide whole-head variants named mouth_A through mouth_H and mouth_X, with talk, closed and head as fallbacks.

## Prepare a cutout and capture movement

Use a transparent full-body front-facing T-pose with arms apart. Template splitting needs NumPy and Pillow. Use a local MediaPipe Pose Landmarker task file for photographic segmentation or tracking. The tested Python package was mediapipe 0.10.32 with OpenCV. Install in an isolated environment with `python -m pip install Pillow numpy mediapipe==0.10.32 opencv-contrib-python` if needed.

```sh
python studio.py motion split drawing.png --actor Sol --output parts
python studio.py motion split portrait.jpg --model pose.task --actor Sol --output photo-parts
python studio.py motion track performance.mp4 --actor Sol --model pose.task --fps 24 --output tracked.json
python studio.py motion preview --scene tracked.json --cast cast.json --skins parts/skins.json --count 150 --fps 24 --output tracked.mp4
```

Replace 150 with the count printed by track. Keep cast, cues and the parts folder under the scene directory. Splitting assigns visible pixels to eight regions by distance to bones and reuses one set of limbs. Inspect each PNG before rendering. It cannot restore hidden artwork or separate overlapping clothing. Edit the parts in place as needed.

Track one person at constant frame rate with a stationary camera and visible wrists, ankles and torso. The solver projects landmarks into 2D, smooths positions, limits reach and derives elbows and knees. Occlusion can abort tracking. It does not recover finger motion or 3D rotations.

## Optional Blender and RIFE tools

```sh
python studio.py motion bind body.glb --output rig.blend
python studio.py motion inbetween first.png last.png --cpu --output middle.png
```

Bind expects an isolated static upright humanoid T-pose facing Blender -Y. Blender 4.3.2 was tested. The 18-bone template estimates joints from bounds and gives each vertex up to four weights. Check shoulders and hips in Pose Mode. Without a scene the result is a static rig. See Phase 2.3 for retargeting.

Put rife-ncnn-vulkan with its local weights on PATH. Use equal-size images. The CPU option was tested on Linux. Omit it for the native default. Review generated frames for ghosting. Model files and executables are separate downloads. Check their licenses before distribution. Stable Video Diffusion remains an experimental, unverified option.

## Phase 2.2 · Prepare artwork

```sh
python studio.py motion prepare source.png --model pose.task --classes selfie_multiclass_256x256.tflite --actor Sol --output parts
python studio.py motion prepare parts/foreground.png --joints parts/joints.json --actor Sol --output revised
```

Use local MediaPipe Pose Landmarker and optional Selfie Multiclass 256×256 weights with the packages above. The pose model supplies a body mask for opaque images. The optional six-class model replaces that mask and exports separate hair, skin, face, clothing and accessory PNGs for editing. Limb separation uses distance to detected bones. One visible body with separated limbs works best.

Check review.png and quality.json before passing parts/skins.json to preview. Both sides have distinct sprites. Reuse the same folder across shots. The fingerprint identifies the prepared pixels only. Edit joints.json using normalized x,y from the top left. With a pose model, partial overrides are allowed. Without it, provide the complete map and transparency. Eye and lip points are optional. Review face points manually on stylized characters.

For small missing areas, add --repair mask.png to the second command with white holes on black at foreground resolution. OpenCV estimates nearby colors up to 10% of the foreground. It cannot infer unseen anatomy. Inspect repaired areas and fix the PNGs manually when needed.

## Phase 2.3 · Acting and retargeting

```sh
python studio.py motion preview --scene tools/character-demo/duet.json --cast tools/character-demo/cast.json --output duet.mp4
python studio.py motion face closeup.mp4 --model face_landmarker.task --actor Sol --output face.json
python studio.py motion bind body.glb --scene tracked.json --actor Sol --count 150 --fps 24 --output performance.blend
```

Use a local MediaPipe Face Landmarker task. Face produces mouth, eyelid, smile, brow and gaze tracks for one visible face. Copy those keys into a matching body scene to combine performances at the same frame rate. The optional scene on bind transfers projected joint directions and hip motion onto the generated GLB rig. Supply a scene with unit actor scales and match the frame count. Inspect depth, feet and self-intersections manually.

See duet.json for paired gaze, expressive body offsets and near-hand curl (0 open through 1 closed) on the built-in robot. The antenna and scarf have damped secondary motion. Set cycles on walk or run to repeat the planted steps. Punch, block, clap, stretch, carry, dance and flinch are additional poses. A blends entry [first,last,from,to] eases directly between held gestures. Order blends after any scheduled gestures with no overlaps. This is planar animation without collision simulation or individual finger tracking.

## Phase 2.4 · Generate in-between frames

```sh
python studio.py motion bridge first.png middle.png last.png --factor 8 --fps 24 --output scene.mp4
python studio.py motion preview --scene tools/character-demo/duet.json --cast tools/character-demo/cast.json --count 145 --inbetweens 4 --output guided.mp4
```

Pass RGB drawings in order at identical even dimensions. Bridge recursively generates the gaps and encodes (number of keys − 1) × factor + 1 frames. It does not invent an action from a prompt. Preview solves poses from the scene and renders every Nth pose using the selected skin. Use one plus a multiple of N for the count. Preserve fast blinks and speech by using normal preview when timing matters.

Auto selects RIFE GPU when the hardware probe reports at least 2048 MiB of free NVIDIA memory, otherwise CPU. This heuristic cannot guarantee available Vulkan memory. Failed GPU jobs retry on CPU, then use OpenCV optical flow. Install opencv-contrib-python and numpy for the fallback. With no RIFE executable the fallback runs directly. Select --engine cpu, gpu or flow on bridge to require a specific backend. RIFE weights must sit in the chosen subdirectory beside the executable. Choices are rife-v4.6 (default), rife and rife-anime.

Bridge prints elapsed seconds, backend, cache hits, fallback reasons and frame change metrics. Compare --fresh runs on the same inputs. Motion metrics cannot certify identity or visual quality. Check hands, cuts and occlusions. Generated PNGs remain under .cache/motion-midpoints until removed. This local cache has no eviction policy.

The optional motion animate command takes a local Stable Video Diffusion directory. --draft reduces inference to 512×320 and 12 steps. --int8 requests PyTorch CPU dynamic quantization on U-Net linear layers after loading the full model. It can still exceed available RAM. Neither option was exercised with real SVD weights. No hosted fallback is used.

## Phase 2.5.1 · Review motion before accepting a shot

Start with a short constant-frame-rate shot, even dimensions, square pixels, aligned audio and video, Pillow, NumPy, FFmpeg and FFprobe. Add RIFE v4.6 or OpenCV as described above. Use new output filenames.

```sh
python studio.py motion smooth input.mp4 --style anime --output candidate.mp4 > review.json
python studio.py motion compare input.mp4 candidate.mp4 --output comparison.mp4
python studio.py motion bridge a.png b.png c.png --source-fps 12 --fps 24 --output keys.mp4
```

Compare places the source on the left and candidate on the right. Use matching heights and durations. The comparison is silent. Smooth retains the first audio track, padding or trimming to the video when interpolating. It checks decoded frame count and exact rational duration. Variable timestamps, irregular final exposures and offset audio need conforming first. Use --fresh to bypass cached midpoints.

* **Auto timing** doubles the source rate until at least 24000/1001 fps, up to 16×. A 12 fps shot becomes 24 fps, 15 becomes 30 and 16 becomes 32. Higher native rates are remuxed. Explicit --fps accepts native rate and 2×, 4×, 8× or 16× multiples up to 240 fps.
* **Timed drawings** use --source-fps when each drawing represents an exposure of equal duration. This retains the final exposure. For example 24 images at 4 fps give six seconds and 192 frames at 32 fps. Without --source-fps, bridge keeps the old endpoint convention. Timed checks apply to smooth and timed bridge. The legacy interpolate command, ordinary preview and final conform are unchanged.
* **Natural** protects likely cuts, holds and one-frame flashes. **Anime** also preserves small changes, the release of a held drawing and locally abrupt changes surrounded by stable pixels. Prefer the original full-rate footage when available.
* **Review** shows zero-based frame numbers for each timeline. Cuts and holds mark the incoming frame. Freezes mark runs of at least half a second of little change. Judder marks uneven neighboring pixel changes. Flicker marks short reversals. These are heuristics on reduced images. Flags may reflect intended timing. The after list examines generated images before compression.
* **Rejected** maps source interval starts to risks including stuck frames, brightness spikes, double exposures, lost edges or unusually large changes. Rejection replaces the interval with its original held drawing. Local holds count affected pixels per source interval. Inspect occlusions and text manually. Interpolation cannot repair missing poses or guarantee artifact-free results.

Scratch space grows with decoded frames and the full output image sequence. Process one shot at a time. Cache entries persist under .cache/motion-midpoints.

## Inspect a render before approval

Run `python studio.py motion review` with FFmpeg, FFprobe, NumPy and OpenCV
(`opencv-python-headless` also works). Use local, even-sized constant-rate clips
with aligned audio starts, as for smooth. The command creates a **new** directory
with a self-contained `index.html` and machine-readable `report.json`. It never
modifies footage or records production approval.

```sh
python studio.py motion review take.mp4 --style anime --cut 72 --output reviews/take1
python studio.py motion review take.mp4 --reference look.mp4 --style commercial --output reviews/style
python studio.py motion review restored.mp4 --reference original.mp4 --aligned --output reviews/match
```

* Supply each new shot's first zero-based frame with a repeated `--cut`, in order.
  Without cuts the entire clip is one shot. A cut resets pose, appearance and lighting history.
* A style reference can be unrelated footage. Compare median luma, contrast,
  saturation, clipping, edge density and edge concentration near the border.
  The signed difference is candidate minus reference. A difference is not a failure.
* Use `--aligned` only for the same framing, edit, FPS and frame count.
  The strongest local RGB difference on a 16 by 9 grid is checked per frame.
  Inspect the peak and previous frame for a held drawing, changed prop or timing shift.
  Grid coordinates start at zero in JSON and one in the viewer.
* Profiles are `anime`, `natural`, `commercial` and `documentary`. They adjust
  brightness jump, clipping and region thresholds plus the optional model prompt.
  Defaults are uncalibrated heuristics. Analysis uses at most 512 pixels per side.
  No warning does not establish quality. Check the full-resolution motion too.

For a locked portrait try `--face .35 .1 .3 .35 --background 0 0 .2 1`.
These fixed rectangles use normalized left, top, width and height. The face colour
histogram is compared with the shot opening. Pixel change uses the corresponding
aligned reference if present, otherwise the previous frame. Reframing, expressions,
occlusions and intentional grading can trigger these checks. They cannot verify identity.

For one performer, `--pose-model /path/to/pose_landmarker.task` uses the optional
MediaPipe installation from track. Check pose coverage before interpreting changes in
visible projected limb lengths relative to the torso. Perspective and tracking errors
can mimic anatomical defects. Missing detections are not evidence of correct anatomy.

With an installed local Ollama vision model, set `STUDIO_VISION_MODEL`, then add
`--vision --intent "She reaches for the cup"`. The first, middle and last images
and up to two warning peaks per shot go to the loopback reviewer, paired with
aligned references when supplied. A style-only reference is measured separately.
Read the model's evidence alongside the warnings. Null vision or pose fields mean
that assessment was not run. Reports include frame samples and should stay private
for sensitive material. Regeneration and final-cut decisions remain separate.

### Optional subject and model checks

For a separate Solutions environment install `mediapipe==0.10.21` (includes
OpenCV contrib) and use `--subjects`. This uses bundled short-range face,
single-body and hand models. Add `--locked-camera` for possible toe sliding.
The JSON includes face boxes, headroom, horizontal offset, approximate shot
size and coverage. Low foreground colour separation is a cue for inspection.
Look-room uses nose position. Face, hair and wardrobe patches use relative
texture and colour. Track IDs are greedy local associations with limited
cross-cut matching, not verified identities. Occlusion, crowds, pose changes
and stylized drawings can break tracking. A new label may mean a lost track.
Body angles skip low visibility points and multiple detected faces.
Finger stretch and foot sliding are projected geometry hints. Neither contact,
missing digits nor physical correctness can be inferred reliably from them.

With `--vision` and no explicit model (or `STUDIO_VISION_MODEL=auto`), query
the local Ollama inventory. Try up to three small installed vision models,
filtering by estimated host memory and skipping remote entries. Explicit model
selection pins one trusted local model. Use a local-only Ollama configuration.
Review checks structured defect frame IDs and confidence ranges. Confidence
is model-reported, not calibrated. Invalid responses trigger another candidate.
When none succeeds the result is uncertain. Always inspect the samples.

## Phase 2.7 · Local prompt and image generation

The optional `ltx` route runs a standard Diffusers LTX-Video 0.9.x
bundle using [LTXConditionPipeline](https://huggingface.co/docs/diffusers/v0.36.0/en/api/pipelines/ltx_video).
Use a fresh Python 3.12 environment with FFmpeg and FFprobe. Install
PyTorch for the intended hardware. The small CPU integration test used
torch 2.8.0+cpu and these packages.

```sh
python -m pip install diffusers==0.36.0 transformers==4.57.3 accelerate==1.16.0 sentencepiece protobuf pillow 'numpy<2'
mkdir -p .cache/ltx
export STUDIO_LTX_ROOT="$PWD/.cache/ltx"
python studio.py motion models
```

On PowerShell set `$env:STUDIO_LTX_ROOT` to the absolute model directory.
Use a trusted root outside production projects. Each direct child holds a
complete local Diffusers snapshot with a nonempty LICENSE, model_index.json,
T5EncoderModel, T5TokenizerFast, FlowMatchEulerDiscreteScheduler,
AutoencoderKLLTXVideo and LTXVideoTransformer3DModel components.
Only use safetensors, with no symlinks or Python files. Standalone checkpoints,
LTX-2 and custom classes are unsupported. Keep weights outside Git.

To fetch a compatible snapshot explicitly, review its origin, storage and
licence first. Set MODEL_REPO to owner/name and MODEL_REVISION to the full
40-character commit. This installer needs network access and may require
existing Hub authorization. It does not accept terms or verify usage rights.

```sh
python studio.py motion install-ltx lantern "$MODEL_REPO" --revision "$MODEL_REVISION" --license-file LICENSE
python studio.py motion models
python studio.py engines --verify --only ltx
```

The explicit engine check loads the smallest detected bundle for a tiny
three-step render. Ordinary discovery never loads weights. For an offline
integration check without pretrained weights use
`STUDIO_TEST_LTX=1 python -m unittest tests.engines.test_local_video_ai`.
The test constructs random weights and checks pipeline execution only.
It does not demonstrate visual quality, prompt fidelity or production memory fit.

### Generate a candidate

Save the following as job.json. Set model to an installed folder name.
Use `python studio.py motion generate job.json --output output/lantern`
with a fresh destination. Inspect generated.mp4 and generation.json.

```json
{
  "size": [512, 288],
  "fps": "24",
  "frames": 49,
  "take": {
    "route": "ltx",
    "need": "motion",
    "model": "lantern",
    "prompt": "Locked camera. A blue paper lantern swings gently from a brass hook in a still courtyard. Its shadow travels across the plaster wall.",
    "negative": "jump cut, text, flicker",
    "seed": 14,
    "steps": 30,
    "chunk": 49,
    "device": "auto"
  }
}
```

* For image guidance add `"first": "start.png"` or `"last": "end.png"` or both.
  Stills are center-fitted and act as soft guidance. End conditioning needs
  8k+1 total frames. A shared reference can drift across shots.
* Alternatively set `"guide": "blocking.mp4"` for a single 8k+1 chunk of
  matched-rate, matched-length RGB video guidance at strength 0.55.
  Use matching aspect ratios. This is not dedicated skeleton control.
* Use dimensions divisible by 32. The studio preserves the specified timeline.
  Longer clips condition the next chunk on the last generated frame. One
  overlap is removed and extra final frames are trimmed. Inspect joins.
* Auto selects CUDA, then MPS, then CPU. CUDA uses CPU offload. An allocation
  error triggers one retry with smaller chunks where possible and sequential
  CUDA offload. A host memory estimate can reject an oversized model before
  loading. It cannot prevent an OS kill. Optional `"int8": true` quantizes
  CPU T5 linear layers after loading. The transformer and VAE remain unquantized.
  Fit on a 16 GB Mac or 4 GB GPU has not been established.
* For production copy the take into a shot, using project-relative paths.
  Plan FPS, frame count and delivery size take precedence. Add separate
  seeds or smaller models as prepared auto candidates with appropriate resource
  minima. The visual_review policy compares these and can reject all of them.
  Production receipts include model and condition fingerprints. Hashing large
  bundles adds disk reads. Approved current takes can be reused. The standalone
  command produces a candidate only and never grants editorial approval.
