# Motion integration verification

Verified locally on **6 December 2026**, Windows, Node 22.14.0, Python 3.11, the studio's existing FFmpeg and project-cached Chromium 1255. No paid API, upload or cloud render was used. The Lake Nyos film was not rebuilt.

| Check | Result |
| --- | --- |
| Optional runtime installation | Installed 288 packages under `tools/motion-runtime/node_modules`; versions recorded in its lockfile; root HTML dependencies untouched |
| Remotion | Studio-authored 60-frame, 1280×720, 30 fps insert rendered successfully; full FFmpeg decode passed; representative PNG inspected; starter TypeScript check passed |
| Whiteboard narration | Two English beats generated locally with Kokoro `af_heart`, speed 0.90; timing file used by the board |
| Whiteboard export | 1920×1080, 12 fps smoke MP4, AAC narration, SRT and thumbnail; approximately 3.55 seconds; full FFmpeg decode passed; thumbnail inspected |
| Offline equations | Local MathJax rendered seven math nodes for `E=mc²`; no external HTTP requests or browser script errors |
| Bang Motion capture | Upstream capture script exported all 30 frames of a studio-authored 0.5-second, 60 fps GSAP fixture; encoded MP4 decoded successfully |
| Paint helper tools | Synthetic 12-second click track analyzed at forced 120 BPM; two SRT lines converted to timed lyrics successfully; no separate engine fetched |
| Source and dependency boundaries | 28 skill folders/adapters represented in provenance manifest; downloaded Paint/Anything engines, installed packages, browsers and generated films are Git-ignored |
| Automated checks | 17 unit tests passed; 17 browser/paint helper Node scripts passed syntax checks; repository Python/JSON/publication checks passed |
| Unix checks | Bash launcher syntax and four motion integration unit tests passed under Ubuntu WSL |

Generated test media lives in ignored `output/motion-smoke/` and `.cache/motion-smoke/`, not in the repository distribution. The source fixtures are in `tools/motion-runtime/`.

These are integration smoke checks, not a finished episode review. No claim is made that all upstream demos, workbench/export modes, paid adapters or cloud plugins have been exercised. Full macOS/Linux rendering has not been tested. Paint and Anything2explainer subsequently passed private runtime checks recorded in [OPTIONAL_ENGINES.md](OPTIONAL_ENGINES.md); local installation does not grant commercial-use rights.

Useful checks after cloning and installing:

```powershell
./tools/motion.ps1 doctor
./.venv/Scripts/python.exe -m unittest discover -s tools/tests -v
./.research-venv/Scripts/python.exe tools/check_repository.py
```

The last command uses the optional Python 3.12 research environment to also parse Last30Days. Without it, the core Python checker explicitly defers that upstream syntax check. See [MOTION_TOOLS.md](MOTION_TOOLS.md) for creation, narration, capture and rendering commands.
