# Local 3D and video production

Use this optional pack for reconstruction, asset creation, rigging, motion, narration and first-pass editing. The folder manifest in [video-sources.json](../tools/video-sources.json) records the upstream commits. Source checkouts, applications, model weights, voice files, renders and third-party skills live under `.cache/video-tools/`. The project manifest belongs in `projects/<id>/project.json`.

## Install on this computer or another workstation

For an agent setting up a new laptop, run `python tools/video_local.py status`, then `python tools/video_local.py bootstrap` when this pack is requested. Bootstrap runs setup, downloads a verified Poly Haven studio HDRI, renders the Blender proof and provisions the compatible model environments. Weights are fetched on first inference. The following individual steps allow partial installs and retries.

From the checkout, use Python 3.11, Git, Node 22.12+ and npm. Run the platform-specific core setup in [SETUP.md](SETUP.md) for FFmpeg. Setup prefers the project portable Blender or PATH and downloads a checksum-pinned Blender 4.5.15 build if missing on a supported platform. This laptop already has Blender 4.5 LTS there. The setup command installs project-local packages, downloads a Piper voice, builds Astra and installs the MCP add-on into a dedicated Blender profile.

```sh
python tools/video_local.py status
python tools/video_local.py setup
python tools/video_local.py provision
python tools/video_local.py polyhaven studio_small_09 1k
python tools/video_local.py proof
python tools/video_local.py verify
```

`setup` subscribes this checkout to local routing. `disable` and `enable` toggle routing while retaining the installations. New director briefs include the local handoff while enabled. Use `skills` to list the private upstream instructions. Read the relevant skill in place. Keep the Lite skill and its engine in the private checkout according to its upstream licence.

`provision` installs isolated MapAnything and Hunyuan environments. Initial inference downloads the chosen weights. Allow roughly 4.9 GB for the Apache MapAnything weights and 3.8 GB for Hunyuan mini, plus environments and caches. With at least 6 GiB NVIDIA VRAM the provisioner selects CUDA wheels. Override `RUSHES_TORCH_INDEX` with the PyTorch index compatible with the installed driver when required. Inference probes PyTorch before choosing CUDA. Model selection also supports an explicit device or variant.

| Machine detected | Agent action |
|---|---|
| CPU or under 4 GiB NVIDIA VRAM | Use Astra, procedural Three.js or Blender for hero assets and animation. Use MapAnything CPU with two overlapping views for a reconstruction proof. Run one model at a time. Treat Hunyuan mini CPU as an explicit experiment. |
| NVIDIA 4 to under 6 GiB | Run `models shape-cuda` for Mini in its own environment. Use FP16 and stage offloading. Start at 96 with 6 steps and use 192 with 24 steps after the preview passes. Leave the CPU environment available for other tools. |
| 6 GiB+ NVIDIA VRAM | Provision CUDA. Try a transparent cutout with Hunyuan full shape, or select mini FP16 for faster iteration. Test a GLB before promising a shot. Use Blender materials and lighting for the finish. |
| Linux, 8 GiB+ NVIDIA VRAM | The provisioner also attempts UniRig with Python 3.11 and the CUDA 12.1 compiler toolkit. It installs a separate torch 2.4.1/cu121 environment, sparse convolution and graph extensions, then tests their imports. Driver, compiler and extension compatibility still govern installation. The standalone retry is `models rig`. |
| 16 GiB+ NVIDIA VRAM | Full Hunyuan shape plus upstream texture generation becomes a candidate. Use the pinned checkout's texture installation instructions for the native rasterizer and differentiable renderer. The included shape command exports geometry. Texture compilation and an actual texture bake need verification on the destination machine. |

FP16 halves the bytes per floating-point weight relative to FP32. Activations and intermediate meshes still need memory. A model's disk size alone does not predict whether it will finish. The upstream hardware references are [Hunyuan3D-2](https://github.com/Tencent-Hunyuan/Hunyuan3D-2) and [UniRig](https://github.com/VAST-AI-Research/UniRig).

## Hunyuan Mini on 4 GiB NVIDIA laptops

After setup, install the optional CUDA runtime once. Run these commands from the repository root. Supply an RGBA PNG with an isolated subject. Use the included example for the first test.

```sh
python tools/video_local.py models shape-cuda
python tools/video_local.py shape .cache/video-tools/Hunyuan3D-2/assets/example_images/1128.png output/preview.glb --variant mini --steps 6 --size 96
python tools/video_local.py shape .cache/video-tools/Hunyuan3D-2/assets/example_images/1128.png output/prop.glb --variant mini --steps 24 --size 192
```

The launcher probes CUDA in the separate environment and defaults to Mini FP16 with CPU offload below 6 GiB. Only the active encoder, denoiser or decoder is on the GPU. Keep other memory-heavy workloads closed. On this RTX 3050 Laptop the two settings took 25.5 and 38.4 seconds respectively from pipeline setup through export, excluding Python imports. Both peaked at 2,248 MiB allocated and 2,358 MiB reserved by PyTorch with torch 2.14.1+cu126 and torchvision 0.29.1+cu126. The 192 export had 40,804 faces and reopened in Blender. These tests cover geometry only. Review scale, silhouette, materials and topology for each new shot.

