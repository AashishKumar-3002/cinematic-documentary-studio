# Runtime management

Start from the studio repository using the same Python environment that launches Rushes.

```sh
python studio.py doctor --deep
python studio.py engines --setup
python studio.py engines --discover
python studio.py engines --verify
```

Discovery checks the active Python environment, PATH, supported app directories, the studio cache, project and global npm modules, NODE_PATH and typical Bloodshot checkout locations. The report separates executable paths, versions, missing dependencies and trust settings. Metal information comes from the macOS graphics report. CUDA indicates driver support. Neither proves a render used the GPU.

## What each action changes

| Action | Result |
| --- | --- |
| engines --discover | List candidates and versions. Does not install software. |
| doctor --deep | Check the director catalogue and include runtime diagnostics. |
| engines --setup | Download locked npm dependencies into .cache/engines/core and motion. Skip current installations. Requires Node and npm. |
| engines --repair | Stage a fresh installation of both managed web environments. Each successful install replaces only its corresponding cache. npm install scripts are disabled. |
| engines --verify | Render temporary test shots, check decoded frame counts and test visible change on moving shots. |
| engines --benchmark | Also report timings, sampled process-tree RSS with psutil, versions and accelerator hints. Use produce PROJECT benchmark --shot ID to inform actual shot routing. |

Use `--only blender --only threejs` with verify or benchmark for selected routes. The CLI returns a nonzero exit code for any failure, no successful proofs or an explicitly requested skipped route. Each proof exercises a different scene. Times measure setup and rendering, so avoid ranking visual quality by these times. Production routing also checks available memory against a matching shot benchmark's peak RSS.

In Rushes, go to **Skills & tools → Render engines** for version checks, test renders, setup and repair. Setup and repair ask before downloading packages. Trust settings and explicit paths come from the environment used to launch Rushes. Restart after changing them. The dashboard handles one runtime action at a time.

## Bloodshot on macOS and Windows

Use a checkout you have reviewed and provisioned. Discovery looks beside the studio, in its tools and cache directories, in common home folders and via Spotlight on macOS. A standalone viewer is insufficient for compiling films. For a custom checkout, set its root explicitly. This authorizes the launcher in that checkout.

```sh
export STUDIO_BLOODSHOT_ROOT="$HOME/Developer/bloodshot"
python studio.py engines --verify --only bloodshot
```

Windows PowerShell equivalent

```powershell
$env:STUDIO_BLOODSHOT_ROOT = "C:\src\bloodshot"
python studio.py engines --verify --only bloodshot
```

If the root was discovered automatically, review its path then set STUDIO_TRUST_BLOODSHOT=1 instead. The checkout needs its own toolchain and platform libraries. Run its documented setup first. Windows requires the checkout's scripts/bloodshot.cmd. The smoke test uses the bundled copper_relay example.

For projects use a take such as `{"route":"bloodshot","film":"gauge","need":"motion","src":"assets/gauge.blood"}`. Register the film in the checkout under src/examples/GROUP/gauge.blood or src/examples/GROUP/gauge/main.blood. Keep an identical copy of the entry file at the tracked project path. List supporting assets in dependencies. The adapter refuses missing, duplicate or mismatched entries. It calls verify for incremental compilation and linting, then render for the film. The checkout owns build caching. The studio does not modify its source tree. The old STUDIO_BLOODSHOT_BINARY override takes precedence and only supports its matching compiled film. Unset it for checkout mode.

## Web engines

Use a compatible Chromium browser. Set STUDIO_BROWSER to an absolute executable path if discovery misses it. Review compositions before setting STUDIO_TRUST_WEB=1. Setup installs npm packages only. It does not install a browser, Blender, FFmpeg, Python packages, native compilers, drivers or models. Use STUDIO_BLENDER for an explicit Blender executable. If both local and global packages exist, the managed cache takes precedence.

The Three.js route takes a self-contained .mjs file. Copy tools/engine-proofs/spin.mjs into your project's assets and try `{"route":"threejs","src":"assets/spin.mjs","need":"motion"}`. The default export receives THREE, renderer, width and height and returns a function of frame index and elapsed seconds. The renderer advances at the planned frame rate. Only the bundled scene, page and Three.js module are served to the page. Browser requests to other addresses are aborted. Existing index.html scenes still use HyperFrames.

External runtimes are trusted programs, not a security boundary. HyperFrames receives telemetry and update opt-outs. These flags do not guarantee that every external tool or scene stays offline. Provision packages before offline work and use OS network isolation when required. Missing engines remain optional. See [routing](PHASE1.md) for preparing equivalent fallback assets.
