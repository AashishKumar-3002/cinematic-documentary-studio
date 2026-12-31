# Universal Video Generation Bible

See [Local cinema](CINEMA.md) for photographic planning, reusable sets, layered footage, grading and review.

Start in chat with a chapter, a rough prompt, a script or a reference. The agent reads the material, recommends a direction, explains the choices in ordinary language and connects the production skills. Try “A woman answers her dead father's intercom call. I want a short animated drama. Stay with her and keep the visitor unseen. Choose the look.” A useful follow-up would be whether the caller sounds familiar or slightly wrong. Lens choice can stay with the director.

## Ways in

- **Workspace dashboard** — Run `python studio.py dashboard`. The local workspace includes project creation, skill selection, review status, recorded usage, runtime discovery and a browser image sequence exporter. The custom workflow accepts additional skills through repeated selections or one CLI argument such as `--set "skills=hyperframes threejs-scene"`.

- **Conversation** — [Content studio](../.agents/skills/content-studio/SKILL.md) routes creative work to [Video director](../.agents/skills/video-director/SKILL.md). Open the repo in your agent. Other agent installations can refresh their local bridges with `python studio.py install --agent claude --pack director` using their agent name. The agent handles reading, interpretation, scriptwriting, specialist selection and shot design.
- **Offline desk** — Run `python studio.py bible --html`, then open the printed path. Pick a studio or leave it to the agent. The form prepares an editable request to copy into chat. The sample link opens a three-shot review without a project. Form contents stay in memory and disappear on reload. Rebuild after updating the library.
- **Command line** — Python 3.11+, no dependencies for these commands. The `studio.py direct` intake collects choices and checks structured work. It has no language model or renderer built in. Passing a chapter alone opens intake. An agent or human supplies interpretation and creative choices.

```sh
python studio.py bible
python studio.py bible anime
python studio.py bible move
python studio.py bible "negative space"
python studio.py direct --prompt "A voice from the empty apartment"
python studio.py direct --file chapter.txt --studio anime --format short-form
python studio.py direct night-call --file chapter.txt --studio anime --format short-form --set "angle=Stay with Mira. Never show the visitor." --set style=realist-anime --set aspect=9:16 --set genre=horror --set tempo=slow-burn --set duration=8s --create
python studio.py status night-call
```

Use a new slug for creation. Preview does not write files. Only pass `--create` after resolving the studio, format and dramatic angle. Existing slugs are protected. Use UTF-8 text for file input. Use `--file` for private source material to keep it out of command history. Raw input goes to the project's ignored private/source.txt. Check all derived files before sharing. Brief, script, plan and review files can contain private information and are ordinary project source.

Settings accept `style genre color tempo aspect fps language angle destination duration audience avoid sound series intent`. The intake angle is a story decision. Shot camera angles are separate. Use library IDs to include guidance automatically or provide a custom description. Resolve any source-dependent values before export. Duration is a creative target. Integer frame counts determine actual duration. Choose runtime, canvas and destination independently.

## Phase 3 — Direct a short sequence

Use `video.py direct` when the story beats are ready. Start with a plan to check the camera, performance and timing before using the GPU. Run these examples from the repository root in the local video environment. Rehearsal and assembly need Pillow, NumPy, FFmpeg and FFprobe. Give each run a fresh output folder.

```sh
python video.py direct --prompt "A watchmaker opens a case. She points at the dial." --studio documentary --out output/watch
python video.py direct --file generation/examples/rooftop.txt --studio anime --animatic --out output/rooftop
```

Open `storyboard.html` for the printable plan. The director also saves the timing and choices in `storyboard.json` and the editable sequence in `plan.json`. The silent animatic uses a single stand-in robot on a rooftop to rehearse framing, gesture and pacing for any story. Its separate plan lives in `blocking/plan.json`. Successful renders produce `edit/master.mp4` and a self-contained `contact-sheet.html` with frames from the selected takes.

- Use one action per nonempty line in a UTF-8 file for exact shot boundaries. A single paragraph splits at sentence breaks and before “then” after a comma. The offline rules use mostly English cues. Review ambiguous pronouns and specify shared appearance and location with `--context`.
- Choose a recipe with `--studio` from `python studio.py bible`. Override its look with `--style`. Use `--transition cuts` for separate shots or `--transition follow` for continuous action. A continuation shares one frame with its predecessor. Durations are measured at 24 fps.
- Optional `--planner-model auto` or an installed Ollama tag sends the beats to the local Ollama service for constrained shot choices. An invalid response stops planning. The default rules need no service.
- Use `--image opening.png` for the opening reference or `--clip 2=detail.mp4` to supply a local 24 fps shot. Repeat the clip option for more shots. The director copies supplied material into the output folder. Treat the entire folder as private.

