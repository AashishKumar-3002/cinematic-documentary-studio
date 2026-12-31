# Phase 6.5 · Automated local production

Use `video.py produce` for a prompt, a script with one action per line, a set of existing clips, or a mix. The job saves its story, prepares sources and sound, renders and reviews shots, assembles the accepted takes and checks the encoded master. Nothing is published. Creative approval stays pending.

## First run

Use Python 3.12 with the studio environment, FFmpeg and FFprobe. On Windows replace `python3.12` with `py -3.12`. Use a new destination per job. Run these commands from the repo root.

```sh
python3.12 video.py produce --prompt "Waves roll over a basalt shore. Then the foam recedes." --studio documentary --max-shots 2 --max-renders 1 --wait 3600 --out output/shore
```

Text-only generation needs installed local cinematic and image-to-video models. The existing runtime selects and benchmarks installed candidates by role and device. The job reuses existing pins. It never downloads generation weights. Supply `--image opening.png` to skip the first draft or use `--art 2=second.png` for a later cut. Leave precision automatic unless you specifically need an installed quantized model. Blender and Bloodshot are optional.

For an existing 24 fps shot, the following command needs no video generator. Replace the path with your own clip.

```sh
python3.12 video.py produce --prompt "The wind falls still." --clip 1=opening.mp4 --narrate --quality preview --vision off --out output/voiced
```

Use `--file script.txt` instead of `--prompt` for multiple lines. Use `--transition cuts` for independent shots. The [hybrid options](HYBRID.md) cover styles, guides, local image models, overlays, cast, world, appearance checks and motion.

## Plan first or resume later

```sh
python3.12 video.py produce --file generation/examples/rain-walker.txt --studio anime --image references/rain-walker.png --frames 49 --native benchmark --upscaler regional --faces required --max-renders 2 --plan-only --out output/walk7
python3.12 video.py produce --resume output/walk7 --wait 3600 --install
python3.12 video.py produce --status output/walk7
```

The example uses separate opening art. Replace the reference with your own. Use regional restoration for shots with visible faces. For varied scenes, use the default automatic upscaler and face policy. The job defaults to production quality. It keeps the existing hardware limits, aspect ratio and 24 fps timeline. A full HD delivery can contain lower-resolution generated material.

- `--plan-only` writes a storyboard, proposed routes and estimates. It skips speech, generation, restoration installation and export. An explicitly selected local planner can run. The compiled story and narration text are saved. The renderer resolves current device availability at preparation time. Narration and authored audio can change final timing.
- `--max-shots N` rejects a longer plan. `--max-renders N` defaults to one new take per generated shot across job resumes. Started work counts even if the worker exits before review. A deferred check before work starts does not consume a take. Drafts, still variants and model calibration are separate. Keep the job directory intact.
- `--wait N` is the existing memory wait in seconds per probe. The job runs locally in the foreground. Re-run `--resume` after a memory deferral or interruption. There is no background service. A file lock prevents competing producers. The status command reads the last recorded state and live sequence progress.
- `--install` opts in to downloading missing pinned restoration assets only for that invocation. Offline runs can use cached assets. Missing optional restoration can trigger a degraded review. Choose `--upscaler lanczos` for an intentional resize without neural enhancement.
- A supplied media change before preparation or a changed staged input stops reuse. Preprocessing is one atomic stage. Interrupting it may repeat key art, plates or speech. Once prepared, the job uses its staged media, validated take cache and original review mode. After assembly it verifies the edit and selections before continuing. A completed resume verifies the delivery and consumes no renders.
- Resume only jobs you created and trust. Job files contain local paths, text and settings. Keep original model directories, voice runtimes, pose models and any native scene dependencies available. Checksums detect changed files, they do not authenticate an untrusted project. Start a fresh job to change the creative brief, policy or budget.

## Audio and captions

Production mode keeps available source sound and plans recognized ambience and footsteps. It can flag a silent or quiet result. Use `--audio source` for source audio only or `--audio score.json` for authored dialogue, voices and effects.

For local offscreen narration, use `--narrate` to read each action literally or `--narration voice.txt` for one spoken line per action. A single dash skips a beat. These choices include automatic scene effects and cannot be combined with an authored score. Narration never requests mouth animation. The system uses an available local voice such as macOS Say, Windows SAPI, FFmpeg Flite or eSpeak NG. Use `--voice-name` for a compatible installed voice. Check language and pronunciation manually. Generated shots can grow to fit speech. Fixed lengths and imported clips reject lines that overrun. Captions are a separate SRT file.

## Results and exit codes

Open `project/finish/review.html` in the output folder. The adjacent `master.mp4`, optional `captions.srt`, comparison and review evidence are listed by checksum in `delivery.json`. The job also keeps the native edit under `project/edit`. Use that project with `video.py enhance` for a separate finishing pass.

| Exit | Meaning | What to inspect |
| --- | --- | --- |
| 0 | Plan saved, status read, or technical checks passed | Read the reported state and inspect the cut |
| 2 | A shot failed or delivery needs review | Check `--status` and `project/takes/sequence.json`. A rejected shot prevents assembly. A flagged export stays available for inspection. |
| 75 | Generation deferred for memory | Resume when resources are available |
| 130 | Interrupted by the user | Resume the same directory |
| 1 | Setup, integrity or execution failure | Check the recorded error and correct the problem before resuming |

Technical checks cannot establish that faces, performances, narration or continuity are artistically correct. Semantic review requires a compatible local vision model. Use `--vision required` to enforce it.
