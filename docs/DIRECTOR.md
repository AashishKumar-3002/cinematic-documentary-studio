# Universal Video Generation Bible

Start in chat with a chapter, a rough prompt, a script or a reference. The agent reads the material, recommends a direction, explains the choices in ordinary language and connects the production skills. Try “A woman answers her dead father's intercom call. I want a short animated drama. Stay with her and keep the visitor unseen. Choose the look.” A useful follow-up would be whether the caller sounds familiar or slightly wrong. Lens choice can stay with the director.

## Ways in

- **Workspace dashboard** — Run `python studio.py dashboard`. The local workspace includes project creation, skill selection, review status, recorded usage, runtime discovery and a browser image sequence exporter. The custom workflow accepts additional skills through repeated selections or one CLI argument such as `--set "skills=hyperframes threejs-scene"`.

- **Conversation** — [Content studio](../.agents/skills/content-studio/SKILL.md) routes creative work to [Video director](../.agents/skills/video-director/SKILL.md). Open the repo in your agent. Other agent installations can refresh their local bridges with `python studio.py install --agent claude --pack director` using their agent name. The agent handles reading, interpretation, scriptwriting, specialist selection and shot design.
- **Offline desk** — Run `python studio.py bible --html`, then open the printed path. Pick a studio or leave it to the agent. The form prepares an editable request to copy into chat. The sample link opens a three-shot review without a project. Form contents stay in memory and disappear on reload. Rebuild after updating the library.
- **Command line** — Python 3.11+, no dependencies for these commands. The CLI collects choices and checks structured work. It has no language model or renderer built in. Passing a chapter alone opens intake. An agent or human supplies interpretation and creative choices.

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

Keep production.json authoritative for generated CSV columns. Manual CSV changes block regeneration until reconciled and moved aside. Final-cut submissions require a current export and include the plan and CSV in addition to the cut. Submit the actual cut and any other material needed for review. Changes to tracked review inputs make dependent decisions stale. Recheck other dependencies such as changed reference images manually. Old projects retain the original gate behavior.

## Spend effort where it changes the film

| Need | First local attempt | Escalate only when |
| --- | --- | --- |
| Camera, timing, blocking | A marked floor, proxy figures and camera in Three.js or Blender. Compare entrance, contact and exit. | The path and performance work but final detail is beyond local assets. |
| Dialogue or acting | Scratch performance, phoneme marks, drawn poses or a tested deforming rig. | The hardest face or body movement still fails after staging and pose revisions. |
| Titles, interfaces, graphs, maps | HyperFrames, Remotion or direct compositing with real text. | A specific unsupported plate or effect is essential. |
| Editing and delivery | Work from approved takes, local FFmpeg, captions and sound checks. | Identify the exact missing capability before selecting another service. |

Paid or hosted generation is optional. Before connecting, check consent to upload, account limits, current cost, access and the smallest viable test. Record a cap and stop conditions. Translate only the fields a selected backend actually supports. Save input references, model/version, seed when available, settings and accepted take IDs. Never assume local inference is available or equal in quality. No model downloads, authentication, credits or service calls are part of these commands.

## Design references

These are design references, with original guidance and code in this repo. No external app, prompt collection, credentials or model weights are bundled.

- [LABS video](https://youtu.be/8DVWyRjdcXA) influenced the blockout, reference sheets and timed shot packets. Review the staging around 1:06, sheets around 5:31 and shot planning around 6:44–7:25. Check a contact through its approach and aftermath.
- [Open-Higgsfield](https://github.com/synvia-corp/Open-Higgsfield) and [Backlot](https://github.com/Arfolomew/backlot) informed studio selection and editable controls. [Openfield](https://github.com/wexloops/openfield) and [EasyComfee](https://github.com/sintetizacom/easycomfee) informed proxy staging, references and repeatable takes.
- [Everything AI Filmmaking](https://github.com/MRCalderon3D/everything-ai-filmmaking) informed canon and continuity. [DirectorSKILL](https://github.com/wuwangzhang1216/DirectorSKILL) informed the progression from shot design to edit. [Cinema Skills](https://github.com/DenisHumen/cinema-skills) informed stable shot IDs and discipline handoffs.
- [FXI Camera Moves](https://github.com/fueledximagination/fxi-camera-moves) informed camera paths with defined endpoints. [Columbia Film Language Glossary](https://filmglossary.ccnmtl.columbia.edu/term/180-degree-rule/) explains screen direction. [W3C accessible media](https://www.w3.org/WAI/media/av/) supports planning access from scripting through delivery.
- [fal skills catalogue](https://github.com/fal-ai-community/skills) includes cinematography, storytelling, commercial, marketing and UGC workflows. [Awesome AI Video Prompts](https://github.com/uniqaiapp/awesome-ai-video-prompts) and [Awesome Genmedia Skills](https://github.com/awesome-genmedia/skills) informed the separation of creative intent from provider-specific controls.

## Maintaining the library

Add a studio with defaults, a question, options, beats, proof, an existing workflow and known skill IDs. Add techniques as one TSV row with a unique category and ID pair and an actionable direction. Run `python studio.py doctor`, `python -m unittest tools.tests.test_director` and rebuild the desk. For the complete suite use the project virtual environment and `python -m unittest discover -s tools/tests`.