### Render approved material

Use the [local video workflow](LOCAL_VIDEO.md) to set up and benchmark compatible models first. The sequence workflow uses local pins and capacity checks. Shots without footage, an opening reference or a continuation need a generated keyframe draft. The printed take budget excludes benchmarks and lists drafts separately. An all-footage sequence needs no generative model.

```sh
python video.py direct --file generation/examples/rooftop.txt --studio anime --render --wait 3600 --out output/rooftop-render
```

To use the exact plan you inspected or edited, run the saved sequence directly. This also avoids repeating optional model planning. For example, after the rooftop rehearsal run

```sh
python video.py sequence output/rooftop/plan.json --out output/rooftop/ai-takes --assemble output/rooftop/ai-edit --max-renders 1 --wait 3600
```

By default the director allows one new take per generated shot. Use `--bits 4` only for a compatible setup. If review stops a render, inspect `takes/sequence.json` and the flagged take. Resume with `video.py sequence` using the same plan and takes folder. Use `--review-only` to check existing output without new generation. Review story fidelity and motion yourself before release. Project script approval and final release checks still apply.

## Phase 4 — Character and world continuity

Add `--world` to `video.py direct` to keep a cast, locations and props across cuts. Existing commands work unchanged. The example below runs locally with the stand-in robot. Its boxes are measured for the rehearsal camera angles. For a different render, choose boxes on its own opening images.

```sh
python video.py direct --file generation/examples/rooftop.txt --studio anime --world generation/examples/rooftop.world.json --animatic --out output/phase4
```

Check `contact-sheet.html` for the selected frames, expected states, first reference shot and peak error per tracked feature. The rehearsal uses the same proxy stage as Phase 3. A world file guides the prompts and checks the footage. Designing a different rehearsal character still requires changing the rig.

### Define the world once

For your own sequence, begin with descriptions and initial state. Save a file like this as `pier.json`. One action per line makes the IDs predictable.

```json
{
  "version": 1,
  "entities": {
    "lin": {
      "kind": "character",
      "description": "Lin has a black bob and round silver glasses",
      "state": {"coat": "red", "mood": "calm", "hand": "holding a watch"}
    },
    "watch": {"kind": "prop", "description": "Brass pocket watch with a cracked dial"},
    "pier": {"kind": "location", "description": "Blue timber pier at dawn"}
  },
  "shots": {
    "shot-002": {"present": ["watch"]},
    "shot-003": {"match_from": "shot-001", "changes": {"lin": {"mood": "alarmed"}}}
  }
}
```

```sh
python video.py direct --prompt "Lin walks onto the pier. The watch stops. Lin looks up." --transition cuts --world pier.json --out output/pier
```

- The saved `plan.json` embeds the world. Handwritten sequences can put this same object in the top-level `world` field. Use the actual shot IDs in `shots`. The director validates all IDs, state changes and inputs before rendering.
- Each shot defaults to all entities present. Set `present` to the visible IDs for that shot. Changes take effect at the start of the specified shot and persist even through absences. They can update declared state fields only. Descriptions and current states guide the keyframe draft and the motion prompt. A change of mood or hand position is a direction, without automatic semantic verification.
- For a return to a familiar composition, `match_from` takes the last frame of an earlier accepted shot with the same visible entities. The shot keeps its full duration. Use this when the earlier pose and wardrobe are appropriate at the start. For uninterrupted motion, use a continuation instead. A matched cut supplies its own reference and cannot also take a clip, draft, image or continuation.
- To generate approved material, use the saved sequence command above with the new plan and output folders. Or run `direct` in a fresh directory with `--render --max-renders 2`. A budget of two allows one retry per generated shot. Supplied footage is never regenerated.

### Check visible details

Add a `features` object to an entity for visual checks. For example, a front-facing camera might use these normalized left, top, right and bottom coordinates on its uncropped reference.

```json
{
  "features": {
    "glasses": {"box": [0.41, 0.18, 0.56, 0.27]},
    "lapel": {"box": [0.36, 0.40, 0.48, 0.57], "variant_by": "coat", "max_error": 32}
  }
}
```

