# Lemo, PixelFX, audio analysis and 3D physics

These four additions are optional tools for documentary inserts and production work. Cinematic-film remains primary. Software versions and reviewed source commits are recorded in [creative-sources.json](../tools/creative-sources.json).

| Tool | Installed capability | Location |
| --- | --- | --- |
| Lemo-Opuscar 2.0.0 | Style catalogue, directing/technique references, shared deterministic browser renderer and Python core tools | Pinned private library under `.cache/tool-review/lemo-opuscar/`, or `.cache/creative/sources/lemo/` on a fresh clone |
| PixelFX 0.3.1 | Pixel effects, deterministic checks, contact sheets, transparent sprite sheets/JSON and GIF/MP4 exports | Pinned private checkout; original MIT skill bundled under `.agents/skills/pixelfx/` |
| librosa 1.0.1 | Local tempo, beat, onset and RMS analysis for edit/music timing | Isolated `.audio-venv/` using Python 3.12+ |
| React Three Rapier 2.2.0 | Rigid-body physics through React Three Fiber 9.8.2 and Three.js 0.187.0 | Isolated `tools/effects-runtime/node_modules/` |

## Setup

Run the core studio and motion setup first, so the existing Python/FFmpeg/browser tools are available. Then:

```powershell
./tools/creative.ps1 setup all
./tools/creative.ps1 status
```

From bash or zsh:

```sh
bash tools/creative.sh setup all
bash tools/creative.sh status
```

Install just one part with `setup lemo`, `setup pixelfx`, `setup audio` or `setup physics`. Audio setup needs an existing Python **3.12+**; it reuses the optional research interpreter when present, or accepts `setup audio --python /path/to/python3.12`. It never installs system Python. Lemo's Python core uses the same isolated audio environment. The core Python 3.11 narration environment and existing Three/Remotion runtimes remain independent.

Npm setup skips lifecycle scripts and installs locally; no global CLI, browser login, publishing, paid image model, cloud TTS or sample-library download is enabled. Lemo uses its own npm lockfile. The effects runtime and audio environment have separate lock snapshots. Model, Numba, librosa, npm, browser and temporary caches stay in this workspace.

## Lemo styles and rendering

The studio adapter is under `.agents/skills/lemo-opuscar/`. Read its `STUDIO.md`, then the private library's `styles/<slug>/STYLE.md` for a selected treatment. Use that style's technical requirements rather than assuming all demo-specific dependencies are installed by the core setup.

The renderer accepts an editable page with `window.READY = true`, `window.DUR` and deterministic `window.render(t)`. A tiny studio-authored installation fixture is supplied:

```powershell
./tools/creative.ps1 lemo core/render/still.mjs tools/creative-smoke 0.25 --out output/creative-smoke/lemo-stills
./tools/creative.ps1 lemo core/render/video.mjs tools/creative-smoke --fps 12 --workers 1 --size 640x360 --out output/creative-smoke/lemo.mp4
```

Project paths and `--out` in render commands resolve from this checkout. Other library tools run from the private library root; use absolute input/output paths where their command reference requires them. Use `lemo-python core/<script.py> ...` for its audio/image helpers. Personal styles stay in the workspace, overriding the home-directory path in upstream instructions. Keep the existing approved `af_heart` narration workflow; extra voice/image/music tiers are optional.

**Licence:** the upstream code is MIT. Its Markdown/style docs are CC BY-NC 4.0 with an explicit additional permission to read/follow/adapt them to make your own films, including commercial/client films. That does not license redistribution of the whole documentation library as MIT. The downloaded library retains `LICENSE`, `LICENSES/`, `REUSE.toml` and per-demo credits; footage, music, third-party characters and other assets keep their own terms. This repo shares an original studio adapter, not copies of those style docs.

## PixelFX search and export

```powershell
./tools/creative.ps1 pixelfx list fire
./tools/creative.ps1 pixelfx render fire/torch --sheet --mp4
./tools/creative.ps1 pixelfx check fire/torch
```

Exports default to ignored `output/pixelfx/`. `--sheet` writes a transparent PNG atlas and Aseprite-style JSON; `--mp4` uses the studio's FFmpeg. `act` previews the character performance around effects; `serve` starts its local gallery when needed. For videos, align important effects to narration/beat markers and record the effect id, seed and palette for repeatability.

The library's code is MIT; its `NOTICE.md` preserves adapted-code attribution. The gallery's Patch Pixel font is excluded from that MIT licence. No Patch account or global publishing CLI is needed for exports, and none is installed here.

## Analyze local audio

```powershell
./tools/creative.ps1 audio projects/my-episode/audio/narration.wav --out output/audio-analysis.json
```

The JSON includes duration, estimated BPM, beat/onset timestamps and RMS envelope samples. Tempo estimates can be wrong or differ by half/double time; review against the actual track before editing. This tool does not modify or upload the input. The stable 1.0.1 release is installed rather than the reviewed development branch, which requires Python 3.13+.

## 3D physics

```powershell
./tools/creative.ps1 physics-check --out output/creative-smoke/physics
```

This builds and runs a real React Three Rapier scene in the cached browser. It manually advances 180 fixed 1/60-second steps, checks that a box falls onto a floor, repeats from a fresh scene and compares the result. The output includes `scene.png` and `result.json`.

The editable scene at `tools/effects-runtime/physics/scene.tsx` is also a reference for deterministic rendering. A final physics shot needs a fixed initial state, recorded impulses and fixed steps; do not tie simulation time to wall-clock speed during frame capture. Physics illustrates a chosen model; it is not evidence that a historical event happened exactly that way.

## Verification and platform scope

Installation and smoke checks are performed on Windows. Unix launchers receive shell syntax checks; a full macOS/Linux render is not claimed. The generated check media, full library checkouts, dependencies and audio virtual environment stay out of Git. Source-only CI does not install these large optional runtimes or call external services.

Verified on 6 December 2026:

- Lemo's actual core renderer exported a 640×360, 12 fps, six-frame H.264 MP4 from the studio fixture; full FFmpeg decode passed.
- PixelFX exported `fire/torch`: a 60-frame transparent PNG atlas, JSON metadata, contact sheet and six-second, 30 fps H.264 preview. Upstream deterministic/seam/bounds checks passed with no warnings; video decode passed and the contact sheet was inspected.
- Librosa 1.0.1 analyzed the synthetic 12-second, 120 BPM click track: estimated 117.45 BPM, with 22 detected beat timestamps plus onsets/RMS. This illustrates the need to review approximate beat timing.
- React Three Rapier ran the actual React component/browser scene twice for 180 fixed steps. The box settled at height 0.498724 in both runs; the screenshot was inspected and no browser script errors were recorded.
- Source/unit checks cover 30 skill folders/adapters and optional runtime isolation. These smoke checks do not claim every Lemo style, PixelFX effect or platform has been exercised.