## Select the route by deliverable

| Production need | Entry and output |
|---|---|
| Capture a real location | `map path/to/overlapping-photos project/scene.ply` uses MapAnything to export a coloured point cloud. Use photographs of a static scene. Inspect alignment and scale in Blender before basing camera movement on the reconstruction. |
| Make a flat prop from artwork | `relief cutout.png project/sign.glb --size 64 --depth 0.12` creates a closed extrusion from an alpha mask, preserving pixel colours. Use for logos, standees and signs. This runs in the shape environment without loading neural weights. |
| Create an object from a cutout | `shape object.png project/prop.glb --variant mini --steps 24`. Supply transparency. Inspect the silhouette, underside, normals and topology before rigging. `--device cpu --precision fp16` explicitly tries the small CPU route. |
| Build a shot from a sentence | `astra` opens the local Vite server on port 5184. For agent briefs, use `node tools/studio.mjs brief "scene idea"` in the Astra checkout. Use its studies to choose scale, lighting and camera. |
| Animate or rig a mesh | Use Forma for existing Forma-native assets. Use Blender for armatures, weights, deformation and animated GLB interchange. Use `rig skeleton --input prop.glb --output bones.fbx`, then `rig skin --input bones.fbx --output skinned.fbx`, then `rig merge --source skinned.fbx --target prop.glb --output final.glb` on a provisioned UniRig workstation. Use fresh output names and paths without spaces. Check bending, contacts and rest pose. |
| Direct Blender from an agent | Open interactive Blender with `python tools/video_local.py blender`. Configure a project-scoped stdio MCP entry with command set to the absolute Python executable and arguments set to the absolute path of `tools/video_local.py`, then `mcp`. The bridge connects to localhost:9876. Keep the bridge private since it can execute Blender Python. The headless proof uses Blender's scripting interface. |
| Light or dress the set | `polyhaven studio_small_09 1k` downloads and checksum-verifies an HDRI and writes a source sidecar. The Blender MCP integration also supports browsing Poly Haven assets. For materials and models, retain asset IDs and source URLs in the project register. [Poly Haven API](https://polyhaven.com/our-api) |
| Render a procedural loop | `lite --stills=0 --n=1 --size=320x180 examples/lanterns` makes a proof from the private Lite engine. Use `--video` for a sequence and supply the absolute shot folder for original work. |
| Design a coded surface or shot | `cpp-frame 36 output/enamel.ppm` builds and renders the CPU example. `cpp --help` opens the C++ styles catalogue commands. Read the code-to-video skill, select a style, then compile its source with a C++20 compiler. The wet-enamel example supports CPU rendering on this machine with Visual Studio. |
| Composite motion graphics | `remotion` passes arguments to the existing project-pinned Remotion CLI in the motion template. Use the official upstream skills from the private skills checkout. [Existing renderer setup](MOTION_TOOLS.md) |
| Narrate and tighten an edit | `piper -f output/line.wav -- "Spoken line"` uses local Lessac ONNX. Create the output folder first. `edit input.mp4 --no-open -o output/rough.mp4` uses Auto-Editor. Listen to names, emphasis and pauses, and retain the original take. |
| Use Agnes | `agnes` serves the installed local application at http://127.0.0.1:8787. Its agent skill is in the separate Agnes skills checkout. Generating clips sends inputs to the configured provider and requires credentials. Keep provider selection, key and budget explicit. |

Every action above uses the prefix `python tools/video_local.py`. The C++ and Lite upstream tools resolve relative paths from their own directories. Prefer absolute paths for a real project. Register the chosen mesh, rights, working scene, rendered cut and review notes with that project.

## Acceptance proof

`proof` builds an original articulated desk lamp, assigns vertices to its two-bone armature, keyframes a nod, exports animated GLB, saves its editable Blender scene and renders a two-second MP4. Artifacts are in `.cache/video-tools/proof/`. Use `ffprobe` to inspect timing and inspect the GLB's skins and animation channels before using a new workstation for production. The proof is a rigid articulated prop. Organic character deformation requires its own test.

## Verification on the 4 GiB Windows laptop

- Blender read a ten-object scene through the local MCP socket and the stdio client enumerated 14 tools. The sample armature rendered 24 frames at 12 fps. MapAnything reconstructed 65,957 coloured vertices from two camera views. The transparent cutout fallback produced a closed 6,312-triangle mesh.
- Astra built locally, Lite rendered an example still, the C++ renderer produced a PPM and Remotion rendered the StudioInsert frame. Piper synthesized local speech and Auto-Editor wrote a second WAV. Agnes served its application schema locally. Generation through a provider was outside this check.
- UniRig inference awaits a suitable Linux/CUDA host. The 4 GiB route uses Blender armatures. Full shape and texture generation require separate export checks. Keep original voice model cards, check the Hunyuan model terms for the production territory, and review Remotion's licence for the entity rendering the work.
