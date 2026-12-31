# Local video production · Phase 2.7

[The repository catalogue](../generation/models.lock.json) records the exact Hub
commits, component sources, task preferences, and memory estimates. A repository
recommendation is an initial choice. A device pin is evidence that a benchmark
ran successfully on one machine. Neither certifies artistic quality.

See [Reference-guided video](REFERENCE-VIDEO.md) for keyframes, reusable characters, continuity checks and selective retries.

## First run

Use Python 3.11 or 3.12, FFmpeg and FFprobe on PATH. Run commands from the
checkout. On Windows substitute `py -3.12` for `python3.12`. Skip base setup
if the private environment already works.

    python3.12 video.py setup
    python3.12 video.py catalog
    python3.12 video.py check --role preview
    python3.12 video.py models

The catalogue command shows current-device recommendations for all roles.
Read each selected publisher's model card and terms, including the encoder when
listed below. Confirm with --reviewed-licenses only after review. Model access
can be gated even when local inference has no API charge. The first approved
auto run can stage one package. Use --model ID to choose a specific candidate.
Auto without approval only compares installed candidates. A matching pin is
reused unless --refresh or an explicit --model requests a new trial.

    python3.12 video.py auto --role preview --refresh --reviewed-licenses --wait 3600
    python3.12 video.py generate --role preview --frames 49 --prompt "A bright tram crosses a bridge at sunrise."

Check the printed report directory. The preview field points to the successful
benchmark and output to a prompted clip. The default frame count is the tested
length. LTX uses 8k+1 frames and Wan uses 4k+1. Longer renders need more memory.

## Choosing a production role

| Role | Workload | First choice on a 16 GiB Apple Silicon machine | First choice on a 4 GiB CUDA / 16 GiB host |
|---|---|---|---|
| cinematic | Natural motion and detail | LTX-2.5 MLX Q4 | LTX-Video 2B distilled |
| animation | Stylized motion, including hand-drawn styles | LTX-2.5 MLX Q4 | LTX-Video 2B distilled |
| preview | Low latency | LTX-Video 2B distilled | LTX-Video 2B distilled |
| image-to-video | First frame conditioning | LTX-2.5 MLX Q4 | LTX-Video 2B distilled |
| sync-audio | Joint audio and video | LTX-2.5 MLX Q4 | No verified capacity profile |

These are preferences from published capabilities and conservative estimates,
not measurements on these machines. The app considers installed RAM and total
VRAM first. Memory pressure, free CUDA memory, disk, and runtime availability
govern execution. Use --bits 4, --bits 8 or --bits 16 to constrain the transformer
format. A hard constraint never silently falls back. Without a constraint the
installer selects the first compatible recipe with an available runtime. If
the native engine is missing, the general video roles can use Diffusers.

### Apple Silicon

