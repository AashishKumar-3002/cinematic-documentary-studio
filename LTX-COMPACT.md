# Local video generation

Run from the checkout with Python 3.11 or 3.12, FFmpeg and FFprobe. Use python3.12
on macOS or py -3.12 on Windows. Existing setups can skip setup unless adding Wan.
The older ltx_ready.py command remains compatible.

    python3.12 video.py setup
    python3.12 video.py check
    python3.12 video.py auto --refresh --frames 49 --prompt "Wide shot of a red tram crossing a bridge at dawn, fixed camera."

The last command compares eligible local installations, saves a default for this machine
and renders a separate 49-frame shot. It does not request any weights online. Read
candidates and any_ready for all models. Top-level check fields describe compact-095.
The benchmark clip is under trial-N/render. The prompted output is render/generated.mp4
under the printed ltx-report-* directory. Use the saved default thereafter.

    python3.12 video.py generate --frames 49 --prompt "A small orange sailboat moves across a lake."

## Installed models

Search roots include ~/.studio/ltx (override STUDIO_LTX_ROOT), ~/Models,
~/Phosphene-models/Phosphene Models and the Phosphene Models directory under
Documents or Library/Application Support/Phosphene. STUDIO_MODEL_DIRS adds trusted
parent directories separated by a colon on Unix or a semicolon on Windows.
Use unique folder names. The first match wins. Do not put untrusted bundles in these
directories. Discovery checks direct children. It never converts, moves or deletes weights.

* Apple Silicon MLX. The two sibling packs ltx-2.5-mlx-q4 and gemma4-12b-ltx25-q4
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

Auto reuses a pin unless --refresh is passed. Trials use a fixed moving-kite prompt
and nine frames. Blank, frozen and severely unstable clips fail. Ranking prefers
fewer luma and motion warnings, then resolution, wall time and sampled process-tree
RSS. This is a technical screen. It cannot measure prompt fidelity, identity,
anatomy or cinematic quality. Different engines use different steps and sizes.
Inspect actual footage. A successful nine-frame trial cannot guarantee a longer render.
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

    python -m unittest test_ltx_ready test_video_models tools.tests.test_local_video_ai

The MLX contract fixture substitutes a test process and renders a test pattern with
FFmpeg. It does not demonstrate pretrained inference. The optional STUDIO_TEST_LTX=1
suite needs the ML environment. Keep report directories, logs, weights and virtual
environments out of commits.
