# Optional motion tools

The main documentary workflow stays **cinematic-film**. These additions provide optional inserts and production references, with project-local dependencies and no automatic account setup, publishing or paid generation calls.

## Inventory

| Requested repository | Installed location | Ready to use |
| --- | --- | --- |
| [make-the-film](https://github.com/JamesDimachkie/make-the-film) | `.agents/skills/make-the-film` | Film planning, workprints, sound/picture iteration and verification guidance |
| [video-shotcraft](https://github.com/Vincentwei1021/video-shotcraft) | `.agents/skills/video-shotcraft` | Shot cards, demo source, sound references and optional workbench/export source. Completed promos need their own media and dependencies. |
| [anything2explainer](https://github.com/Vincentwei1021/anything2explainer) | Studio adapter under `.agents/skills/anything2explainer`; actual template in `.cache/motion/anything2explainer` | Local setup, local narration and Remotion rendering; separate upstream terms |
| [bang-motion](https://github.com/bangtutorial/bang-motion) | `.agents/skills/bang-motion` | HTML/GSAP starters and deterministic browser capture; AE/Higgsfield routes remain optional |
| [claude-remotion-skill](https://github.com/haidrrrry/claude-remotion-skill) | `.agents/skills/remotion-motion-graphics` | Remotion reference patterns, themes, editable examples and local SFX scripts |
| [paint-mv-skills](https://github.com/lintsinghua/paint-mv-skills) | Four `paint-mv*` folders; private engine under `.cache/motion/paint-mv` | Guides, audio/lyrics helpers, project initialization, stills and video rendering |
| [handdrawn-explainer](https://github.com/sandeep-devarapalli/handdrawn-explainer) | `.agents/skills/handdrawn-explainer` | Editable whiteboards, English local Kokoro narration, preview HTML, MP4, SRT and thumbnail |

All seven sources are pinned to reviewed commits in [motion-sources.json](../tools/motion-sources.json). Skill discovery may require a new turn/session. Read each skill's `STUDIO.md` first. Some upstream guides are in Chinese or Indonesian; integration notes and launchers are in English.

## Install the optional runtime

Run the core setup first so Python, FFmpeg/FFprobe and Kokoro are available. This optional runtime requires **Node.js 22.12+** and npm. HyperFrames retains its separate prerequisite.

```powershell
./tools/motion.ps1 setup
./tools/motion.ps1 doctor
```

macOS/Linux, from bash or zsh:

```sh
bash tools/motion.sh setup
bash tools/motion.sh doctor
```

The launcher creates `tools/motion-runtime/node_modules`, uses the lockfile, and skips npm lifecycle scripts. It reuses a workspace Playwright browser or an installed Chrome/Chromium; if neither exists, setup downloads Chromium into `.cache/playwright`. Dependencies for the two browser skills are linked to this isolated runtime. It does not upgrade the root HyperFrames/Three.js installation or install global packages. Linux still needs the browser's native system libraries; setup never runs sudo or a system package installer.

Use `STUDIO_BROWSER_EXECUTABLE` to select an existing browser. Launchers set local npm, model, browser and temporary paths automatically. No API keys are required. Generated files belong in ignored `.cache/`, `output/`, or a project's ignored `out/`/`build/` directories.

## Remotion inserts

```powershell
./tools/motion.ps1 new remotion projects/my-motion-insert
./tools/motion.ps1 remotion projects/my-motion-insert compositions src/index.ts
./tools/motion.ps1 remotion projects/my-motion-insert still src/index.ts StudioInsert out/check.png --frame 40
./tools/motion.ps1 remotion projects/my-motion-insert render src/index.ts StudioInsert out/insert.mp4 --concurrency 2
```

Replace `./tools/motion.ps1` with `bash tools/motion.sh` on macOS/Linux. The small studio-authored starter is an installation check and editable starting point, not a finished documentary template. New projects share the installed runtime through a local link. If distributing one separately, install its declared dependencies there.

Use video-shotcraft's cards and exact demo implementations when choosing a technique. Upstream workbench/Ink Press templates target Remotion 4.0.484 and have separate package manifests; install those in a separate copied project if needed. The studio runtime uses 4.0.507 consistently. Original demo films, screenshots, music and font binaries are omitted; the gallery's remote previews remain useful. Existing product templates are not guaranteed to render without replacement assets. The workbench's automatic browser-open, social upload and showcase submission instructions do not authorize those actions here.

## Whiteboard inserts with the approved voice

```powershell
./tools/motion.ps1 new whiteboard projects/my-whiteboard
./tools/motion.ps1 handdrawn narrate projects/my-whiteboard/scene.json
./tools/motion.ps1 handdrawn build projects/my-whiteboard/scene.json --offline
./tools/motion.ps1 handdrawn render projects/my-whiteboard/build/preview.html --format wide --lang en --out projects/my-whiteboard/out
```

`scene.json` is editable source. Narration defaults to **local Kokoro, `af_heart`, speed 0.90**. Only English is connected to the local adapter. For silent timing checks, pass `--engine mock` to `narrate`. Other upstream engines are preserved but require explicit selection, credentials and budget authorization. Mock audio is a beep/silence placeholder, not narration.

`--offline` avoids Google Fonts and uses the locally installed MathJax when equations are present. System-font appearance varies across machines; package licensed fonts for final work. Without `--offline`, upstream preview pages request Google Fonts and CDN MathJax. Rendering is frame-driven and shares the local browser. Windows file URLs, module imports and FFmpeg concat paths have been adapted.

## Bang Motion

```powershell
./tools/motion.ps1 new bang projects/my-bang-insert
# Serve the checkout in another terminal, bound to loopback:
./.venv/Scripts/python.exe -m http.server 5178 --bind 127.0.0.1
./tools/motion.ps1 bang 'http://127.0.0.1:5178/projects/my-bang-insert/index.html?clean=1' output/bang-frames
```

On macOS/Linux use `.venv/bin/python` for the server. The upstream starter uses CDN libraries/fonts; replace them with locally served, licensed dependencies for offline final renders. The capture tool writes PNGs; encode them with the same FPS used during capture (default 60):

```sh
ffmpeg -framerate 60 -i output/bang-frames/f%05d.png -c:v libx264 -pix_fmt yuv420p -crf 18 output/bang.mp4
```

No After Effects installation or cloud bridge is needed for the browser route.

## Private Paint and Anything2explainer runtimes

The four paint skills and their supplied MIT licence are bundled. The separately fetched **JohnHeibel/PDoomVideo** engine at `dff37f6b154e21dc21d9f27509debb059c5e0206` is installed only in the ignored cache. Its downloaded files have a local checksum record; the studio applies paint-mv's supplied platform/song patch there. No original song is downloaded. Its separate reuse terms are not replaced by the skill's MIT licence. Installation, initialization and rendering commands are in [OPTIONAL_ENGINES.md](OPTIONAL_ENGINES.md).

Anything2explainer's [current licence](https://github.com/Vincentwei1021/anything2explainer/blob/main/LICENSE) says commercial toolkit use needs prior author authorization, including uses with an anticipated commercial application. The studio supplies an original MIT launcher adapter; the actual upstream template/fonts/licence stay in the ignored cache. The private runtime is installed and tested, but that does not authorize commercial channel production. Use the other studio renderers for that work unless author permission is supplied.

Remotion itself has a separate licence: its [current pricing/eligibility page](https://www.remotion.dev/docs/license/pricing) lists free commercial use for individuals and companies of up to three people, with terms applying. Larger organizations should check eligibility before adopting that optional renderer. The core cinematic-film route remains independent.

## Verification

Run `doctor` to inspect this machine. Source checks validate the pinned skill inventory and syntax; they do not call paid APIs or upload anything. Actual smoke-test results and platform limits are recorded in [MOTION_VERIFICATION.md](MOTION_VERIFICATION.md).
