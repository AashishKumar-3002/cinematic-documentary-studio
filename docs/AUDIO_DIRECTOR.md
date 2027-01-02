# Audio direction and resource policies

The director consumes an existing cut. It plans timed sound cues, preserves
audible native audio by default, resolves missing or expressly requested
sounds, and uses the existing mixer. The picture is packet-copied and checked.
Every output requires creative listening review. Old experimental procedural
Foley flags remain retired.

## Local owner workflow

```sh
python -m studio_backend.audio_director film.mp4 --vision --plan-only --out audio-plan
python -m studio_backend.audio_director film.mp4 --score audio-plan/score.json --out audio-mix
```

Use fresh output directories. To test real effects on a previously generated
film, mark a cue `missing: true` in the score; `native_gain` can optionally
attenuate the entire native mix only within that cue's time interval. Native
audio is kept otherwise. Add `--freesound` to permit recorded-effect downloads
only after local sources and eligible providers have failed. Use
`--low-resource` (or `--resource-mode low`) to skip neural effects and use
recordings/Piper. No unrelated models are installed.

### Resource policy

| Mode | Behaviour |
| --- | --- |
| auto | Prefer synchronized generation for unresolved effects; recorded beds and owner recordings first |
| low | Recorded effects and pinned Piper dialogue only |
| balanced | Cached recordings before neural effects |
| quality | Neural effects first; local CLAP when configured for semantic review |
| prefer | Preferred provider first among eligible providers, then alternatives |
| strict | Only the named provider, or a reported error |

The policy is a validated shared ExecutionPolicy contract. Resource mode and
provider mode are separate properties. Automatic admission uses conservative
free-memory estimates and installed environments, not a guarantee of device
performance. A strict mode never bypasses a low-resource restriction.
Neural audio admission shares video's total-capacity and live-memory checks.
On macOS, normal memory pressure permits kernel-reported reclaimable headroom;
warning or critical pressure defers inference. CUDA uses the isolated provider's
reported total and free VRAM. Use `--memory-wait 600` on the owner CLI to wait
for temporarily busy memory without changing eligibility or safety thresholds.
The wait deadline is shared across the cut. Managed jobs use the same setting via `audio_direction.memory_wait_seconds`. An incompatible device fails immediately.
Explicit cue assets take precedence. Native sound is preserved until a cue is
marked missing or explicitly overridden.

### Machine-local paths

Create a private config JSON outside the repository and set
RUSHES_RESOURCE_CONFIG to its absolute path (or use --resource-config).
Paths can differ on macOS, Windows and Linux. Example:

```json
{
  "providers": {
    "mmaudio": {"python": "/path/to/mmaudio/python", "root": "/path/to/MMAudio"},
    "thinksound": {"python": "/path/to/thinksound/python", "root": "/path/to/ThinkSound"},
    "audiogen": {"python": "/path/to/audiocraft/python", "root": "/path/to/audiogen-medium"},
    "chatterbox": {"python": "/path/to/chatterbox/python", "root": "/path/to/chatterbox-weights"},
    "qwen": {"python": "/path/to/qwen/python", "root": "/path/to/qwen-weights"},
    "clap": {"python": "/path/to/clap/python", "root": "/path/to/clap-htsat-unfused"}
  },
  "libraries": {"sounds": "/path/to/sounds", "voices": "/path/to/voices"},
  "allow_sound_downloads": false,
  "allow_voice_downloads": false,
  "allow_noncommercial": false,
  "allow_reference_voices": false
}
```

Only add installed providers. For MMAudio and ThinkSound the root is an
upstream checkout with its dependencies and weights already staged. For
AudioGen and Chatterbox the root is a local model snapshot. For Qwen the
registry maps to the existing STUDIO_QWEN_PYTHON and STUDIO_QWEN_MODEL.
Environment variables from earlier releases still work. Optional provider
processes set offline Hugging Face flags and block Python socket connections
to avoid incidental downloads. This is a guard for trusted engine code and
not an OS-level sandbox. Install, license-review and stage model weights
explicitly as needed; the director never installs all supported models.

For a specific engine:

```sh
python -m studio_backend.audio_director film.mp4 --score score.json \
  --provider mmaudio --strict --runtime-path ~/venvs/mmaudio/bin/python \
  --model-path ~/Models/MMAudio --out mmaudio-test
```

An effect can refer to a registered alias `"asset_alias":"sounds/door.wav"`,
or use `"asset_index":1` with the owner CLI argument
`--asset '1=/path/to/door.wav'`. Set `source_start` to the beginning of the
desired excerpt inside the recording. Alias resolution rejects traversal
outside the owner-configured library, including symlink escape.

## Source routing and quality

- Keep native audio intact unless repairing a cue. Audibility alone cannot
  verify a specific sound or transcribe dialogue.
- MMAudio and ThinkSound consume the actual timed video excerpt; AudioGen
  consumes a text prompt. AudioGen's published weights are CC BY-NC 4.0,
  require `--noncommercial-audiogen`, and are omitted from commercial/default
  selection. The three routes are optional bridges to trusted upstream
  installations; no new model inference has been qualified on real hardware.
