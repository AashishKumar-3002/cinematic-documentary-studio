# Spatial sound foundation

The existing `video.sound` operation and benchmark `--sound-plan` accept optional
`spatial` settings per sound layer. Omit them for ordinary stereo ambience or music.
A point-source cue is downmixed to mono before equal-power stereo panning.

Example layer for a sound that moves left to right and recedes:

```json
{
  "label": "moving-object",
  "start": 0.5,
  "duration": 2.0,
  "gain": 0.8,
  "loop": false,
  "fade": 0.1,
  "spatial": {
    "pan_start": -0.8,
    "pan_end": 0.8,
    "distance_start_m": 1.0,
    "distance_end_m": 8.0
  }
}
```

Pan is normalized to [-1,1]. Distance is relative to the listener, with inverse
distance amplitude capped at unity within one metre. Omitted end values hold the
start position. Trajectories are linear over the actual cue duration, before delay.
The mixer retains its limiter and copies the compressed picture stream.

## Offline Foley drafts

Run on existing footage without a model, or add --auto-foley mix to a neural
benchmark to use its prompts. Replace discards all original audio including
dialogue in the new master. Keep the original. Mix retains it at source_gain.
Use one description per equal-length beat, up to six, 0.35 seconds minimum
each and 60 seconds maximum total. Use a manual plan for uneven cuts.

    python -m studio_backend.benchmark --remix input.mp4 --out output/sound-test \
      --auto-foley replace --foley-beat "Rain. Train approaches." \
      --foley-beat "Rain. Door opens. Footsteps." --foley-beat "Rain. Train departs."

The video.sound contract takes one video and sound={"foley":["wind","impact"],
"mode":"mix"} instead of supplied layers. Inspect delivery.events in benchmark.json
for timing, skipped cues and stereo estimates. Individual cue WAVs remain in
the sound job folder. English keyword rules select synthesized rain, wind,
rail, footsteps, door hiss and impacts. Avoid negated cues. Motion peaks at
12 Hz approximate transient timing. Camera movement may confuse pan and range.
Distance uses direction words or relative motion area, not measured depth.
No source separation, neural sound generation, HRTF or Doppler.

## Recurring subjects

Supply one --identity-group per --shot in a neural benchmark. For example,
use --identity-group hero --identity-group - --identity-group hero to reuse
the first hero take for the third shot. Requires a pinned image-to-video
runtime as well as the first generation role. Cannot combine with sync-audio
or per-shot images. The video.animate input can be an earlier video take.
A detailed middle frame becomes the opening image. Use for matching angles,
since this can repeat framing. Review the anchor.png in the animation job.
Active-region colour drift triggers the normal --attempts budget then manual
review. This is not facial recognition or proof of identity. Both opt-in
modes require human review (benchmark exit 2 with needs_review on success).
