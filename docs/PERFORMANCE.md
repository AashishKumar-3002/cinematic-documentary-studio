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

Bind expects an isolated static upright humanoid T-pose facing Blender -Y. Blender 4.3.2 was tested. The 18-bone template estimates joints from bounds and gives each vertex up to four weights. Check shoulders and hips in Pose Mode. This produces an editable rig only. It does not retarget the captured motion onto the GLB.

Put rife-ncnn-vulkan with its local weights on PATH. Use equal-size images. The CPU option was tested on Linux. Omit it for the native default. Review generated frames for ghosting. Model files and executables are separate downloads. Check their licenses before distribution. Stable Video Diffusion remains an experimental, unverified option.
