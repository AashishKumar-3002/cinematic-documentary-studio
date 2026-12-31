# Audio director

Run on a finished cut in the backend environment. The owner CLI uses the same
mixer as video.sound. It has no automatic network access by default. HTTP and
MCP callers continue to use managed tracks and SoundOptions. Old experimental
--auto-foley and --foley-beat flags and sound.foley payloads are retired.
Procedural motion graphics tools remain independent.

## Audition without rerendering

    python -m studio_backend.audio_director film.mp4 --vision --plan-only --out review
    python -m studio_backend.audio_director film.mp4 --score review/score.json --library sounds --out audition

Use a fresh output directory each time. Vision requires an installed local
Ollama vision model named in STUDIO_VISION_MODEL. The director sends up to
18 ordered images and recent dialogue context to localhost. Check observations
in direction.json, then adjust the score. The owner can skip vision entirely
and supply a score. See generation/examples/train.audio.json for a ten-second
cut. Its timings are illustrative. Edit them against the actual picture.

A cue is a timed request. Keep the existing sound by default. Set missing to
true on a specific cue to add it even over audible sound. This preserves
dialogue but cannot subtract a bad train from a combined recording. Use the
explicit replacement workflow in PRODUCTION_CONTINUITY.md only if the entire
mix should be discarded. No changes means a byte-identical copy.

Bed gaps of at least half a second are estimated at 100 ms resolution.
Quiet passages can be intentional. Sound elsewhere in the mix can mask a
missing effect. Audibility does not identify the source or verify words.
Beds loop at lower default gain. Use seamless recordings. Effects use estimated
pan and distance or 12 Hz motion fallback for cuts up to 60 seconds. Explicit
position overrides motion. Camera movement can mislead estimates. Set gain
after listening since recordings differ in level. The mixer limits peaks.
Split long programs by scene (600 seconds and 16 layers per cut).

## Sources

1. Native audio, unless an owner marks a cue missing.
2. Local file named after the cue key under --library (WAV, FLAC or MP3),
   then a matching cached CC0 Freesound preview.
3. Optional --freesound sends search terms online through the existing
   video-shotcraft sfx-source.py utility. The first relevance result is an
   audition candidate. Check its credits and sound before publishing.
   A failed download surfaces an error. Rerun offline if unavailable.
4. One explicitly selected --provider for unresolved effects. Without a source,
   inspect missing-recording in direction.json. No synthetic noise fallback.

Install optional engines separately and review model terms and download
behavior before running. Set RUSHES_MMAUDIO_PYTHON, RUSHES_THINKSOUND_PYTHON,
RUSHES_AUDIOGEN_PYTHON or RUSHES_CHATTERBOX_PYTHON to absolute interpreter paths.
For mmaudio and thinksound also set RUSHES_MMAUDIO_ROOT or RUSHES_THINKSOUND_ROOT
to the respective trusted local upstream checkout. These experimental bridges
invoke upstream scripts on trimmed silent clips. They may generate an entire
soundscape per clip, so audition one cue at a time. AudioGen uses only the
cue key as text and requires --noncommercial-audiogen (facebook/audiogen-medium,
CC BY-NC 4.0). No model is installed by Rushes. Third-party scripts can download
weights. No GPU compatibility or quality qualification is implied.

- https://github.com/hkchengrex/MMAudio
- https://github.com/QwenAudio/ThinkSound
- https://huggingface.co/facebook/audiogen-medium
- https://github.com/resemble-ai/chatterbox

## Dialogue

Example score using an installed Qwen speaker and an authorized voice recording.

    {
      "cast": {
        "ana": {"engine":"qwen","speaker":"Vivian","delivery":"quiet, tense"},
        "ben": {"engine":"chatterbox","name":"ben"}
      },
      "cues": [
        {"key":"question","kind":"dialogue","start":0,"duration":2,"speaker":"ana","line":"Is this our train?","missing":true},
        {"key":"answer","kind":"dialogue","start":2,"duration":2,"speaker":"ben","line":"The next one.","missing":true}
      ]
    }

Use --authorized-chatterbox only with permission for voices/ben.wav under
the library. Alternatively use engine piper-aligned with an installed name.
Pass --previous audition/direction.json on the next cut to inherit the cast,
reference hashes and scripted history. Changes to a character's voice settings
are rejected. Timing belongs to the script. A line that exceeds its slot
stops the render. History records intended lines, not transcribed speech.
No automatic lip reading, diarization, stem isolation or lip animation.
Verify timing and voice by ear. Every rendered result needs listening review.

Output includes master.mp4, score.json and direction.json. Actual mixes also
save mix.json and track paths in event order for reuse with --sound-plan and
--track. Keep reports private because they include dialogue and local paths.