- Existing Freesound sourcing verifies CC0 metadata and caches previews.
  When permitted and needed, compare up to three recordings and multiple
  candidate excerpts using envelope shape (approach, recession, transient
  onset, bed continuity) and weak metadata relevance. `--clap` adds
  local audio/text relative scoring against distractors. This is advisory.
  Peak energy alone cannot identify an event. Without CLAP, listen to each
  excerpt; selection is heuristic. The renderer trims at the chosen offset,
  estimates bounded cue levels and pans/attenuates point sources.
- Only explicit `native_gain` attenuates native sound in selected intervals.
  It affects all sounds in that interval. If native dialogue overlaps, use
  separately supplied clean stems or do not attenuate the mixed audio.
  Automatic isolated-stem removal is not implemented. No synthetic static
  fallback. If no source is usable, the report records unresolved cues;
  an untouched, audible native master remains available.
- Final report includes the video packet check, RMS for mixed cues, native
  and final CLAP comparisons when enabled, provenance and unresolved events.
  Semantic quality and lip sync still require listening/visual review.

## Audio bible and speech

Use persistent cast choices with explicit fallback voice candidates. Qwen
and Chatterbox give expressive voice options; Piper is a lightweight fallback.
Voice choices must be distinct and installed. Chatterbox reference material
must be authorized. Set `reference_alias` on a Chatterbox voice or supply
`voices/<name>.wav` in the sound library. Use `--authorized-chatterbox`.
Use `--download-voices` only to authorize a missing locked Piper voice
download after local choices failed; the Piper worker must already exist.

```json
{
  "cast": {"ana":{"engine":"qwen","speaker":"Vivian"},
           "ben":{"engine":"chatterbox","name":"ben","reference_alias":"voices/ben.wav"}},
  "voice_fallbacks": {"ana":[{"engine":"piper-aligned","name":"ljspeech"}],
                      "ben":[{"engine":"piper-aligned","name":"joe"}]},
  "cues": [
    {"key":"question","kind":"dialogue","start":0,"duration":2.5,"speaker":"ana","line":"Is this our train?","delivery":"quiet, tense","missing":true},
    {"key":"answer","kind":"dialogue","start":3,"duration":2,"speaker":"ben","line":"The next one.","missing":true}
  ]
}
```

A successful voice is pinned for later scenes. Pass
`--previous audio-mix/direction.json` on the next scene to carry cast, voice
pins, reference hashes and intended dialogue history. A changed speaker or
weight identity aborts. If a pinned voice is temporarily unavailable, report
missing dialogue rather than silently recasting it. History is the supplied
script, not ASR; vision can suggest speaking turns, not infer exact words.
A line that would be truncated fails the cue.

## Managed backend, REST and MCP

Use the existing Render job interface with capability `audio.plan` (report)
or `video.audio-direct` (video). Supply managed video take first, then managed
audio takes in cue asset-index order. The indices are zero-based; index zero
is the source video. No executable paths or unregistered filesystem paths are
accepted in agent jobs. Use registered aliases or managed inputs. Download,
noncommercial and reference-voice requests require the corresponding owner
registry permission. Previous_index can point to a prior audio.plan or
video.audio-direct take from the same project. Its immutable attached report
is hash-checked before use. Existing production runs can add these operations
as ordinary steps and review their outputs. Earlier video pipelines continue
to work with the existing manual video.sound operation.

Example agent request (replace take IDs with real project take IDs):

```json
{
  "capability": "video.audio-direct",
  "slot": "sound-master",
  "inputs": [{"take":"VIDEO_TAKE_ID"},{"take":"AUDIO_TAKE_ID"}],
  "audio_direction": {
    "policy":{"resource_mode":"low","mode":"auto"},
    "score":{"cues":[{"key":"door","kind":"effect","start":1.2,"duration":0.8,
                       "asset_index":1,"source_start":2.5,"gain":0.5}]}
  }
}
```

Use discover to find the two capabilities and submit through the existing
CLI, REST or MCP enqueue interface. A plan is a proposal, never permission
to execute downloads. The director's report is the current audio bible
handoff, including reviewed source decisions and unresolved requirements.

Upstream references:
- https://github.com/hkchengrex/MMAudio
- https://github.com/QwenAudio/ThinkSound
- https://huggingface.co/facebook/audiogen-medium
- https://github.com/resemble-ai/chatterbox
- https://huggingface.co/laion/clap-htsat-unfused

## Scene-wide audio replacement

Keep `score.native_mix: "preserve"` (default) for good native audiovisual
output. Audibility is not a semantic pass: each retained native cue is listed
in `native_unverified` and still needs listening review.

For a known bad native mix, explicitly set `score.native_mix: "replace"` and
provide a complete cue score with one full-duration bed across the edit, plus
timed effects and any required dialogue. A cue's optional `description`
describes its actual audible character and perspective to the existing
generation/CLAP providers; its key remains the recording lookup identifier.
In replacement mode the director resolves every cue regardless of native audio
presence, uses continuous, non-looped scene beds, avoids creating independent
ambience at each shot boundary, and preserves the original video packets.
Short sources for a continuous bed are rejected or routed to eligible fallback
providers, rather than repeated. If any required source remains unresolved,
the operation blocks with `native_mix_applied: "blocked-incomplete"` and
retains the direction report; no incomplete replacement master is published.
No neural inference, download, speech removal, or explicit provider selection
is assumed merely because a native track exists. Authorize replacement only
when the full soundtrack (including dialogue where applicable) is planned.
The output still requires listening review: timing, semantic relevance and
acoustic naturalness cannot be certified by source duration or peak level.
