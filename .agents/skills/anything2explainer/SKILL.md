---
name: anything2explainer
description: Use the privately installed Anything2explainer toolkit when explicitly selected for a permitted project. This is a studio launcher adapter, not a bundled copy of the upstream noncommercial toolkit. Check its separate terms before commercial work.
---

# Anything2explainer studio adapter

This file is original studio guidance. The upstream toolkit is downloaded separately into `.cache/motion/anything2explainer/` and keeps its own licence. Read [STUDIO.md](STUDIO.md) and the root `docs/OPTIONAL_ENGINES.md` before use.

1. Use this route only when specifically selected. Cinematic-film remains the documentary default.
2. Use `tools/motion.ps1` on Windows or `bash tools/motion.sh` on macOS/Linux. `setup-optional anything` prepares the local template; `new-optional anything .cache/motion/<project>` creates editable source without overwriting existing work.
3. Read the upstream source skill and references in the reviewed cache location recorded in `tools/motion-sources.json` for its authoring format. Follow the user's existing creative and narration preferences over sample defaults.
4. For English narration, `anything <project> narrate` uses local Kokoro ONNX, `af_heart`, speed 0.90. No cloud TTS is selected.
5. Use `anything <project> compositions src/index.ts`, then the matching `still` or `render` command. Inspect delivered frames and decode the MP4 before delivery. The initial template is a scaffold; research, script and animated shots must be authored for real work.
6. Keep copied toolkit code, bundled fonts, generated audio and renders under the ignored cache. Do not copy them into the public MIT source tree or publish automatically.
7. Setup does not grant commercial rights. The upstream PolyForm Noncommercial licence and author notice require prior authorization for commercial toolkit use. Until such authorization is supplied, use the studio's other renderers for channel production.