The independent [MLX CLI](https://github.com/dgrauet/ltx-2-mlx/tree/2c99f859348cb2d0bc21427979a71823a63a7604)
uses Metal, block streaming, and prequantized 4-bit or 8-bit weights. Setup
installs two subpackages of that commit with Git into a separate environment.
An explicit STUDIO_MLX_BINARY can point to a compatible trusted CLI. This path
does not require Phosphene or import its private files.

Request access to the [Q4 pack](https://huggingface.co/dgrauet/ltx-2.5-mlx-q4)
or [Q8 pack](https://huggingface.co/dgrauet/ltx-2.5-mlx-q8) on the Hub. Use the
same account when authenticating locally. Do not commit tokens or paste them
into reports. The studio shares one install per precision across roles.

Both `auto` and `install` default to the distilled package. The pinned
[distilled pipeline](https://github.com/dgrauet/ltx-2-mlx/blob/2c99f859348cb2d0bc21427979a71823a63a7604/packages/ltx-pipelines-mlx/src/ltx_pipelines_mlx/distilled.py)
uses the same distilled transformer in both stages. The package keeps the
text encoder, image conditioning, upscalers, audio components and tokenizers.
It skips the separate dev transformer and LoRA.

| Precision | Default download | Full download |
| --- | ---: | ---: |
| Q4 | ~30.5 GB | ~50.7 GB |
| Q8 | ~45.2 GB | ~74.7 GB |

These are decimal estimates. The offline catalogue rounds up in GiB. Use
`install --dry-run` to check the locked revision without downloading weights.
Read `download_plan.download_bytes`, `excluded_files` and `sufficient_disk`.
The disk check allows 3 GiB beyond the missing files. A successful dry run
describes the plan and does not confirm gated access or rendering.

    python3.12 video.py setup --engine mlx
    .venv-ltx-3.12/bin/hf auth login
    python3.12 video.py install --role cinematic --bits 4 --dry-run
    python3.12 video.py auto --role cinematic --bits 4 --refresh --reviewed-licenses --wait 3600
    python3.12 video.py auto --role sync-audio --bits 4 --wait 3600
    python3.12 video.py generate --role sync-audio --frames 49 --prompt "A heavy door swings open with a loud creak."

Only use the following optional commands if you need the dev and LoRA
files for a separate workflow. Studio continues to render in distilled mode.
On an existing distilled installation the installer verifies and reuses the
base files and stages only missing extras. Existing full packs stay intact.
The upgrade leaves a valid distilled benchmark pin usable.

    python3.12 video.py install --bits 4 --package full --dry-run
    python3.12 video.py install --bits 4 --package full --reviewed-licenses

The older optional Phosphene adapter is separate. Use STUDIO_MODEL_DIRS,
LTX_HELPER_SCRIPT and LTX_HELPER_PYTHON only for explicitly trusted legacy
packs with a sibling Gemma encoder. The managed installer never searches other
applications. Legacy packs are not interchangeable with the native MLX layout.

### Windows and Linux with CUDA

For a 4 GiB RTX laptop, the optional NF4 engine quantizes the LTX transformer
at load time, streams the T5 encoder and offloads VAE layers. The source download
is still full size. A CUDA-enabled PyTorch environment is required. Automatic
selection prefers NF4 on GPUs up to 6 GiB when the backend is installed.
For a confirmed 4-bit requirement, specify --bits 4.

    py -3.12 video.py setup --engine nf4
    py -3.12 video.py auto --role preview --bits 4 --refresh --reviewed-licenses --wait 3600
    py -3.12 video.py generate --role preview --prompt "A red ball rolls across a sunlit courtyard."

The optional AV environment uses Diffusers 0.37.1, PyAV and sequential CPU
offload. It changes the runtime fingerprint, so benchmark again after installing
it. The catalogue reserves this path for larger BF16 CUDA machines with at
least 80 GiB host RAM and 24 GiB VRAM. Do not run it on the 4 GiB profile.

    py -3.12 video.py setup --engine av
    py -3.12 video.py auto --role sync-audio --reviewed-licenses

### First images and edited cuts

    python3.12 video.py auto --role image-to-video --wait 3600
    python3.12 video.py generate --image reference.png --frames 49 --prompt "The subject turns into the sunlight."

The image role benchmarks a local test frame. A user-supplied --image selects
that role and copies an RGB reference into the local report. For studio motion
jobs use a take with route set to ltx, role set to the desired policy, and
model omitted or set to auto. For image-to-video provide first. Standalone
video generation and production cuts use the same pin resolver.

Set delivery.audio to generated to place each shot's own sound on the frame
timeline. Shots without sound get silence. Set it to silent to remove sound,
or supply a local master mix. The audio benchmark verifies stream presence,
start time, duration and non-silence. It cannot establish lip sync or artistic
alignment. Preview each clip before approving an edit.

## Live model index and revision control

    python3.12 video.py catalog --online
    python3.12 video.py catalog --online --search HunyuanVideo --search Hailuo --search Wan
    python3.12 video.py catalog --online --repo Wan-AI/Wan2.2-TI2V-5B-Diffusers

The [Hugging Face Hub](https://huggingface.co/docs/huggingface_hub/en/package_reference/hf_api)
is the primary machine-readable index for downloadable models. Rushes queries
task, recent-update, download and Diffusers-filtered listings, plus optional
searches and exact repository IDs. Discovery is bounded; this is not a complete
crawl of the Hub. The report records the immutable revision, advertised task
tags, licence tags, library, access restrictions and inspection status. These
claims are not verified image-to-video, audio or quality capabilities.

The index distinguishes **index-only** results (including unknown layouts,
custom runtimes, gated or review-required licences, and unhandled quantized or
distilled variants) from **candidate** recipes that use known data-only adapters.
In particular, the Wan single-transformer layout with expanded timesteps can
be admitted for CUDA text-to-video without a model-name allowlist. The actual
adapter does not yet implement Wan image conditioning, dual transformers,
HunyuanVideo, Hailuo or a ComfyUI workflow. Those models may be indexed but
are not silently substituted. Only explicitly supported tasks are candidates.

An online refresh atomically saves the index and candidate recipes in
`$STUDIO_LTX_ROOT/.video-index.json` (default `~/.studio/ltx/.video-index.json`).
The repository lock remains the offline baseline. CLI, REST and MCP model
catalog views use the merged active recipes; install and auto can select them.
Existing pins and older immutable recipes are retained. No weight downloads or
pin changes occur during refresh. The report includes `hub.index`, `hub.errors`,
`recommendations` and `models.proposed.json`. An explicit
`STUDIO_VIDEO_CATALOG` override remains proposal-only: it is never modified.
Offline commands make no discovery calls. An unavailable Hub leaves the prior
index unchanged; partial errors are reported. A discovered recipe still needs
licence review, local installation and a successful benchmark before generation.
Memory estimates and trial priorities are not quality rankings. A larger
GPU alone cannot remedy an unsupported runtime, inadequate host RAM or disk.

### First CUDA rental validation

Prefer a GPU with 24 GiB VRAM (e.g. RTX 4090), at least 64 GiB host RAM and
100+ GiB persistent free disk for the first modern Wan test. These are
planning targets, not a verified performance guarantee. Set the model root
to a mounted persistent volume if available, and keep reports outside ephemeral
storage. Check GPU selection and storage:

    nvidia-smi
    free -h
    df -h
    python3.12 video.py setup
    python3.12 video.py catalog --online --repo Wan-AI/Wan2.2-TI2V-5B-Diffusers

Use the exact generated model ID from the compatible recommendations (not the
Hub repository name). Review its model card/licence first. The dry run shows
exact download bytes and currently required free disk:

    MODEL='replace-with-model-id'
    python3.12 video.py install --role cinematic --model "$MODEL" --dry-run
    python3.12 video.py auto --role cinematic --model "$MODEL" --reviewed-licenses --refresh --wait 600

A modern compatible Wan trial uses a 832x480 preview, not a 1080p guarantee.
Only after this passes and pins the model, validate through the actual backend:

    python3.12 -m venv .venv-backend
    source .venv-backend/bin/activate
    python -m pip install -r requirements/production.txt
    python -m studio_backend models --role cinematic --check
    python -m studio_backend.benchmark --neural --role cinematic --frames 49 --out output/validation/cuda-first --prompt "An original cinematic shot of a red tram crossing a bridge at sunrise. Smooth natural movement, reflections on the river, consistent geometry and a steady tracking camera."

Save the generated clip, benchmark.json, engine reports and logs, model
revision, selected resolution, host/GPU specs and timing. Inspect the actual
motion, anatomy, prompt adherence and visual quality. Wan in this adapter is
silent; synced audio and image-guided continuity need separate role tests.
A passing single shot proves that path, not full long-form production.
On an hourly rental, model downloads and environment setup can dominate the
session; pre-stage on a persistent volume and stop the rental when finished.

The lock includes these additional sources and terms:

- [Distilled 2B community conversion](https://huggingface.co/jbilcke-hf/LTX-Video-2b-0-9-8-distilled-HFIE) and [13B distilled](https://huggingface.co/Lightricks/LTX-Video-0.9.8-13B-distilled). Only the Diffusers component directories are used. The loader applies the [distilled schedule](https://huggingface.co/docs/diffusers/en/api/pipelines/ltx_video).
- [LTX-Video 0.9.5](https://huggingface.co/Lightricks/LTX-Video-0.9.5) remains an offline fallback. Existing complete downloads stay in place.
- These LTX-Video recipes share the [FP8 T5 encoder source](https://huggingface.co/comfyanonymous/flux_text_encoders). Each installation is self-contained.
- [Wan 2.1 T2V](https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B-Diffusers) uses full UMT5 and supports text-only jobs here.
- [LTX-2 joint AV](https://huggingface.co/Lightricks/LTX-2) uses the [Diffusers LTX2Pipeline](https://huggingface.co/docs/diffusers/en/api/pipelines/ltx2).

## Benchmarking, diagnostics and maintenance

- Each role has a distinct, atomic local pin scoped to OS, architecture, GPU,
  RAM, VRAM and runtime. The default cinematic role preserves the legacy pin
  location. The pin includes the model digest, revision evidence when available,
  precision, size, chunk length and steps. It is never shared through Git.
- Benchmark failures and memory-deferred comparisons preserve prior pins. Trial
  acceptance checks timing, geometry, motion, contrast and instability. Among
  technically clean clips preview prefers measured seconds per frame. Other
  roles use catalogue preferences, resolution and time. This is a technical
  screen, not a semantic judge. Rank values express policy, not measured scores.
- LTX can retry one motion or non-finite failure. Check trial-N, trial-N/retry,
  local.log and rejected.mp4 for details. A numerical failure before encoding
  may have no clip. Local logs can contain paths and prompts.
- `--wait SECONDS` shares one monotonic deadline between preflight and model
  loading/worker admission. A memory warning after launch keeps polling
  without restarting inference or downloading weights. Deferred work exits
  with status 75 if memory remains busy. Permanent incompatibility and other
  failures are not retried. Benchmark records separate worker wait and wall
  times from elapsed execution time. Native MLX still uses its low-RAM path;
  the measured headroom floors and requested quality are not relaxed.
- `video.py check` verifies the actual saved role/precision pin against the
  complete model content and runtime launcher; it does not download, mutate
  pins or benchmark. `benchmark_ready` describes an installed candidate,
  whereas `render_ready` requires a verifiable matching pin and live headroom.
  Full fingerprint verification can take time for large models.
- New managed MLX pins ignore only the Python entrypoint's checkout-dependent
  interpreter path, retaining the launcher code and locked runtime revision.
  Existing pins still work if the original byte fingerprint matches; if one
  differs, rebenchmark the installed bundle once with
  `video.py benchmark --role ROLE --model MODEL --pin --wait 3600`.
  A mismatch is never silently accepted or repaired by downloading weights.
- The cache defaults to ~/.studio/ltx. Set STUDIO_LTX_ROOT for another location.
  STUDIO_MODEL_DIRS optionally adds explicit model directories, separated by the
  OS path separator. Installation checks the resolved revision, file sizes, Hub
  LFS checksums when present, model layout and tensor headers. Temporary staging
  is discarded if interrupted. Keep free disk beyond the download size.
- Run video.py cleanup for a preview and video.py cleanup --apply to remove
  superseded successful check-only reports. Model files and trial evidence stay.

Run the offline tests from the repository root:

    python -m unittest tests.engines.test_video_catalog tests.engines.test_ltx_ready tests.engines.test_video_models tests.engines.test_video_registry tests.engines.test_local_video_ai

Tests cover policy, simulated hardware, download contracts, failure recovery,
role pins, an MLX command fixture and real FFmpeg media. STUDIO_TEST_LTX=1
adds a tiny random CPU inference test. None of these substitute for a trained
render on a target GPU.

## Production quality validation after the compatibility pin

A successful compatibility pin is **not** a production quality certification.
The CUDA trial started with 832x480 footage, where the moving subject can be
soft even when the frame and encoding checks pass. Do not upscale this preview
and call it native HD. For the admitted modern Wan single-transformer layout
(the index verifies `expand_timesteps`), the experimental direct production
profile generates at 1280x704, 50 denoising steps and CFG 5, with a default
negative prompt for blur, geometry and instability. These settings follow the
[Wan TI2V-5B Diffusers model card](https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B-Diffusers).
They do not prove every model in the family fits a 24 GiB GPU or looks good.
The profile checks both total and free memory, with an estimated 21.5 GiB free-VRAM floor (or the higher recipe minimum)
and extra host headroom. Production geometry never overwrites the compatibility
pin. The existing preview and hybrid generation paths remain available.

After the preceding setup and pin commands, start with one 49-frame shot.
Install the backend dependencies first; the moving-region review uses NumPy.
If you have an installed local Ollama vision model, set
`STUDIO_VISION_MODEL` and use `--vision required` (the default for production).
With no such reviewer, explicitly use `--vision off` and review the result
yourself; an otherwise completed run is labelled needs_review, not approved.

    python -m studio_backend.benchmark --neural --quality production --role cinematic --frames 49 --vision off --out output/validation/native-hd --prompt "Original live-action-style cinematic shot of a red tram crossing a steel bridge at dawn. Medium-wide tracking shot, crisp tram details, physically consistent wheels and windows, stable bridge geometry, gentle reflections, natural motion, no text or music."

After reviewing the single shot, try an explicit two-shot production validation:

    python -m studio_backend.benchmark --neural --quality production --role cinematic --frames 49 --vision off --out output/validation/two-shot --shot "Wide establishing shot of a red tram on a steel bridge at dawn, stable architecture, crisp edges, natural motion." --shot "Medium tracking shot of the same red tram reaching the station, consistent windows and paint, steady camera, clear details."

Each take is checked before the next shot is generated. The conform produces
a 1280x720 edit (the native 1280x704 source is padded, not stretched), with
optional `--audio-file /path/to/your-original-ambience.wav` after assembly.
The final review checks the edit. Save all per-shot clips/QA reports and
`benchmark.json`, plus the master if one was created; a flagged shot stops
assembly and retains the evidence rather than spending more on retries.
Without provided audio, the Wan path does not generate synchronized sound.

The moving-region sharpness gate compares repeated edge spread in moving and
static textured regions. It flagged 10 of 11 comparable pairs in the first
GPU trial; synthetic sharp, blurred, and static controls are in the tests.
It is not a segmentation or aesthetic model and can flag intentional motion
blur. An inconclusive result is not proof of sharpness. The semantic reviewer
samples frames for subject integrity, fidelity and camera intent; it cannot
judge every frame or audio. Human review remains necessary.

### Evaluating other models without confusing discovery with execution

Review the [MiniMax H3 integration guide](https://github.com/MiniMax-AI/awesome-minimax-h3-integration/blob/main/docs/run-h3-locally.md)
for local/ComfyUI quantization stacks. H3 has a different model architecture and
native video/audio; this PR does not install or execute H3. The
[Wan 3.0 model card](https://huggingface.co/wanvideo/wan-3-0-video)
describes the service; a model card alone is not downloadable weights or a
compatible Diffusers pipeline. Do not rent hardware on the assumption that
either model is supported natively by Rushes.

For an external text-to-video or image-to-video engine, render two clips on
your own setup and test Rushes' same per-shot review, editing and audio path:

    python -m studio_backend.benchmark --quality production --vision off --out output/validation/external-film --footage /path/to/shot-01.mp4 --shot "The requested first shot" --footage /path/to/shot-02.mp4 --shot "The requested second shot" --audio-file /path/to/original-ambience.wav

Omit the audio option if the clips already contain audio, and add
`--role sync-audio` to require audible audio in each clip and the edit.
This is a test of the production backend with supplied footage, **not**
a proof of native H3 or Wan 3.0 integration. Record the external engine
revision and workflow, settings, seed and hardware separately.
