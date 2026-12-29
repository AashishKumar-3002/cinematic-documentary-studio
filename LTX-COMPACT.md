# Local video generation

Run from the checkout with Python 3.11 or 3.12, FFmpeg and FFprobe. Use python3.12
on macOS or py -3.12 on Windows. Existing setups can skip setup unless adding Wan.
The older ltx_ready.py command remains compatible.

    python3.12 video.py setup
    python3.12 video.py models
    python3.12 video.py check
    python3.12 video.py auto

On first use with an empty cache, read the model terms below before running
auto --reviewed-licenses. This allows the managed download, benchmark and pin
in one command. Once installed, auto works offline. It uses a matching hardware
pin or benchmarks eligible local candidates. Use auto --refresh to repeat trials.
No external app or additional folder is needed for the default download.

After a successful benchmark:

    python3.12 video.py generate --frames 49 --prompt "Wide shot of a red tram crossing a bridge at dawn, fixed camera."

Open the file named by preview under the printed ltx-report-* directory. The prompted
output is render/generated.mp4. Without --frames, generate uses the pinned trial length.
Look at trials for the actual execution result.
Check is a diagnostic. A passed check does not imply the model can successfully render.
A failed trial preserves the pin and its local.log. The terminal shows the last error
line. Read the local log before sharing it as it may contain paths or prompts.

## Running while the machine is busy

    python3.12 video.py check
    python3.12 video.py auto --refresh --wait 3600

The check lists eligible_models using installed RAM and, for CUDA, total VRAM.
Apple unified memory counts once. A candidate can have hardware_compatible set
to true and render_ready set to false. See hardware_blockers for capacity,
runtime_blockers for tools or disk, and memory_blockers for current pressure
or available memory. These estimates cannot guarantee that inference succeeds.

The second command checks for memory every ten seconds for up to one hour and
starts the benchmark when ready. Leave the terminal running. Ctrl-C cancels the
wait. The optional --wait SECONDS also works with benchmark and generate. The
deadline is shared across preflight checks in one command. It does not stop a
render in progress. With no wait, a busy machine returns immediately.

When a compatible candidate is waiting for memory, auto reports deferred (exit
75) and leaves the pin alone, even if another candidate finished. Re-run later
if the wait expired or the worker detected a new warning during loading. A
valid saved pin can still be read while busy. A prompt requires a fresh memory
check. Current headroom can change the preview size or retry length. Only a
successful benchmark saves settings.

## Managed cache and cleanup

The studio looks in ~/.studio/ltx on each operating system. STUDIO_LTX_ROOT overrides
the cache root. The models command lists paths and detected formats without importing
PyTorch. Check validates installed candidates and evaluates current hardware. The
compatibility estimate uses tensor shapes and total device memory.
The pre-download estimate is replaced with a fresh measurement after installation.
Existing downloads are validated in place. A failed benchmark does not delete weights.

There is no automatic scanning of personal directories or other apps. STUDIO_MODEL_DIRS
remains an optional list of trusted locations for advanced use (colon on Unix,
semicolon on Windows). Only immediate bundles are considered. Paths are deduplicated
and colliding external names receive a suffix. Match formats by manifests and components.

    python3.12 video.py cleanup
    python3.12 video.py cleanup --apply

The first command previews superseded successful check-only reports in this checkout.
The second removes them. Both keep the latest check, failed checks, benchmark runs,
logs, generated media, models, pins and virtual environments.

* Apple Silicon MLX. The optional Q4 video and indexed Gemma sibling bundles
  need the compatible MLX worker shipped with Phosphene. Quit the desktop app.
  Studio launches mlx_warm_helper.py as a local child process, sends one job through
  stdin and shuts it down. No HTTP server, GUI or separate service is required.
  It still needs the installed worker source and its MLX Python environment.
  This uses an internal interface that could change. For custom layouts, set
  LTX_HELPER_SCRIPT to the trusted helper file and LTX_HELPER_PYTHON to its venv's
  bin/python. Standard app discovery uses ~/Library/Application Support/Phosphene/app.
  For fixed source paths see https://github.com/mrbizarro/Phosphene/blob/main/mlx_warm_helper.py
  and https://github.com/mrbizarro/Phosphene/blob/main/required_files.json.
  Text or first-image jobs only, 8k+1 frames, up to eight distilled steps.
  The 16 GiB / 7 GiB available-memory thresholds are trial estimates.
