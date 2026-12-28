# Character motion

Run these commands from the studio root. Output paths must be fresh. The bundled six-second example shows Sol passing a lantern to Pip, who raises it as Sol waves. It has a locked camera and no sound.

```sh
python studio.py motion check
python studio.py motion preview --output output/lantern.mp4
python studio.py motion bake --output output/lantern.blend
python studio.py engines --verify --only puppet --only rig3d
```

Check and preview need no model weights. Preview uses Pillow and FFmpeg with FFprobe. Bake builds an editable Blender scene with segmented rigid pieces, an armature per character and keyed bone transforms. It checks solved joint positions against evaluated bones on every frame. Baking requires Blender. The 3D result is a blocking rig driven by planar poses. Arbitrary mesh skinning remains a separate [UniRig workflow](LOCAL_VIDEO.md).

## Use a shot in production

Copy [cast.json](../tools/character-demo/cast.json) and [pass.json](../tools/character-demo/pass.json) into the project's assets folder. Set a 144-frame shot at 24 fps with cue near local frame 54. Use the following take. Use rig3d instead of puppet for a Blender render. Keep the existing production, review and audio gates.

```json
{
  "route": "puppet",
  "need": "performance",
  "cast": "assets/cast.json",
  "src": "assets/pass.json"
}
```

To choose automatically, put complete alternatives in an [auto take](PHASE1.md). The routes share staging and timing. Their appearance differs. Only use both as alternatives when both styles meet the brief. The cast, choreography, artwork and voice stems are fingerprinted. Editing them invalidates dependent reviews.

## Choreography

- The design space is 960 by 540 with positive Y downward. Origin is the center between the ankle targets. Pose keys use local zero-based frame numbers. Preview uses 16:9. Other 2D outputs fit the entire stage with padding.
- Cast IDs are reusable. Give each a scale and six-digit hex shell, shade and light colors. The actor's face is 1 for right or -1 for left. Hand and head offsets are mirrored and scaled for the actor. The near hand is named hand and the far hand is back.
- Available motion presets are idle, walk, nod, wave and reach. One walk covers a full stride. Keyed channels override presets. Pair keys are [frame,x,y] for shift, head, eyes, hand and back. Hand keys are relative to the shoulder. Single-value keys are [frame,value] for mouth and brow. Blink lists frame numbers. The solver interpolates target positions and calculates elbows and knees using fixed bone lengths. It rejects unreachable targets.
- Each prop uses a world-space path. Grips specify actor, optional hand, inclusive from and to frame, world-space offset, and optional blend in frames. Blend controls approach and release. Overlap two actors' grips during a transfer. Unsupported movement fails unless the prop explicitly has free set to true. These checks cover grip targets and reach. They cannot detect every visual collision.
- For 2D, supply optional voices as a map of actor IDs to isolated 16-bit PCM WAV files starting at shot frame zero. Amplitude drives mouth opening. This is approximate, without phoneme recognition. Include the actual dialogue in the project mix separately.
- For a custom pose test use `motion check --scene path/to/scene.json --cast path/to/cast.json --count 72 --fps 24`. The same arguments work on preview and bake. Keep the preview cast in the scene folder.

## Replace the 2D design

Add these optional fields inside a puppet take. Draw the front of the character facing right. Limb art points down, centered and cropped to each segment. Use transparent PNGs with a little overlap at the joints. The solver binds the supplied parts automatically. A single illustration must be separated into parts first.

```json
{
  "background": "assets/plate.png",
  "objects": {"cell": "assets/lantern.png"},
  "skins": {
    "Sol": {
      "head": "assets/head.png", "torso": "assets/coat.png",
      "arm": "assets/upper.png", "forearm": "assets/lower.png",
      "hand": "assets/glove.png", "thigh": "assets/thigh.png",
      "shin": "assets/shin.png", "foot": "assets/boot.png"
    }
  }
}
```

Optional closed and talk head variants respond to blink and mouth opening. The default 2D character includes a trailing antenna and neck wrap. Custom skins, facial tracks and backgrounds are specific to the puppet renderer.

## Prepare additional inputs

```sh
python studio.py motion capture hand.mp4 --shoulder 320 240 --scale 2 --fps 24 --output hand.json
python studio.py motion interpolate clip.mp4 --fps 48 --output smooth.mp4
python studio.py motion inbetween start.png end.png --output middle.png
python studio.py motion animate still.png --model /path/to/local-svd --output generated.mp4
```

Capture follows one bright green wrist marker against a non-green background using a fixed camera. Specify the stationary shoulder in video pixels and the number of source pixels per rig unit. Use --face -1 for a left-facing reference. Copy the resulting hand track into an actor. This is single-marker capture, not full body tracking.

Interpolate uses FFmpeg motion compensation on existing movement. Inbetween requires a locally installed rife-ncnn-vulkan executable and its models. It predicts one midpoint between compatible drawings. Inspect fast changes and occlusion manually.

Animate is optional. It requires a compatible local Stable Video Diffusion directory, safetensors, torch, diffusers, transformers, accelerate and Pillow. It center-crops to 1024 by 576 and requests 14 frames at 7 fps. Use a separate environment, check the weights' license and available memory first, and expect device-specific limitations. No model is downloaded. These helpers produce material for the existing clip or frames routes. A generated clip still requires shot review.
