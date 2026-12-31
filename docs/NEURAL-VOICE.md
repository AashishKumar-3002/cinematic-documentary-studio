# Local neural speech and mouth animation

## Reproduce the short rehearsal

Use Python 3.12 with the existing studio prerequisites, NumPy, Pillow, FFmpeg and FFprobe. The setup command creates a separate Python environment in `~/.studio/voices/runtime`. Set `STUDIO_VOICE_ROOT` to use a different location. No CUDA, LTX or Phosphene installation is needed for the rehearsal.

Review the [Joe model card](https://huggingface.co/rhasspy/piper-voices/blob/b35e8d70c72a6e090b48d2886a80bce91d8a9593/en/en_US/joe/medium/MODEL_CARD), [LJ Speech model card](https://huggingface.co/rhasspy/piper-voices/blob/b35e8d70c72a6e090b48d2886a80bce91d8a9593/en/en_US/ljspeech/medium/MODEL_CARD), [OpenVINO](https://github.com/openvinotoolkit/openvino), [phonemizer](https://github.com/bootphon/phonemizer) and [eSpeak NG](https://github.com/espeak-ng/espeak-ng) terms for your use. Setup downloads two medium-quality US English voice models and configs, about 127 MB total plus dependencies. A downloaded model is published only after its SHA-256 hashes match `generation/voices.lock.json`. Setup reuses verified model folders and refuses to overwrite a mismatched folder.

```sh
python3.12 video.py voices setup --reviewed-licenses
python3.12 video.py voices status
python3.12 video.py direct --file generation/examples/last-train.txt --studio anime --world generation/examples/rooftop.world.json --audio generation/examples/rooftop.neural.json --animatic --out output/train
```

On Windows use `py -3.12` in place of `python3.12`. Use a new output directory for each take. Setup is the only command here that needs the network. Check the voices and runtime under `voices status`. Listen to `edit/master.mp4` and compare `edit/captions.srt` with the robot's speech. Only Scout should move its mouth. The first line belongs to the radio operator.

## Keep a cast across episodes

For each character, choose an explicit voice in the audio spec, for example `{"engine":"piper-aligned","name":"joe"}`. The older `piper` engine for your own ONNX path and the system voice defaults remain available. The two new profiles use OpenVINO CPU inference and extract per-symbol duration predictions from the pinned Piper graphs. These graph outputs are specific to the registered voices. Neural weights stay outside the project. Short, single-language lines give the clearest timing.

After the first run, copy `output/train/audio/cast.json` next to a later episode's audio spec. Replace its inline voices with a cast reference.

```json
{
  "version": 1,
  "cast": "cast.json",
  "sync": "phonemes",
  "lines": [
    {"shot": "shot-001", "speaker": "scout", "emotion": "happy", "text": "I made it!"}
  ]
}
```

The saved cast holds the lead, selected engines, speaker settings and hashes of neural weights used. Set `lead` on the new episode to change who is visible. Unused voices are resolved when first needed. Reuse the file intentionally. Different projects can cast the same name differently. Missing or changed pinned weights stop synthesis. Choose a new cast deliberately to recast a role.

Piper uses tempo, pitch and facial cues for delivery. Its `line-*.phones.json` sidecars preserve source sample spans and map them to the final WAV duration. Pitch and speed processing can shift local boundaries slightly. The rig reads the mouth shape at the centre of each 24 fps frame. These are model predictions, not forced alignment of recorded speech. With `sync: auto`, supplied cues take precedence, followed by model timings, installed Rhubarb and the existing acoustic estimate. Strict `phonemes` mode fails if aligned or supplied cues are unavailable.

## Optional expressive speech

Prepare a separate trusted Python environment with [Qwen3-TTS CustomVoice 1.7B](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice) and a complete local model directory, including tokenizer files. Set `STUDIO_QWEN_PYTHON` to that interpreter and `STUDIO_QWEN_MODEL` to the model folder. The worker requests offline inference. The studio does not install Qwen or clone voices.

Use `{"engine":"qwen","speaker":"Ryan","language":"English"}` and `"sync":"auto"`. A line can include `"delivery":"Start quietly, pause after the question and finish with relief."` The emotion supplies a default instruction when no delivery is specified. Use Rhubarb or provide cues for more precise alignment.

For an uncast speaker, `{"engine":"neural","speaker":"Ryan","language":"English","name":"joe"}` prefers a configured Qwen environment when the first GPU reports at least 6 GiB free and host memory has at least 4 GiB free, or when 12 GiB of host memory is available for CPU inference. Otherwise it chooses the named Piper voice. These are estimates. The status check only checks files and capacity. A pinned engine never silently changes, and a custom delivery instruction fails on Piper. The 4 GB laptop GPU is below the Qwen GPU estimate. On Apple Silicon these speech routes use CPU.

## Lip-sync preview for supplied or generated footage

Run `video.py direct --render` with `--audio` and generated shots or `--clip` inputs. The original master includes the mix. The next step makes a separate derivative from that master. Use footage and voices you have permission to edit.

Save the following array as `tracks.json`. Line numbers start at 1 in final dialogue order. Each key gives a zero-based frame within that line followed by normalized left, top, right and bottom coordinates. The first key must be at frame zero. Coordinates interpolate linearly and hold after the last key. Choose the boxes by inspecting your own clip. The example assumes at least nine frames of visible speech.

```json
[
  {"line": 2, "keys": [[0, 0.40, 0.48, 0.49, 0.54], [8, 0.42, 0.49, 0.51, 0.55]], "atlas": "mouths.json"}
]
```

For stylized footage, frame the mouth. Supply a JSON object mapping each shape used in that line to a relative PNG path. For example `{"F":"round.png","C":"open.png","X":"rest.png"}`. Inspect the line's `shapes` array in `audio/score.json`. Provide artwork with enough opaque coverage to replace the old mouth and feathered edges matching the face. No redraw happens outside the box. Unlisted lines and off-screen speakers stay untouched.

```sh
python3.12 video.py lipsync output/episode --tracks tracks.json --out output/episode-mouth
```

For the experimental neural path, omit `atlas`, frame the **entire frontal face**, and add `--model /absolute/path/to/authorized.onnx`. Only load trusted local weights you are authorized to use. Check usage restrictions, including any non-commercial restrictions. No lip model is bundled or fetched. This interface expects a self-contained [Wav2Lip-compatible](https://github.com/Rudrabha/Wav2Lip) ONNX export with float32 NCHW inputs of 1×6×96×96 (masked and original BGR) and 1×1×80×16 (16 kHz mel speech), and float BGR output of 1×3×96×96 in [0, 1]. The worker uses only isolated dialogue for the face and blends a feathered mouth area. It runs in the voice environment. The face and animated artwork routes both use manually keyed tracks. Neither detects faces, head turns or occlusions. Avoid profile views and shots with hands crossing the mouth.

Review `preview.mp4` for seams, identity and sync. A matching frame count and unchanged audio packets are required. The source remains untouched and `review.json` always reports `needs_review`. Publication of an edited take requires fresh review. Recreate tracks when timing or framing changes.