- Use stable visible details. A hand across glasses can trigger a false alarm. Override a box at a new angle with `"boxes": {"lin": {"glasses": [0.22, 0.20, 0.34, 0.29]}}` inside a shot cue. Set a feature's box to `null` for a shot where it is hidden. The combined limit is 16 regions per shot. No boxes means description and state guidance only.
- The first passing take for each feature establishes a fixed reference. A failed first take blocks dependent checks. Each variant of a declared field such as coat colour can have a separate baseline. Returning to the red coat reuses its original reference. Confirm the first approved look visually.
- The local check compares 8×8 colour and edge layouts on tracked crops. It allows one cell of alignment error and flags sustained mismatches as `world_drift:<entity>--<feature>`. This is a visual heuristic. Similar-looking replacements may pass, and lighting or perspective changes may fail. Use the existing pose checks for joint motion. Inspect the clip for facial identity, proportions and acting.
- On a failure, inspect the indicated `review.json` and the rejected preview. The retry uses a new seed and a consistency cue within the take budget. Fix a wrong opening reference before spending more attempts. Use `--review-only` on the original sequence and takes folder after correcting review boxes. Changed prompts or source images require a matching new take.
- After a pass, `takes/sequence.json` names the exported `world_file` alongside it. Supply that file to the next episode with `--world`. It contains final declared states and compact visual signatures. Add the next shot cues and update framing as needed. Keep rehearsal references separate from final footage. These files contain private story and appearance data.

## Phase 5 — Audio and performance direction

Use `--audio` to direct speech, expressions, captions, ambience, effects and music. The default stays offline. Existing commands without this option retain their original sound behaviour.

```sh
python video.py direct --file generation/examples/rooftop.txt --studio anime --world generation/examples/rooftop.world.json --audio generation/examples/rooftop.audio.json --animatic --out output/phase5
```

This rehearsal uses a speaking robot and an off-screen radio operator. Open `edit/master.mp4` and load `edit/captions.srt` to see the dialogue. Inspect `contact-sheet.html` for timing and speaker cues, and `edit/mix.json` for the measured sample count, peak before AAC encoding and frames with background ducking. The example synthesizes rain, train noise and radio clicks locally. Its duration depends on the installed voice.

### What moves with the dialogue

The rehearsal rig drives one visible actor's mouth, eyelids, brows and facial expression. Off-screen lines leave its mouth alone. For generated footage, the director adds the lead's words, timing and emotion to the video motion prompt. The final edit dubs the prepared voices. Inspect lip alignment before release. Imported footage and completed model frames retain their original facial motion. A remix changes sound and subtitles only.

### Write an audio direction file

Use the IDs in the storyboard. This example assumes you supply a recording and a music file under `sound/` next to your JSON. Use local files you have permission to use. Omit any tracks you do not need.

```json
{
  "version": 1,
  "voices": {
    "lin": {"pitch": 1.03, "speed": 0.98},
    "operator": {}
  },
  "lead": "lin",
  "sync": "auto",
  "lines": [
    {"shot": "shot-001", "speaker": "operator", "recording": "sound/call.wav", "text": "Do you hear it?"},
    {"shot": "shot-002", "at": 4, "speaker": "lin", "emotion": "worried", "text": "It's getting closer."}
  ],
  "tracks": [
    {"bus": "ambience", "effect": "rain", "db": -18},
    {"bus": "music", "file": "sound/theme.flac", "db": -19, "loop": true}
  ],
  "duck_db": -10
}
```

- See [Neural voice setup](NEURAL-VOICE.md) for aligned Piper voices, reusable casts, optional Qwen delivery and separate lip-sync previews for generated or imported footage.
- `lead` defaults to the first voice. Use `null` for narration only. With a world file, the lead must be present in the shots where they speak.
- A line needs a shot, speaker and caption text. Omit `recording` to synthesize it. Declare lines in speaking order within a shot. The default gap is three frames. Overlap is rejected. `at` counts 24 fps frames from the first retained frame of the shot. Continuations share one frame. The exported captions use the final edit clock.
- The director measures the voice before video generation. It extends flexible shots to an 8k+1 length as needed. Imported clips and explicit `--frames` are fixed. Split long dialogue across shots if it exceeds model or memory limits.
- Choose neutral, happy, surprised, angry, worried, tired or focused. These cues adjust the rig expression and synthetic pitch and pace. Recordings preserve the actor's delivery. Use a voice recording for precise acting.
- The default voice engine uses macOS `say`, Windows PowerShell System.Speech, FFmpeg with Flite, or eSpeak NG according to availability. For repeatable voices specify a local engine and name in each profile, for example `{"engine":"say","name":"Samantha"}` if installed. Supported engine IDs are `say`, `sapi`, `flite`, `espeak-ng` and `piper`. The Piper name is a relative ONNX path with its adjacent ONNX.json file. Omitting it selects the studio's installed Piper voice. No engine or model is downloaded. Keep the same voice profiles for later episodes.
- `sync` defaults to `auto`. It prefers available neural alignments, then Rhubarb on PATH, then mouth shapes estimated from sound. Select `estimated` or `rhubarb` explicitly to pin this behaviour. A line can point `cues` to local Rhubarb JSON with mouthCues in seconds relative to the final line WAV. Estimates do not identify exact phonemes.
- Tracks use a music, ambience or effect bus. Supply `file` or a built-in `effect` of rain, train or click. Use `shot` and `at` to position a sound and `frames` for its length. Without a shot, offsets are relative to the edit. Track lengths default to the remaining shot or edit. Local files play once unless loop is true. No music is fetched or composed.
- `db` trims an individual line or track. With dialogue, original clip audio is muted by default to prevent double voices. Use `"source_db": -12` to retain it at a lower level. Without dialogue, the source is retained unless explicitly set to null. Background levels dip during speech, then recover. The mixer limits the peak before AAC encoding and writes 2,000 stereo sample pairs per retained frame at 48 kHz.

