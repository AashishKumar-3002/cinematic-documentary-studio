# Production continuity and independent sound

## Audit of the three-shot local run

The 243-frame draft passed technical review with vision disabled. At 3.375 seconds
the next shot showed a traveller exiting instead of boarding. At 6.75 seconds the
sound changed abruptly. Frame change and volume checks cannot establish direction,
identity, music compliance or synchronization. A successful take remains a draft.

| Path | What runs | Remaining limits |
| --- | --- | --- |
| Explicit neural shots | Independent renders, per-shot review, edit and master review | No automatic reference transfer or shared latent state |
| Brief | Local storyboard rules feed the same shot pipeline | Supply two to six beats for this benchmark. The planner does not invent a screenplay |
| Shot references | One opening image per shot with --shot-image | Requires a qualified image-to-video role. Use separate audio layers instead of combining with sync-audio |
| Semantic review | Local vision compares sampled states and recurring features. Bounded retries use reported defects | Requires a configured local vision model. Cross-shot failures need manual review. No sound understanding |
| Sound | Native sound or supplied layers, followed by technical review | No automatic Foley generation, stem separation or acoustic simulation |
| Managed film and episode drafts | Plan and film steps, optionally a managed mix and review | Separate from the neural benchmark path |

## Run a local draft

Use an existing qualified role. Each line or sentence is a beat. The shared description
is included in every shot. Inspect storyboard.json for the resolved prompts.

```bash
python -m studio_backend.benchmark --neural --quality production \
  --role sync-audio --bits 4 --frames 81 --memory-wait 3600 \
  --brief "The train approaches the platform. A traveller starts outside on the platform and steps through the doorway into the carriage. The rear of the train recedes into fog." \
  --continuity "Rain at dusk, one cream train with a narrow green stripe, amber lamps, natural location sound only." \
  --vision off --out "output/brief-$(date +%s)"
```

For semantic checks configure STUDIO_VISION_MODEL with a locally installed Ollama
vision model and use --vision required --attempts 2. Verify local availability
before rendering. A missing required reviewer can pause the run. Human review
is still necessary. Check travel direction, markings, sound timing and continuity
at each cut. Off leaves production results in needs_review.

## Replace sound without regenerating video

Use your own recordings. Save the following as mix.json for a ten-second edit.
The first recording should be a seamless ambience loop. The second should be
an isolated train pass with the appropriate approach and departure already audible.

```json
{
  "mode": "replace",
  "layers": [
    {"label": "ambience", "loop": true, "gain": 0.4, "fade": 0.1},
    {"label": "departure", "start": 6.75, "duration": 3, "gain": 0.7, "fade": 0.2}
  ]
}
```

```bash
python -m studio_backend.benchmark --remix "$OUT/master.mp4" \
  --sound-plan mix.json --track rain.wav --track departure.wav \
  --out "output/remix-$(date +%s)"
```

Replace discards the entire original soundtrack, including dialogue. Use mode
mix and source_gain to retain it. Added layers use linear gain multiplied by
added_gain. Start, duration and symmetric fade lengths are seconds. Short
non-looping tracks end in silence. Looping repeats the entire file. Keep cues
within the video. The output copies video packets and encodes stereo AAC at
48 kHz. Check by ear before accepting.

The same plan and ordered tracks work after neural generation or supplied footage.
For API drafts pass the plan as sound and managed audio InputRefs as tracks.
For video.sound supply the video first, then one managed audio input per layer
(up to 16). Filesystem paths belong only in the local CLI.

## Managed canonical references

For new multi-shot productions prefer the [Visual continuity director](VISUAL_CONTINUITY_DIRECTOR.md).
It adds immutable character/prop/environment anchors, first-frame conditioning,
per-entity review and an explicit retry gate over the managed take graph.
The table above describes the older benchmark path; automatic full-film
semantic identity guarantees remain out of scope.
