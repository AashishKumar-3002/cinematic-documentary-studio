---
name: lemo-opuscar
description: Select and apply optional Lemo-Opuscar film styles through the privately installed library. Use when the user names Lemo/Opuscar, asks to browse its style catalogue, or chooses one of its treatments. Cinematic-film remains the default documentary workflow.
---

# Lemo-Opuscar studio adapter

This is original studio guidance; it does not bundle the upstream style documents. Read [STUDIO.md](STUDIO.md) and root `docs/CREATIVE_TOOLS.md`.

1. Locate the pinned library through `tools/creative.py status`. `tools/creative.ps1 setup lemo` or `bash tools/creative.sh setup lemo` installs its local core dependencies. Do not use the upstream shell setup's default home-directory installation or automatic branch updates.
2. For a selected style, read the private library's `styles/<slug>/STYLE.md`, then the relevant directing/technique guidance. Use the studio's saved English narration, free baseline and project-local directories. Do not repeat questions the user has already answered or choices they delegated.
3. Start from the user's subject and research. Style demos teach techniques; they are not a script, proof of historical facts, or a template story to copy. Keep highlights, circles, reveals and sound aligned to the narration.
4. Use `creative ... lemo core/render/still.mjs <absolute-project-path> <seconds>` for deterministic preview frames, then `core/render/video.mjs` for export. The project supplies `index.html`, `window.READY`, `window.render(t)` and `window.DUR`; read the private library's `core/README.md` for this contract.
5. Use `lemo-python <core-script.py> ...` for the shared local audio/image environment. Retain the existing studio Kokoro voice workflow; voice/music/model/image-generator tiers are optional and may have extra prerequisites. Do not enable paid services automatically.
6. Inspect the actual decoded export and record factual/media sources. Keep personal style additions under the workspace cache or project, rather than the home-directory path in upstream examples.
7. Preserve the upstream mixed licences. Its additional docs permission covers making your own films, including commercial films; it does not turn the style documents, demos or third-party assets into MIT material for public redistribution.
