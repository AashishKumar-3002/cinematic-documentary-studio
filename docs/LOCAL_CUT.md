# Make a video offline

For automatic fallback, benchmarks and additional backends, see [engine routing](PHASE1.md).

Start a project in Rushes or with [studio.py direct](DIRECTOR.md). All director studios use the same renderer. A product spot can combine a recorded demonstration with a drawn overlay baked into a clip. A documentary can combine a map animation, still photos and interviews. Animation can mix held drawings with articulated action. Pick a route for each shot.

Run `python studio.py engines`. FFmpeg with libx264 and FFprobe handle picture and sound. Pillow is needed only for layers. Detected tools are options for preparing sources. Discovery checks installation paths, so test each selected tool on a real shot. Local rendering has no provider, account, generation cap or paid fallback. Allow disk space for temporary PNGs, previews and a master. No text-to-video model is included.

## Plan the cut

Use [the sample plan](../hub/director/example.json) for the existing direction fields. Keep timing and stable IDs in production.json. Add this top-level field for the sample's vertical timeline.

```json
"delivery": {"size": [1080, 1920], "proof": "H02", "audio": "audio/mix.wav"}
```

Set audio to `"silent"` for deliberate silence. Otherwise prepare a local WAV, FLAC, OGG, MP3 or M4A mix covering the timeline. Source clip sound is discarded. Mix dialogue and narration separately, aligned to the shot cues. All paths are project-relative. Keep inputs outside build/local.

Add a `take` object to every shot. Declare what the viewer must see first. Use `hold` for an intentional still, `motion` for a visible change, or `performance` for an action whose timing, contact or expression matters. Choose the hardest performance as proof, otherwise a motion shot, otherwise a representative hold.

| Route | Example take or input |
| --- | --- |
| still | `{"need":"hold","route":"still","src":"assets/photo.png"}` |
| clip | `{"need":"motion","route":"clip","src":"assets/map.mp4","start":12}` starts 12 timeline frames into the source. Supply enough footage. Use local Blender, screen capture, motion graphics or camera exports. |
| frames | `{"need":"performance","route":"frames","frames":["assets/a.png","assets/a.png","assets/b.png"]}` covers three frames. List each PNG exposure in order. |
| layers | Place transparent images over a background. Each key is a local frame, center x, center y and counterclockwise angle in degrees. Start at frame zero. Smooth interpolation eases at each key and holds after the last. |

For example, a 36-frame insert can show a gauge needle turning and settling. Center the pivot in the transparent needle image.

```json
"take": {
  "need": "motion",
  "route": "layers",
  "layers": [
    {"src": "assets/gauge.png", "keys": [[0,540,960,0]]},
    {"src": "assets/needle.png", "keys": [[0,540,960,42],[23,540,960,-37],[35,540,960,-32]]}
  ]
}
```

For hand contact or body mechanics, draw breakdowns or render a rig with an appropriate local tool. Inspect adjacent frames around contact. A moving texture or zoom alone can pass a pixel change test. Reject it if the intended action is missing.

## Render and review

Replace night-call and H02 with the project and proof IDs. Plan can run before script approval. Rendering requires the existing script sign-off and an up-to-date export.

```sh
python studio.py produce night-call plan
python studio.py shots night-call --export
python studio.py produce night-call render --shot H02
```

Open the returned MP4 and adjacent cue JPG. Refresh Rushes to see previews in the cut picker. The filenames use zero-based timeline order. Plan shows the ID mapping. Watch silently at normal speed and verify identity, timing, contact and readability. If a take fails, change the artwork, timing or route, re-export changed plans and render again. Keep alternatives under distinct source names. Only record a review after watching the current take.

```sh
python studio.py produce night-call review --shot H02 --note "Describe the action observed and why it works"
python studio.py produce night-call batch
```

Batch skips unchanged previews. Review each remaining shot individually with the same review command and its own ID and findings. A review note is a production record. It does not grant user approval. Assemble when all shots are ready.

```sh
python studio.py produce night-call assemble
python studio.py gate night-call final-cut submit --version v1 --artifact build/local/master.mp4
```

Inspect the assembled candidate with sound, audio alone and muted before signing off. Verify transitions, loudness and lip sync. Assembly uses hard cuts, letterboxing and a separate mix. Bake dissolves, captions, complex compositing and grading into local source takes. When changing the plan, run shots --export again. Re-render and re-review affected shots, then reassemble. A mix-only change requires reassembly. Preserve build/local with the project for reproducible sign-off.

The director gates check hashes of source media, plan, direction, takes, reviews, conform receipt and master. Replacing a file makes dependent submissions stale. Older directed projects need delivery and take fields before a new final submission. The ITOKIRI pilot remains available as an animatic. Its empty shot plan cannot qualify as completed animation. Legacy projects without a director retain their original workflow.

## Test without production assets

Run `python -m unittest tools.tests.test_director -v`. With FFmpeg, FFprobe and Pillow installed, the tests create temporary source images, render all four routes and assemble fractional-rate and audio examples. They use fixture decisions in temporary projects only.
