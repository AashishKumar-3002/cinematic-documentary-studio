# Directed production

Use [video-director](../.agents/skills/video-director/SKILL.md) for intake and the [director guide](../docs/DIRECTOR.md) for the CLI. Use the existing [production engine](production-engine.md) for the queue, editorial decisions, delivery and learning. For a commissioned story start with the supplied material. Use opportunity research only when the brief calls for it.

## 1. Translate the material

Read the source through its ending. In brief.md record audience, duration, aspect, destination, audio language, must-keep lines, restrictions, available materials, intended feeling and the change by the end. Distinguish source facts, user decisions, suggestions and invented connective tissue. For a long chapter keep a beat map with source paragraph, external action, private thought, screen equivalent, keep/combine/drop and reason. Translate inner thoughts into behavior where possible. If the ending is unresolved offer two plausible versions and explain what each would cost emotionally.

| Starting material | First editorial question | Deciding test |
| --- | --- | --- |
| Ghost story | Who knows the danger first? | Can a viewer describe the normal rule before the violation? |
| Short drama | What is each person trying to get the other to do? | Can a silent viewer see control change hands? |
| Anime episode | Which gesture must feel alive? | Can you read the turn, weight and follow-through without effects? |
| Product or property | What comparison or route can we reproduce? | Would the real item or floor plan agree with the film? |
| Archive or reportage | What can the source actually prove? | Does the viewer know which images are evidence and which are illustrations? |
| Remix or localization | What is fixed across versions? | Does the longest translation fit the shot and preserve meaning? |

## 2. Lock the world before prompting

Maintain these records in the project. Keep reusable series material in a named, versioned folder. Resolve episodes against a specific version and carry the previous episode's final state into the next opening. Changes to history need an explicit story reason.

| Record | Decisions to preserve |
| --- | --- |
| Story | Point of view, chronology, world rules, what each person knows, recurring motif, promises and payoffs. |
| Cast | Stable ID, shape and proportions, age, wardrobe seams, handedness, range of expressions, neutral and extreme poses, voice register, pronunciation and consent. |
| Set | Overhead sketch, scale, thresholds, window side, light sources, travel vectors, axis, eye targets, background traffic and room sound. |
| Prop | Dimensions relative to hands, material, readable faces, grip points, condition, owners, contact and release. |
| Look | Hero frame, shadow shapes, edge quality, contrast, palette by role, highlight treatment, typography, grain, aspect and cadence. |
| Sources | Link IDs to assets.csv for reference files, licence, adaptation rights and credits. Keep evidence and illustration distinct. Use claims.csv for checkable assertions. |

Author the script, then reread as an editor without the treatment. Track lost logic, repeated exposition, weak lines, questionable claims and impossible visual demands. Read dialogue aloud with breaths. Revise and record the findings in editorial-review.md. Present the angle, script, sources, adaptations and open tradeoffs. **Pause for script sign-off.**

## 3. From performance to shots

1. Mark the precise beat that changes the viewer's understanding. Choose a master for spatial clarity, a closer view for a choice and an insert only if it carries information. Select one dominant action per shot. Use stable shot IDs across revisions.
2. Stage actors before moving the camera. Mark path, eyeline, height, hand, contact, reaction and final weight. For dialogue, record a scratch scene with room for overlap. For animated work key the weight-bearing poses, breakdowns and recoveries. Decide drawing holds separately from delivery fps. Animate mouth closures, blink rate, eyes and brow to thought changes. Preserve a readable silhouette through occlusion.
3. Choose optics by camera position and subject distance. Back up and lengthen the lens to retain face size while compressing apparent depth. A zoom from the same position changes framing alone. Specify lens convention, height, start/end marks, focal plane, aperture intent, speed curve, horizon and exit vector. A locked camera is a deliberate choice. Motivate movement with information, proximity or point of view.
4. Place key and negative fill relative to the set. Record source size, direction, contrast, temperature, practical motivation, falloff and time. Match reverses using the same physical source. Test dark skin, pale fabrics, reflections and windows together. Keep the focal value distinct even in grayscale.
5. Break each shot into entry, timed event and consequence. Mark a sound lead or tail, dialogue emphasis, room, Foley surface, silence and editorial overlap. Use multiple timed beats in beats.csv for longer holds. Put the primary cue in production.json. In a documentary align to recorded words. In a drama align to decisions and reactions.
6. Build a cheap timed blockout with boxes, floor marks, separate foreground and background planes and a real camera path when needed. See [3D staging](../.agents/skills/threejs-scene/SKILL.md), [animation paths](anime-fiction.md) and [style inventory](../.agents/skills/animation-style-library/SKILL.md). Review first, cue and last frame plus adjacent frames. A moving camera over a still cannot establish believable character acting.
7. Produce a short representative proof including the hardest contact and the following cut. Review silently, by ear alone and together at speed. If the performance fails, change the pose, staging, reference or timing before increasing detail. If a camera move fails, simplify its path. If a model drifts, shorten the action or use a rig or a composited insert.

Run [local production](../docs/LOCAL_CUT.md) for every studio. Declare the intended action before choosing a route. Render the proof, watch the result, inspect the cue strip and record the actual observation. Use batch to render the remaining shots. Never automate a review decision or treat a frozen-frame check as proof of acting.

## 4. Finish and learn

For each accepted take record shot ID, version, source IDs and versions, rig or renderer, settings, frame range, prompt and seed if applicable, cost, path, reason and outstanding defects. Keep rejected takes distinct. Match color and texture before final styling. Composite logos, exact text and subtitles in post. Conform to real voice timing and repeat export. Check cuts, pauses, emotional progression, on-screen readability, captions, visual continuity, loudness, peaks and drift in the exported file, on headphones and a phone when available. Mark any unavailable checks.

Present the actual cut for **final-cut sign-off**. Log revisions against shot IDs. Only then prepare platform-specific assets, metadata, disclosures, rights, schedule and **release sign-off**. Publishing needs explicit direction. Carry observed feedback into the series bible or studio-self-improvement according to scope.