* Wan. The optional Diffusers WanPipeline adapter targets local Wan 2.1 T2V
  bundles with a UniPC scheduler. Use a self-contained trusted directory with
  model_index.json, LICENSE, tokenizer, scheduler and safetensors for the text
  encoder, VAE and transformer. Text only, 4k+1 frames. Setup includes ftfy.
  A full Wan bundle can exceed a 16 GB laptop's RAM. Detection does not guarantee fit.
* Diffusers LTX 0.9.x. Supports text, first and last images and video guidance through
  motion jobs. Compact-095 uses an FP8-on-disk T5 encoder. See below for provisioning.
  Windows and Linux use their own Python stack. MLX is never selected there.

The production route retains its existing ltx name for project compatibility.
Omit the take's model or use auto to reuse a device pin. An explicit model name
overrides it. A backend rejects unsupported conditions instead of dropping them.
The studio does not translate MLX weights into CUDA weights.

## Selection and verification

Auto reuses a pin unless --refresh is passed. The first trial tests a passing tram
for nine frames at 24 fps. For insufficient motion, low contrast or non-finite LTX
output, Diffusers LTX retries once with a bouncing ball, another seed and 30 steps.
With at least 1024 MiB of estimated headroom on the standard profile, the retry
uses 25 frames. CUDA also needs 5120 MiB free VRAM for this longer trial. Otherwise
the retry stays at nine frames. The normal memory guards still apply. An MPS retry
uses BF16 if local matrix and convolution probes pass.

The first attempt stays in trial-N and the next goes in trial-N/retry. Each keeps
its job and local log. A visually rejected MP4 is kept as rejected.mp4. Non-finite
values can fail before an MP4 exists. The report shows first_attempt when retried,
the reason for rejection, frame contrast and the largest adjacent brightness change
when measurable. These are diagnostics for the downscaled clip.

Blank, frozen and severely unstable clips fail. Ranking prefers
fewer luma and motion warnings, then resolution, wall time and sampled process-tree
RSS. This is a technical screen. It cannot measure prompt fidelity, identity,
anatomy or cinematic quality. Different engines use different steps and sizes.
Inspect actual footage. A successful short trial cannot guarantee a longer render.
Auto may take time hashing large files and loading workers. Logs remain local.

A pin records the model fingerprint, runtime, device, tested size and settings.
Different platforms and memory configurations have separate defaults. Diagnostics
check current resources again. Pinning cannot reserve memory. Failed trials do
not overwrite an existing pin. To benchmark one bundle explicitly use
python3.12 video.py benchmark --model NAME --pin.

## Optional compact download

Only use this if you want the separate LTX 0.9.5 download. Review the terms first.

* https://huggingface.co/Lightricks/LTX-Video-0.9.5/blob/main/ltx-video-2b-v0.9.5.license.txt
* https://huggingface.co/comfyanonymous/flux_text_encoders

    python3.12 video.py install --reviewed-licenses

Only compact-095 is provisioned by this installer. Auto without the license flag
does not provision anything. A detected but incomplete MLX pair on Mac prevents
automatic replacement. Setup may download Python packages separately.
Installation stages files under the model root and checks tensor headers.
An interrupted installation can discard staged data.

## Tests

    python -m unittest test_ltx_ready test_video_models test_video_registry tools.tests.test_local_video_ai

The MLX contract fixture substitutes a test process and renders a test pattern with
FFmpeg. It does not demonstrate pretrained inference. The optional STUDIO_TEST_LTX=1
suite needs the ML environment. Keep report directories, logs, weights and virtual
environments out of commits.
