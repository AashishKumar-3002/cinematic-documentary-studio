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

This is deterministic stereo positioning, not physical acoustic simulation.
It does not generate Foley, identify sound events from footage, perform source
separation, model Doppler, HRTF or reverberation, or verify semantic audio quality.
No new model or dependency is installed.

Run the focused tests with `python -m unittest discover -s tests/backend -p test_spatial.py -v`.
Full repository and live Apple Silicon validation remain necessary.

Next: extend the existing project bible and immutable takes with named identity
references and capability-aware conditioning; use approved references and explicit
review uncertainty rather than assuming text consistency guarantees identity.
For sound, add a typed event plan, licensed local asset resolution and a pluggable
audio generation executor, with provenance and selective replacement. Do not
silently substitute synthetic test tones for realistic Foley.
