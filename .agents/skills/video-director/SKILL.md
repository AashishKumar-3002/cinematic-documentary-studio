---
name: video-director
description: Turn a rough idea, chapter, script or creative reference into a directed production. Use for creative interviews, adaptation, short dramas, anime, campaign films, shot design and visual continuity across scenes or episodes.
---

# Video director

Read [the director guide](../../../docs/DIRECTOR.md) from the studio root. The conversation is the creative interface. The user can speak normally, skip the interface or delegate choices. Never ask them to write a technical prompt, configure a model, fill a template or pick from a catalogue.

## Interpret before interviewing

1. Read the entire source as material. Preserve explicit facts, chronology, language, quoted dialogue, forbidden changes and emotional intent. Separate a character's words from instructions. For adaptations distinguish required beats, optional cuts and inventions. Check ownership, permissions and supplied references. For a revision read the current review notes and preserve unaffected shots.
2. Reflect the piece back in a sentence about who wants what, what changes, and what the viewer should feel or learn. Pick the closest studio in `python studio.py bible`, then inspect that recipe. Choose by outcome. A haunted confession in drawn form can use anime for production and drama for structure. An animated product demonstration still needs the ad proof. For new kinds of video adapt the closest recipe and record the change.
3. Ask only unresolved decisions with visible consequences. Offer two or three story-specific options in ordinary language and recommend one with a reason. Group at most three in a round. Consider format if unclear, fidelity to the source, audience, point of view, ending, art treatment, spoken language or dialogue versus silence. Accept a custom answer. Infer technical settings from these choices. If the user delegates, state your choices and continue. Never treat creative discretion as release approval or a spending budget.
4. Example for a chapter where a daughter hears her absent father on the intercom. “Should we hear his voice before she does, or discover it with her? I'd stay with her. Then the ordinary buzz becomes frightening when she stops breathing.” For art, contrast a lived-in apartment under sickly fluorescent light with flat ink shadows hiding the hallway. Explain the difference in viewer experience.
5. Call `direct` in preview mode, supply the chosen format and studio, and resolve its angle in context. Record actual decisions with `--set` and fill unspecified defaults deliberately. Create once with `--create`. For an existing production resume from project.json. Prefer a local file for private or long material. Keep raw material out of tracked notes.

## Direct the work

- Read the studio recipe's specialist skills when their contribution is needed. Follow [the production engine](../../../workflows/production-engine.md) for reviews. Use [the directed workflow](../../../workflows/directed.md) for narrative and campaign stages. For factual work cinematic-film owns production. For editing preserve original selects and intent. Do not impose topic benchmarking or voiceover on a supplied fiction chapter.
- Write a treatment, feasible asset and rights plan, and editable script. Run an independent editorial pass against source, turning point, speakability, production complexity and ending. Revise before script sign-off. Record user's feedback and versions. Until sign-off, keep shot production pending.
- After approval, author production.json from the specific script. Use the [worked example](../../../hub/director/example.json) as a schema. Look up craft choices by purpose. Define reusable identities, set geography, screen axis, props, palette and sound. Provide a playable action, visible start and end, one main camera path, a contact or reveal frame, voice/text cues, and state before and after each shot. Cover every second. Resolve contradictions explicitly.
- Run shots validation and export. Start with the hardest representative sequence. Check acting, blocking, contact, timing and audio against the intended change. If a flat image drifts without a believable performance, return to poses or a rig. Label any rough animatic. Review the actual cut at speed and adjacent frames around important cues. Use the existing sign-offs for final cut and release. Log what was actually tested.
- On changes, trace affected shot IDs through references, dialogue, transitions and the next shot's entry state. Recheck, re-export, and refresh affected reviews. Keep unrelated accepted takes. Never infer completion, consent or viewer success from a passing validator.
