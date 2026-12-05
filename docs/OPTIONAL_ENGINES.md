# Private Paint MV and Anything2explainer setup

Both runtimes are installed locally and have passed render checks. The downloadable engines, copied projects, fonts, dependencies and generated output stay under **`.cache/motion/`**, which Git ignores. The public repository contains the studio launchers, source pins and MIT skill guidance/adapter only.

Run the core and motion setup first. Then, on Windows:

```powershell
./tools/motion.ps1 setup-optional both
./tools/motion.ps1 doctor
```

From bash or zsh on macOS/Linux:

```sh
bash tools/motion.sh setup-optional both
bash tools/motion.sh doctor
```

You can replace `both` with `paint` or `anything`. Re-running setup preserves the prepared runtimes and does not reinstall them unnecessarily. Fresh installations require internet access, Node 22.12+, Git, the existing core Python environment and the motion runtime. No paid service or account is configured.

## Paint MV

The installer fetches selected source files from the exact PDoomVideo revision pinned in `tools/optional_motion.py`. It stores the originals and their SHA256 hashes, applies paint-mv's supplied template patch privately, then installs the template's locked p5/p5.brush/Puppeteer dependencies in a separate runtime. The original song is not downloaded.

```powershell
./tools/motion.ps1 new-optional paint .cache/motion/my-painted-video --audio path/to/my-audio.wav
./tools/motion.ps1 paint .cache/motion/my-painted-video --stills=0.5 --out=out/check
./tools/motion.ps1 paint .cache/motion/my-painted-video --clip=0:5 --out=out/check.mp4
```

The supplied audio must be at least five seconds for upstream beat analysis. The initial scene is an intentional placeholder; author the storyboard, characters and chapter code before rendering a real film. Use your own licensed song/audio. To add timed lyrics during initialization, use the underlying `new_project.mjs` with `--lyrics` and `--no-install`, keeping the destination under `.cache/motion/`, then install its declared dependencies there.

The launcher selects the cached browser. If GPU rendering fails, add `--angle=swiftshader` for software rendering; that route is slow. Stills/contact sheets, clips, resumable `--frames` and `--encode` use the upstream renderer. The original chapter examples and storyboard are available at `.cache/motion/paint-mv/upstream/` for inspection.

## Anything2explainer

The installer checks out the reviewed upstream revision when needed, keeps its licence and fonts in the private cache, and typechecks its actual Remotion template. The studio uses the matching 4.0.507 runtime, including `@remotion/media`.

```powershell
./tools/motion.ps1 new-optional anything .cache/motion/my-explainer
# Edit script/narration.txt, src/config.ts and the shot groups in that project.
./tools/motion.ps1 anything .cache/motion/my-explainer narrate
./tools/motion.ps1 anything .cache/motion/my-explainer compositions src/index.ts
./tools/motion.ps1 anything .cache/motion/my-explainer still src/index.ts Video out/check.png --frame 100
./tools/motion.ps1 anything .cache/motion/my-explainer render src/index.ts Video out/video.mp4 --concurrency 2
```

English starter narration is supplied for setup. The narration launcher explicitly selects **local Kokoro ONNX, `af_heart`, speed 0.90**, using the already installed models. Python UTF-8 mode avoids Windows encoding failures in the upstream output scripts. No cloud TTS engine is selected. Generated timing/subtitles are placed in the upstream template's expected files.

Read the original upstream skill/references in `.cache/skill-review/anything2explainer/` on the original workstation, or `.cache/motion/sources/anything2explainer/` after a fresh download, for its complete authoring workflow. A fresh project is a scaffold, not a complete researched explainer.

## Terms remain separate from setup

Anything2explainer's [licence](https://github.com/Vincentwei1021/anything2explainer/blob/main/LICENSE) requires the author's prior authorization for commercial toolkit use. Its locally tested installation is available for permitted use; use the studio's other renderers for commercial channel production unless that authorization is supplied.

Paint-mv's MIT licence explicitly excludes the downloaded PDoomVideo engine. No licence file was present at that engine's pinned revision. The private installation does not claim to grant commercial-use or redistribution rights to its source or original characters. Keep that source out of the public repo and clarify reuse rights before using it commercially or redistributing it.

## Verified on 6 December 2026

- Windows: Paint initialized from a synthetic 12-second click track, rendered a visible textured placeholder still and a **0.5-second, 1920×1080, 24 fps H.264/AAC MP4** through software WebGL. The MP4 decoded cleanly. A warning from the software GPU did not prevent output. This proves the rendering path, not finished chapter art.
- Windows: Anything2explainer's actual template passed TypeScript checks; the local ONNX adapter generated **6.3 seconds of English `af_heart` speech** and wrote its timing/subtitle files; a **60-frame, 1280×720, 30 fps H.264/AAC excerpt** rendered and decoded cleanly.
- Re-running `setup-optional both` reused both installed runtimes.
- No original song, paid narration, account setup, publishing or Lake Nyos re-render was used. Full macOS/Linux engine rendering has not been tested.
