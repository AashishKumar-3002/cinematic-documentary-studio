# Finishing director

Finishing is a distinct, non-destructive post-production step. It consumes
an existing **video**, not a text prompt. It never regenerates the source or
replaces native audio. Existing `video.py enhance` commands and legacy
production recipes remain compatible.

## What is selected and why

| Route | Scope | Status |
| --- | --- | --- |
| Lanczos | Conventional resize to delivery canvas | Built-in; cannot recover missing detail |
| Real-ESRGAN | Tiled per-frame restoration, including the existing anime checkpoint | Reuse existing verified weights and Torch runtime; actual performance depends on the device |
| Real-ESRGAN ncnn | Portable Vulkan tiled frame restoration | Owner-provisioned executable and model directory |
| SeedVR2 3B Q4 | Temporal video restoration | Reviewed standalone CLI provisioning recipe; benchmark pending on each device |
| SeedVR2 7B, FlashVSR, RealBasicVSR | Temporal video restoration | Register a compatible, locally installed ComfyUI API workflow, CLI or worker and qualify it |
| RIFE ncnn (v4 with arbitrary timestep support) | Full-video motion interpolation | Owner-provisioned executable and compatible model |
| FFmpeg optical flow | CPU motion compensation | Built-in when filter available; may create occlusion artifacts |
| Preserve | Keep original drawing/motion cadence | Built-in; repeating frames does not increase motion detail |

Candidate order is not a universal quality ranking. A configured workflow
only means its declared files are present. Explicit technical benchmark
pins bind hardware, model/runtime file hashes, style, source/target geometry,
FPS and window/overlap. Requalify when changing a workflow, runtime dependencies
or model. Heavy workflows are eligible automatically only with a matching
pin. A real creative review is still required. No model is automatically
downloaded by finishing jobs.

```mermaid
flowchart TD
    A[Existing selected video take] --> B[Probe source timing and detect shot cuts]
    B --> C[Resource mode and explicit provider preferences]
    C --> D[Choose qualified spatial restoration or safe resize]
    D --> E[Choose cadence preservation or motion interpolation]
    E --> F[Process overlapping windows inside each shot]
    F --> G[Check structure, faces, flicker and timing]
    G -->|Rejected provider| C
    G -->|Verified| H[Encode delivery canvas and copy original audio]
    H --> I[Master and receipt, creative review]
```

## Provision exactly one model (owner only)

```sh
python video.py finish setup --auto --style cinematic --dry-run
python video.py finish setup --auto --style cinematic --reviewed-licenses \
  --video output/validation/last-departure-1798741808/master.mp4 \
  --resolution 1080p --window-frames 8 --overlap 2 \
  --out output/validation/finish-seed-q4
```

Automatic setup considers total hardware capacity, not temporary free memory.
On 16 GiB Apple Silicon it now prefers small tiled Real-ESRGAN: the M4
720p-to-1080p probe exhausted memory at 256-pixel SeedVR2 decode tiles,
then produced footage that failed the quality gate at 128-pixel tiles.
SeedVR2 3B Q4 remains explicitly selectable or available in quality mode
on eligible 16 GiB class Apple Silicon; auto prefers it at 24 GiB or more
or eligible CUDA (at least 12 GiB VRAM and 16 GiB class host RAM).
These are conservative setup preferences, not verified GPU capability
or visual-quality guarantees. `--resource-mode low` excludes heavy
models; balanced prefers the lighter route; `--provider seedvr2-3b` or
`--provider realesrgan` selects explicitly. Auto installs one model, never
downloads successive alternatives on a failed qualification. With no
`--video`, setup only installs; with footage, it runs a strict benchmark,
compares the result and pins only if the technical scope qualifies.
Use a fresh output directory and an uncut shot long enough to exercise
the full window plus overlap. Human visual review is still required.

