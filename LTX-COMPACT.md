# Compact LTX experiment for PR 11

Run from the studio checkout with Python 3.11 or 3.12 and FFmpeg plus FFprobe on PATH.
Use python3 on macOS or py -3.12 on Windows in place of python below.

    python ltx_ready.py setup
    python ltx_ready.py check

Setup installs Python dependencies into .venv-ltx-<version> and runs the offline miniature test.
The Windows NVIDIA path selects PyTorch CUDA 12.6 when nvidia-smi is visible.
Check the reported device before proceeding. A CPU result on a GPU machine needs investigation.
Setup downloads packages only. Review the model terms first.

- https://huggingface.co/Lightricks/LTX-Video-0.9.5/blob/main/ltx-video-2b-v0.9.5.license.txt
- https://huggingface.co/comfyanonymous/flux_text_encoders

    python ltx_ready.py auto --reviewed-licenses

On Windows use py -3.12 instead of python. On macOS use python3.12.
Auto reuses a matching pin or tests compatible installed LTX bundles. When there are
none, only the explicit license flag permits provisioning compact-095. The separate
install command checks disk and critical pressure and reads tensor headers without
running inference. Auto also checks expected render feasibility before downloading.
Run auto --refresh to compare again. The automatic trial uses separate directories
and prefers larger validated geometry, then elapsed time and sampled RSS.
This measures technical suitability. Review the MP4 for artistic quality.

Check is diagnostic. Read render_ready, render_blockers and install_blockers separately.
The check result before installation is an estimate. The actual bundle is remeasured
from safetensors shapes. On Apple Silicon the launcher checks kernel memory pressure
and uses the kernel availability estimate when pressure is normal and the value is valid.
Under normal pressure a compact text-only 256x160, nine-frame trial may run below
8200 MiB if video weights plus 1280 MiB fit and at least 5120 MiB is available.
Unknown pressure keeps the conservative threshold. Warning and critical levels pause
generation. Windows and Linux use available RAM and, for CUDA, free GPU memory.
The thresholds are experimental. Do not use them as full-resolution capacity estimates.

Pins are keyed by platform, GPU, RAM, VRAM and runtime versions. Legacy unscoped
pins remain untouched. Run auto once per machine. Each device needs its own Python
environment. Share source code and model files only, never the virtual environment.
Only existing compatible installed LTX models are eligible. Missing weights or a failed
trial do not replace a working pin. The generated preview uses the measured size.

Install resolves both current revisions to commit IDs and records them in studio-compact.json.
The default location is ~/.studio/ltx/compact-095. Set STUDIO_LTX_ROOT to the parent directory
when calling studio.py directly. Use the same Python environment, model compact-095, int8 false,
chunk 9 and device auto. The launcher supplies the root automatically. The basic route still
supports regular bundles. Avoid committing .venv-ltx-<version>, ltx-report-* or model directories.

The test uses unscaled E4M3FN T5-XXL weights from a separate repository. Compatibility and
prompt fidelity with trained LTX remain experimental. This loader assumes matching T5 keys,
tokenizer and geometry. The CPU materializes one block in float32 at a time. Only prompt
embeddings and masks survive text encoding. CUDA always uses sequential offload in compact
mode. Metal uses the tiled video decoder with half precision and shared host memory.
No alternate model is silently substituted. A failed model installation removes staging files.

The RAM and disk thresholds are estimates for a 9-frame, 320x192 or 256x160, 24 fps probe.
They do not guarantee inference will fit. Close memory-intensive apps if the check blocks.
The output directory ltx-report-* contains report.json, the benchmark job, local.log and,
on success, render/generated.mp4. Share only report.json for diagnosis. Logs can contain paths.
Peak RSS is sampled for the generation subprocess only. It excludes dedicated video memory,
child processes and the launcher. Time includes model inspection and encoding. The benchmark
checks dimensions, decoded frames and FPS. Inspect the clip separately for artistic quality.

Offline tests after setup, using the environment's Python:

    python -m unittest test_ltx_ready
    python smoke_ltx_compact.py

The launcher compares installed LTX bundles. It does not rank different model families.
On Python 3.13 it looks for python3.12 or python3.11 on PATH. Each supported
version uses its own environment. Earlier .venv-ltx directories are left untouched.
Setup checks package consistency before the miniature inference test.

## Benchmark once and reuse a local default

After installation, run the following from this checkout.

    python3.12 ltx_ready.py benchmark --pin
    python3.12 ltx_ready.py generate --prompt "A paper kite climbs above a green hill"

To test another installed compatible LTX bundle, run benchmark with --model NAME.
Without --pin the existing choice stays unchanged. The installer still provisions
compact-095 only. There is no automatic comparison across video model families.
The benchmark tests technical execution at 320x192 for nine frames, 24 fps and
12 steps. Inspect render/generated.mp4 before using this choice in a project.

The pin is local to STUDIO_LTX_ROOT (default ~/.studio/ltx), in .ltx-pin-<profile>.json.
Use separate local roots per computer. In a production take with route ltx or a
motion generate job, omit model or set it to auto to use the default. Named models
override it. Run studio.py with the same virtual environment and STUDIO_LTX_ROOT.
Explicit steps and chunk override the measured defaults. Bigger jobs may need more RAM.
The studio verifies the bundle digest and runtime before reuse. A stale pin requires
another successful benchmark. Free memory is checked at runtime and never pinned.
The CLI check command reports current resources without running the benchmark.
