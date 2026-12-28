# Character performance

Use Python 3.10+, Pillow, FFmpeg and FFprobe for the included 6.25-second shot. The example contains speech timing, so you can see the mouth shapes without a voice file. All commands use local files and require fresh output paths. Bloodshot is optional.

```sh
python studio.py motion preview --scene tools/character-demo/acting/acting.json --cast tools/character-demo/acting/cast.json --speaker Sol --cues tools/character-demo/acting/timing.json --count 150 --output output/acting.mp4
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
