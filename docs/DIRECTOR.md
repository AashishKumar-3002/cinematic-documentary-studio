# Universal Video Generation Bible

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

## Navigation

| Need | Source of truth |
| --- | --- |
| Pick the job | [Studio recipes](../hub/director/studios.json) carry creative questions, options, defaults, story structure, specialist skills and proof tests. |
| Choose a technique | [Craft library](../hub/director/craft.tsv) groups shot size, angle, lens, focus, movement, composition, blocking, light, exposure, scene, genre, style, color, tempo, acting, animation, edit, sound and delivery. Search by category, ID or a word in the guidance. |
| Adapt and produce | [Directed workflow](../workflows/directed.md) covers story, cast, set, props, performance, lighting, coverage, taking notes and finishing. Use [anime fiction](../workflows/anime-fiction.md) for animation paths. |
| Choose an engine | [Capability map](CAPABILITIES.md) and [runtime setup](SETUP.md). Use cinematic-film for documentaries. Keep video-director for the creative handoffs. |
| Inspect the contract | [Worked plan](../hub/director/example.json), [CLI implementation](../tools/director.py) and [regression tests](../tools/tests/test_director.py). |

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

Add a studio with defaults, a question, options, beats, proof, an existing workflow and known skill IDs. Add techniques as one TSV row with a unique category and ID pair and an actionable direction. Run `python studio.py doctor`, `python -m unittest tools.tests.test_director` and rebuild the desk. For the complete suite use the project virtual environment and `python -m unittest discover -s tools/tests`.
