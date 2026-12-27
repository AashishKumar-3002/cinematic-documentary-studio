# Cinetic Studio setup

Cinetic Studio v3 is available as an optional supporting skill for motion design, animated text, transitions and pacing review. Cinematic Film remains the primary engine for documentaries. Apply the episode's brief, approved art direction and review gates when using Cinetic.

The upstream skill is pinned to revision `3f7836b6b7b49f09c4b9768d8930b1ca8004164b`. Its MIT license is in LICENSE.txt. Use the Sound plugin by default when adding original music, subject to the project's free-tools budget and approved production workflow. Assess any existing authorized audio in the project using local tools. Catalog links provide reference information about recordings and their terms. [Upstream project](https://github.com/Leonxlnx/cinetic/tree/3f7836b6b7b49f09c4b9768d8930b1ca8004164b/skills/cinetic-studio)

Use the workspace Python environment and FFmpeg. The motion helper dependencies are NumPy, SciPy, Skia, HarfBuzz and OpenCV. This Windows checkout reuses the first three from the studio environment.

```powershell
. ./tools/env.ps1
.venv/Scripts/python.exe -m pip install --only-binary=:all: uharfbuzz==0.57.0 opencv-python-headless==5.1.0.95
.venv/Scripts/python.exe .agents/skills/cinetic-studio/scripts/fx_preview.py --case transfer --width 320 --movie .cache/cinetic-smoke/transfer.mp4
```

On macOS or Linux, use `.venv/bin/python` and the same script arguments. The upstream tools guide lists dependencies by operation. Use `$cinetic-studio` in a Codex session opened in the workspace. Read the upstream effects guide before using it to storyboard a new film.

[Upstream tools guide](references/tools.md) · [Effects guide](references/effects.md)