SeedVR2 uses a pinned upstream standalone CLI, no ComfyUI server. The
revision and SHA-256/byte lengths of both model files are locked in
`generation/finishing.setup.json`: 2.497 GB of weights plus a platform-specific
isolated Torch environment. Disk estimates include runtime and temporary
headroom. Model files are under `RUSHES_FINISH_CACHE` (default
`~/.studio/finishing`); existing Real-ESRGAN weights retain their original
cache location. The installation verifies hashes, keeps successfully
downloaded files, and never replaces a corrupt existing file silently.
No agent can initiate setup and normal rendering does not provision models.
The isolated runtime captures its installed package versions; this is not
a fully transitive dependency lock. Upstream source and model content
are independently pinned. A genuine GPU run is needed to establish actual
memory, speed and reconstruction quality.

If a standalone CLI fails, the director retains its complete stdout/stderr
under the run's `diagnostics/attempt-*/window-*/*.cli.log`, along with the
failing core/context frame indices and exit/timeout error in
`finish.json` (`attempts`). For structural or face quality rejection, the
report records the exact metrics, exceeded limits and zero-based frame.
It retains original-size source/restored PNGs of that frame and a silent
side-by-side comparison of the rejected context window (source left,
restoration right) under the same diagnostic path. This evidence is not
a master and cannot qualify a failed run. Remaining scratch frame/video
files are removed. The final error line is preserved in the bounded JSON summary; full log files
are local diagnostics, not a published render. The command reports the last
failed attempt without making you repeat setup. Use `finish render --strict
--upscaler NAME --interpolator preserve` on a short, representative clip to
reproduce the failure offline; do not attempt a qualification pin on an
undersized smoke test.

Other providers have no reviewed automatic download recipe yet. Existing
owner-approved native RIFE/Real-ESRGAN ncnn binaries can be registered
without editing environment variables each time:

```sh
python video.py finish setup --task interpolate --provider rife \
  --runtime-path /absolute/path/to/rife-ncnn-vulkan \
  --model-path /absolute/path/to/rife-v4.6 --reviewed-licenses \
  --video path/to/source.mp4 --fps 48 --resolution source \
  --out output/validation/rife-qualified
```

On Windows supply the actual .exe and model directory. For RIFE choose a
compatible v4 build supporting arbitrary timestep interpolation. No release
binary is downloaded by this command. Existing registered ComfyUI/worker
providers can be qualified with the same `setup --provider NAME` command.
A trusted standalone command-line tool can also be registered as
`runtime: cli` using the worker's fields plus `cwd`, a list of `argv`
templates and optional `env`. Supported placeholders: `{input}`, `{output}`,
`{width}`, `{height}`, `{short_edge}`, `{long_edge}`, `{fps}`, `{frames}`.
The owner defines the command, never the agent. The generic executor
verifies frame count, rate and target geometry; only small rounding
differences may be conformed. This is the same adapter for future
standalone restoration or interpolation tools.

## Test locally, without another generation

From the backend environment in the repo, use a new output directory per command.

```sh
python video.py finish catalog --style cinematic
python video.py finish render output/validation/last-departure-1798741808/master.mp4 \
  --resolution 1080p --fps 24 --style cinematic --resource-mode low \
  --compare --out output/validation/finish-baseline
```

This is the safe baseline on both Apple Silicon and Windows; it uses installed
providers only. If no restorer is installed it reports conventional resize,
not AI restoration. The output is `master.mp4`, evidence is `finish.json`,
and optional `compare.mp4` is a silent side-by-side comparison. Existing
sound remains in the master; all compatible audio streams are copied and
their packet hashes checked. Unsupported MP4 audio is converted to AAC and
explicitly reported. Source duration is retained to one output frame.

If your backend environment lacks the latest requirements, install
`requirements/backend.txt`. For local Real-ESRGAN, the already existing
owner setup is:

```sh
python3.12 video.py enhance --install --style cinematic --upscaler neural
```

Use the provisioned Torch interpreter; `RUSHES_REALESRGAN_PYTHON` can select
its executable. The library uses tiled inference and the existing pinned
weights; it does not ship new model files. Record a real benchmark before
judging the improvement:

```sh
python video.py finish benchmark output/validation/last-departure-1798741808/master.mp4 \
  --style cinematic --resolution 1080p --upscaler realesrgan \
  --interpolator preserve --faces auto --window-frames 8 --overlap 2 \
  --compare --pin --out output/validation/finish-real
```