### Reuse a performance

Omit both render flags on `direct` to prepare local sound and the shot plan only. The `audio/` folder contains the WAV stems, timing and mouth cues. Keep it with the private story. Resume a prepared generated plan or remix already approved takes with a fresh output folder.

```sh
python video.py sequence output/story/plan.json --audio output/story/audio --out output/story/takes --assemble output/story/edit --wait 3600
python video.py assemble output/phase5/takes --audio output/phase5/audio --out output/radio-remix
```

The second command reuses the measured voices. To replace them, pass a new audio JSON to `assemble --audio`. That exports a separate performance alongside the remix. Its dialogue must fit the existing edit. Rerun `direct --animatic` for new mouth animation after changing dialogue. A failed visual review prevents master export.

## Navigation

| Need | Source of truth |
| --- | --- |
| Pick the job | [Studio recipes](../hub/director/studios.json) carry creative questions, options, defaults, story structure, specialist skills and proof tests. |
| Choose a technique | [Craft library](../hub/director/craft.tsv) groups shot size, angle, lens, focus, movement, composition, blocking, light, exposure, scene, genre, style, color, tempo, acting, animation, edit, sound and delivery. Search by category, ID or a word in the guidance. |
| Adapt and produce | [Directed workflow](../workflows/directed.md) covers story, cast, set, props, performance, lighting, coverage, taking notes and finishing. Use [anime fiction](../workflows/anime-fiction.md) for animation paths. |
| Choose an engine | [Capability map](CAPABILITIES.md) and [runtime setup](SETUP.md). Use cinematic-film for documentaries. Keep video-director for the creative handoffs. |
| Inspect the contract | [Worked plan](../hub/director/example.json), [CLI implementation](../tools/director.py) and [regression tests](../tests/production/test_director.py). |

Studios combine. For a vertical anime ghost series start with anime, borrow drama's knowledge gap and use shorts for the phone check. For an archival documentary, preserve evidence rules even when animating a reconstruction. Specialist skills are candidates selected by the agent. A recipe never launches them all.

## Handoffs and verification

The project scaffold includes brief.md, script.md, editorial-review.md, assets.csv, claims.csv, beats.csv and project.json. Update these as the idea develops. Maintain the source-of-truth decisions in the brief and the production settings in production.json. Keep the two consistent. Record reviews with the existing [production engine](../workflows/production-engine.md).

```sh
python studio.py gate night-call script submit --version v1 --artifact script.md
```

After the user's actual decision, record it through `gate` with the version and their feedback. Directed script submissions automatically include brief.md and script.md. After script approval the agent authors production.json. The example illustrates the shape only. Never replace a different story with its contents.

| Field | Contract |
| --- | --- |
| spec | Text settings including style, genre, color, tempo, language, angle, aspect and fps. Use a rational rate such as 24000/1001 where appropriate. |
| canon | Stable IDs mapped to reference descriptions and versions. Link assets.csv entries and preserve identity, geography and condition across shots. |
| frames | Total positive integer timeline frames. A single continuous picture track begins at frame zero. Plan overlaps, audio tails and composites inside shots. |
| shots | Ordered objects with unique id, scene, purpose, first, action, last, blocking, light, sound, edit and avoid. All are text. |
| in, cue, out | Absolute integer frames. In is inclusive, out exclusive. The cue is a frame inside the shot. No gaps or overlaps. Split a complex shot into beats while maintaining a continuous camera description. |
| camera | Text values for size, angle, lens, move, focus and path. Give physical details and motivation in path, including height, speed and landing. |
| enter, exit | Same set of visible reference IDs in both, with text state. Use values like “offscreen left” at entrances. Last exit must match the next use, even after a cutaway. Document intentional changes in bridge. This checks literal state, not the actual pixels. |
| optional | line requires voice and anchor. Other text fields include claims, text, source_time, performance and bridge. Put more detailed timing and layers in beats.csv or the native edit. |

