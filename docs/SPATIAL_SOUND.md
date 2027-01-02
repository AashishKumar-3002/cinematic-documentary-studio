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

## Audio direction

See [Audio director](AUDIO_DIRECTOR.md) for native preservation, recorded layers,
dialogue and optional video-to-audio inference. The procedural draft has been retired.

## Recurring subjects

Supply one --identity-group per --shot in a neural benchmark. For example,
use --identity-group hero --identity-group - --identity-group hero to reuse
the first hero take for the third shot. Requires a pinned image-to-video
runtime as well as the first generation role. Cannot combine with sync-audio
or per-shot images. The video.animate input can be an earlier video take.
A detailed middle frame becomes the opening image. Use for matching angles,
since this can repeat framing. Review the anchor.png in the animation job.
Active-region colour drift triggers the normal --attempts budget then manual
review. This is not facial recognition or proof of identity. Identity reference
requires human review (benchmark exit 2 with needs_review on success).
