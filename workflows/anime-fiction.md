# Anime-inspired fiction

Use this setup with the [short workflow](short.md) for original ghost stories and other character-led fiction. Keep each episode in its own studio project and reuse approved cast and set assets across episodes. [The Empty Seat](../projects/empty-seat/README.md) is the setup example.

## Sculta production path

Sculta (formerly Forma) builds reusable mesh assets and exports them as GLB. BoneDry adds rigs and motion and exports animated GLB. Jolteon lights and renders the shot, and FFmpeg assembles the output. Keep the settings, source assets and role of each engine in the episode handoff.

For Windows x64, use Windows PowerShell or PowerShell 7. The installer uses Sculta and BoneDry's native Windows releases. For Jolteon it requires an existing WSL Ubuntu with `rustup`, a C linker and curl in the login shell. The proof also uses Python 3 and FFmpeg inside Ubuntu. All three engines and the local Rust toolchain go under `.cache/forma/`.

```powershell
./tools/forma/setup-windows.ps1
./projects/empty-seat/forma/proof-windows.ps1
```

The proof saves the editable source exchange files, BoneDry contact sheet and five-second MP4 under `.cache/empty-seat/forma/`. The example samples BoneDry's rigid-motion tracks into static poses for Jolteon. A facial or skinned character needs a separate deformation test before using this handoff for a full episode. The ghost is a staged window layer. This allows the reveal to land on a specific frame.

The Jolteon build helper can run under Bash on Linux or macOS with curl, a Rust toolchain manager and the host linker. Use matching Sculta and BoneDry release archives there. The Windows launchers are the tested setup entry points. Packages and source licenses live upstream. [Sculta 0.5.1](https://github.com/wrong-nebula/sculta/releases/tag/v0.5.1) · [BoneDry 0.2.0](https://github.com/wrong-nebula/bonedry/releases/tag/v0.2.0) · [Pinned Jolteon source](https://github.com/wrong-nebula/jolteon/tree/69f0825a118a519257e09b38261cd80d39f4ec34)

## Blender production path

1. Draw or approve turnarounds, face expressions, material colors and outfits. Save one Blender collection per character and set. Link the same rig and materials into each episode.
2. Board the scene and record shot lengths, eyelines, entrances, dialogue and sound cues in `direction.csv`. Set the timeline cadence first and vary pose holds within it. Review a short animatic before refining the performance.
3. Light and render the shots in Blender. Keep reflections and reveals independently controllable. Edit and mix with the studio's FFmpeg workflow. Use Cinetic for cut and pacing review and Atmospheric Scene Direction for staging light, depth and reveals.
4. Review the exported cut for recognizable faces, spatial continuity, readable expressions and precise sound cues. Use the studio's script, final-cut and release sign-offs.

### Rebuild the Windows setup check

Use the Windows portable Blender 4.5 LTS from the official release. This checkout uses 4.5.15 under `.cache/blender/`. Blender on macOS or Linux can run the same Python source with `EMPTY_SEAT_OUTPUT` set to an ignored output directory. [Official Blender 4.5 LTS release](https://www.blender.org/releases/4-5/)

```powershell
$env:EMPTY_SEAT_OUTPUT = Join-Path $PWD '.cache/empty-seat'
& .cache/blender/blender-4.5.15-windows-x64/blender.exe --background --factory-startup --python-exit-code 1 --python projects/empty-seat/render_setup.py
```

Inspect `before.png` and `reveal.png` in that output directory. Open `window-proof.blend` for an editable scene.

## Optional Higgsfield look test

Resolve `/anime-studio` in a session with the Higgsfield connector. Keep approved cast, locations and props as recurring references. Use the shot plan for a short look test with an approved start image, a specific movement, and a clear end state. Review continuity against the character sheet. Bring approved exports into the same local edit. Record the provider, model, references, selected take and cost in the project handoff. Seek authorization before paid generation. [Higgsfield Anime Studio guide](https://higgsfield.ai/creator-hub/help-center/tools/how-do-i-use-anime-studio)