```sh
python studio.py shots night-call
python studio.py shots night-call --export
python studio.py queue
```

Validation can run offline. Export requires current script approval. It writes direction.csv, build/packets.json and build/review.html. The packets separate reference locks, first-frame composition, timed motion, exclusions, audio and edit. The review page lets you inspect planned frame ranges, jump to cues and compare a selected local video. Browser seeking is approximate. Verify critical frames in the actual decoded export. A passing check cannot establish performance, historical accuracy, licence coverage, visual continuity or editorial quality.

Keep production.json authoritative for generated CSV columns. Manual CSV changes block regeneration until reconciled and moved aside. Follow [Offline production](LOCAL_CUT.md) for the delivery settings, takes, proof and local assembly. Directed final cuts require a current export, reviewed takes and matching master. Older directed cuts without this evidence become stale. Projects without a director keep their existing gates.

## Spend effort where it changes the film

| Need | First local attempt | Escalate only when |
| --- | --- | --- |
| Camera, timing, blocking | A marked floor, proxy figures and camera in Three.js or Blender. Compare entrance, contact and exit. | The path and performance work but final detail is beyond local assets. |
| Dialogue or acting | Scratch performance, phoneme marks, drawn poses or a tested deforming rig. | The hardest face or body movement still fails after staging and pose revisions. |
| Titles, interfaces, graphs, maps | HyperFrames, Remotion or direct compositing with real text. | A specific unsupported plate or effect is essential. |
| Editing and delivery | Work from approved takes, local FFmpeg, captions and sound checks. | Identify the exact missing capability before selecting another service. |

Use free local routes. If a tool is missing, identify a local alternative that preserves the action or report the gap. Never silently downgrade a shot to a hold. No generation service, account or model download is required for local assembly.

## Design references

These are design references, with original guidance and code in this repo. No external app, prompt collection, credentials or model weights are bundled.

- [LABS video](https://youtu.be/8DVWyRjdcXA) influenced the blockout, reference sheets and timed shot packets. Review the staging around 1:06, sheets around 5:31 and shot planning around 6:44–7:25. Check a contact through its approach and aftermath.
- [Open-Higgsfield](https://github.com/synvia-corp/Open-Higgsfield) and [Backlot](https://github.com/Arfolomew/backlot) informed studio selection and editable controls. [Openfield](https://github.com/wexloops/openfield) and [EasyComfee](https://github.com/sintetizacom/easycomfee) informed proxy staging, references and repeatable takes.
- [Everything AI Filmmaking](https://github.com/MRCalderon3D/everything-ai-filmmaking) informed canon and continuity. [DirectorSKILL](https://github.com/wuwangzhang1216/DirectorSKILL) informed the progression from shot design to edit. [Cinema Skills](https://github.com/DenisHumen/cinema-skills) informed stable shot IDs and discipline handoffs.
- [FXI Camera Moves](https://github.com/fueledximagination/fxi-camera-moves) informed camera paths with defined endpoints. [Columbia Film Language Glossary](https://filmglossary.ccnmtl.columbia.edu/term/180-degree-rule/) explains screen direction. [W3C accessible media](https://www.w3.org/WAI/media/av/) supports planning access from scripting through delivery.
- [fal skills catalogue](https://github.com/fal-ai-community/skills) includes cinematography, storytelling, commercial, marketing and UGC workflows. [Awesome AI Video Prompts](https://github.com/uniqaiapp/awesome-ai-video-prompts) and [Awesome Genmedia Skills](https://github.com/awesome-genmedia/skills) informed the separation of creative intent from provider-specific controls.

## Maintaining the library

Add a studio with defaults, a question, options, beats, proof, an existing workflow and known skill IDs. Add techniques as one TSV row with a unique category and ID pair and an actionable direction. Run `python studio.py doctor`, `python -m unittest tests.production.test_director` and rebuild the desk. For the complete suite use the project virtual environment and `python -m unittest discover -s tests -t .`.