For RIFE, get the appropriate native release from
[the upstream project](https://github.com/nihui/rife-ncnn-vulkan/releases)
and review its licence. Configure paths (no personal path is in the repo):

```sh
export RUSHES_RIFE_BINARY=/absolute/path/to/rife-ncnn-vulkan
export RUSHES_RIFE_MODEL=/absolute/path/to/rife-v4.6
```

Windows PowerShell uses `$env:RUSHES_RIFE_BINARY = 'C:\...\rife-ncnn-vulkan.exe'`
and `$env:RUSHES_RIFE_MODEL = 'C:\...\rife-v4.6'`. Vulkan support is tested by
execution, not inferred from the name of the GPU. The analogous ncnn
Real-ESRGAN variables are `RUSHES_REALESRGAN_BINARY` and
`RUSHES_REALESRGAN_MODELS`.

```sh
python video.py finish benchmark output/validation/last-departure-1798741808/master.mp4 \
  --resolution source --fps 48 --cadence smooth --upscaler lanczos \
  --interpolator rife --faces off --window-frames 8 --overlap 2 \
  --compare --pin --out output/validation/finish-rife
```

Use FFmpeg `optical-flow` explicitly for a non-neural control. Compare motion
and faces at normal playback speed. Try 48 FPS before 60 FPS, and keep 24 FPS
for animation deliberately drawn on twos or threes. `--cadence smooth` opts
in to changing that cadence. `--cut 81 --cut 162` can supplement the scene
detector with known zero-based edit boundaries; never interpolate across them.
`--faces required` requests face evidence and pauses for review if missing.

### Hard-cut protection

New managed compositions carry exact frame boundaries in a picture-timeline
receipt, bound to the output SHA-256, frame count and rational FPS. The
receipt follows picture-preserving audio operations (verified video packet
hashes), native film and episode edits, and subsequent finishing. Benchmarks
and finishing exports write an adjacent `master.timeline.json`; the owner
can reuse it in standalone finishing or import it into a managed project.
A stale sidecar is rejected instead of silently trusting incorrect cuts.

For older edits and imported footage without a timeline, the detector
combines a conservative FFmpeg scene-score threshold (0.12 instead of 0.32)
with isolated abrupt RGB thumbnail changes relative to neighbouring motion.
These are heuristic boundaries and can still miss unusual edits or flag fast
changes. Explicit cuts supplement them, including when detection is disabled.
The observed railway sample has cuts at 81 and 162 (3.375s and 6.750s at
24 FPS); both are now found automatically. These are not hard-coded cuts.

No restoration/interpolation window may cross a confirmed boundary. Fractional
delivery slots before the boundary hold the preceding anchor; the next shot
starts on its own source frame. The report records the cut sources and verified
`cut_held_frames` count, and interpolation qualification includes a versioned
cut policy so old pins cannot qualify the changed pipeline. Rebenchmark RIFE
once using the already installed runtime; no additional weights are needed.


### Low-memory Apple Silicon restoration

Managed SeedVR2 3B Q4 installations on Apple Silicon with up to 16 GiB RAM
use a locked 256-pixel VAE decode tile, with the original 64-pixel overlap.
An explicit render or benchmark may restart the entire clip once with
128-pixel decode tiles and 32-pixel overlap after a confirmed accelerator
out-of-memory exception. The output resolution, weights, frame clock,
temporal batch and MPS safety watermark are unchanged; smaller tiles can
take longer and need visual seam/detail review. A temporary memory
admission failure or unrelated inference error does not trigger this retry.

Existing managed manifests inherit these options in memory without
reinstalling weights or editing the upstream runtime. Custom manifests
and larger devices retain their settings. Reports identify the actual
profile; qualification fingerprints include the effective arguments.
Automatic production chooses a profile qualified for the requested scope
and does not silently use an unqualified heavy fallback. Try a short
strict render before a representative benchmark; a short probe is not a
production pin.

## Generic video restoration workflows (owner only)

Do not create a Python adapter for each checkpoint. Install a reviewed
ComfyUI node pack/model or trusted standalone runtime separately, export its
**API-format** graph or use the worker interface, and configure an owner-only
directory in `RUSHES_FINISH_WORKFLOWS`. Example registration for the worker
interface (replace illustrative paths and memory estimates by actual tested
values). Save as `seedvr2-3b.json`:

```json
{
  "task": "restore",
  "runtime": "worker",
  "model": "SeedVR2 3B, chosen precision",
  "revision": "exact-upstream-revision",
  "device": "cuda",
  "min_ram_mib": 16384,
  "min_vram_mib": 8192,
  "weights": ["/absolute/owner/weights.safetensors"],
  "python": "/absolute/runtime/python",
  "script": "/absolute/owner/restore.py"
}
```

The script is called with one argument, a local JSON file containing
`input` (window MP4), `output` (expected MP4), `width`, `height`, `fps`
(rational string), and `frames`. It must write the exact size, FPS and
frame count, no extra introduction or tail. Register a motion workflow with
`task: interpolate` instead; its target rate and count describe the dense
interpolation grid, with original source frames at integer anchor positions.
Rushes retains the source anchors and does not cross cuts. For ComfyUI replace
`runtime` with `comfy`, omit `python` and `script`, and add `graph`
(the entire actual API export), `bindings` (e.g. mapping `video` to
`["12","video"]`, `width` to `["23","width"]`, `height` to
`["23","height"]`; optional `fps` and `frames`), and `output`
(the video output node ID). Node IDs depend on your actual graph. Only
localhost ComfyUI is supported. The service cannot verify third-party
custom node internals; use a trusted offline installation.

Run `finish catalog`, then an explicit `finish benchmark --upscaler NAME
--pin` on a representative clip with a full overlap window. Compare the
result visually, and check model licence and real peak memory before
deployment. A new registered slug works through the same interface without
a code change. SeedVR2 3B now has standalone provisioning; the 7B, FlashVSR and other
unprovisioned catalog rows do not imply bundled graphs or evidence of GPU inference. The native
LTX latent upscaler is a separate generation-stage tool; it is not a
generic compatible MP4 restoration engine.

## Production backend, REST and MCP

`video.finish` with `Render.finishing` consumes a single existing managed
video take. The same operation is available through CLI enqueue, REST and
MCP. Add the same `finishing` object to `RunDraft` to insert finishing after
the picture and optional sound mix. A quality warning stops autonomous
selection at review; source takes are not overwritten. To include it in
the backend benchmark, pass `--finish-options generation/examples/finishing.json`.
For instance, use this object in an existing generation or footage run:

```json
{
  "resolution": "1080p",
  "fps": 48,
  "style": "cinematic",
  "cadence": "smooth",
  "upscaler": {"resource_mode": "quality", "mode": "auto"},
  "interpolator": {"resource_mode": "balanced", "mode": "prefer", "provider": "rife"},
  "window_frames": 24,
  "overlap": 4,
  "faces": "auto",
  "compare": true
}
```

Policies: `auto` chooses eligible installed routes; `low` excludes heavy
workflows; `balanced` favors light routes; `quality` includes qualified
temporal restoration. `prefer` tries the requested provider first and
records any fallback; `strict` never substitutes. Models, executable paths,
weights and workflow code are owner configuration, not agent parameters.

## Quality limitations

The director verifies actual frame clocks, dimensions, preserved audio,
matched-resolution picture drift, temporal residual changes through window
boundaries, duplicated interpolated frames during motion and sampled face regions if the optional detector is present.
These are conservative signals, not proof of clean anatomy, identity,
natural movement or genuine HD detail. Low-resolution faces cannot be
recovered faithfully just by enlarging them. Compare the original and
reject hallucinated detail. Re-rendering at a better native resolution
or with larger reference faces may be necessary. The output is an SDR
8-bit H.264 MP4; variable-rate, HDR, rotated and non-square-pixel sources
need explicit conform before this workflow. Subtitle and other non-audio
tracks are reported, not carried into the new master.
