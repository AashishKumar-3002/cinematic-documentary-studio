# Choose and test local render engines

Use Rushes → Skills & tools → Render engines, or run `python studio.py engines`. Detection checks files and system resources. Test on the machine where you plan to render. The CLI reports the host OS, CPU threads, RAM, disk and GPU information when available. NVIDIA free VRAM is read through nvidia-smi. Apple unified memory is listed separately. Unknown dedicated VRAM fails a positive VRAM requirement.

Existing [local production](LOCAL_CUT.md) plans still work. Keep one production.json and one shot timeline. Each shot can use a single route or a set of prepared alternatives. The director or artist must author equivalent inputs for each alternative. No tool here translates a native film into a Blender file or generates a scene from text.

## Example across machines

For a moving gauge, put the following take on the proof shot. Prepare the files for the routes you want to use. Keep the same action, frame count, starting state and timing in every variant.

```json
{
  "need": "motion",
  "route": "auto",
  "candidates": [
    {"route": "bloodshot", "film": "gauge", "src": "assets/gauge.blood", "quality": 95},
    {"route": "blender", "src": "assets/gauge.blend", "quality": 95, "min_ram_mb": 2048},
    {"route": "clip", "src": "assets/gauge-export.mp4", "quality": 90}
  ]
}
```

On a Mac, set STUDIO_BLOODSHOT_BINARY to the absolute path of your trusted, already compiled gauge film. On Windows you can leave it unset and use the .blend or the exported MP4. Keep a reviewed portable export for shots that are costly to recreate. A new machine can assemble existing reviewed takes when the selected inputs and build files are still present. Re-rendering uses its own hardware and available candidates.

1. Run `python studio.py produce demo plan` to see unavailable routes and missing files. Follow the existing script sign-off and `python studio.py shots demo --export` workflow.
2. Run `python studio.py produce demo benchmark --shot H02` to try each eligible variant. This renders the full shot and discards test media. It leaves the reviewed take untouched.
3. Run `python studio.py produce demo render --shot H02`. Review the returned preview and cue strip. Use `assess` for an optional second opinion.
4. Record a genuine observation using `review --shot H02 --note "..."`, then run `batch`. Review the remaining takes and run `assemble` as before.

Replace demo and H02 with your actual project and proof ID. The first benchmark and first render must use the proof. All automatic paths preserve need. A still cannot replace motion or performance. Check that a clip actually conveys the action before approving it.

## Routing and evidence

- Optional nonnegative min_ram_mb, min_vram_mb and min_disk_mb are MiB requirements on each candidate. Set them based on trial runs. They are preflight checks, not hard reservations. Batch is sequential. STUDIO_TIMEOUT controls individual render commands in seconds (default 3600). Budget extra space for intermediate PNGs.
- Highest declared quality (integer 0–100, default 0) wins. It is an editorial preference. At equal quality the fastest successful matching local benchmark wins, followed by declaration order for unmeasured options. Changes to shot context, source hashes or runtime path, size or modification time invalidate timing reuse. Rebenchmark after driver changes.
- Failures, frozen motion and unavailable inputs advance to the next compatible candidate once. If all fail, inspect build/local/attempts-INDEX.json. A failed attempt preserves the previous preview. A successful render resets its review.
- Benchmarks record elapsed time, output size, timing checks, motion statistics and sampled peak process-tree RSS if psutil is installed. RSS includes the Python host, can double count shared pages and excludes VRAM. These metrics cannot establish visual quality.
- The selected inputs, including files explicitly listed under dependencies, participate in sign-off. Declare every linked texture, script, font or other asset. Automatic dependency crawling is outside this workflow. Changes to an unused alternative's file contents do not invalidate the selected preview. Editing the shot plan does.

## Adapter inputs

Use only trusted local projects. External programs and web compositions can execute code or fetch assets. The runner does not sandbox them. Prepare dependencies locally and use network isolation when offline operation must be guaranteed. No provider key, credits, model download or package install is required by the router.

| Route | Input and setup |
| --- | --- |
| still, clip, frames, layers | Existing FFmpeg and Pillow paths from the local production guide |
| bloodshot | Set STUDIO_BLOODSHOT_BINARY to a compiled film executable. Its filename stem must equal film. The src field tracks the Blood source. Rebuild after edits. Include imported sources in dependencies. One configured film per environment. The adapter invokes its master preset and imports the resulting picture. |
| blender | A self-contained .blend with camera and render settings. The background command disables automatic script execution and exports PNGs starting at first (default 1). Set scene timing to the timeline rate. |
| hyperframes | A local index.html composition with the studio's Node and HyperFrames installation |
| threejs | A deterministic Three.js composition inside the same HyperFrames HTML runtime. Supply bundled assets and drive time from the composition timeline. |
| remotion | Local entry file in src and composition ID in composition. Uses tools/motion-runtime's CLI, one worker and an already provisioned browser. |

Set STUDIO_TRUST_WEB=1 only after reviewing web code and dependencies. Rendered clips use the existing project mix, so prepare audio separately. Other studio tools remain discoverable, with their local footage accepted via clip or frames.

## Optional local visual review

With an installed vision model served by a local-only Ollama instance, set STUDIO_VISION_MODEL to its local name. Disable cloud features on the server. The client posts up to five ordered frames and the shot action to 127.0.0.1:11434. It does not download models. Run `python studio.py produce demo assess --shot H02`. The result is stored beside the shot as .vision.json with the media hash. Compare this hash after rerenders. This is a sampled opinion and cannot verify continuous motion.

By default a model never participates in routing. Set STUDIO_VISION_RETRY=1 to consult the model during rendering and benchmarking. A revise verdict or failed assessment tries the next candidate. Uncertain and pass still require review. Unset the retry flag to use only deterministic checks.

## Verification

Run `python -m unittest discover -s tools/tests -v`. The tests cover eligibility, platform probes, engine arguments, fallback after a freeze, review gates, measured routing and the local vision protocol with fixture responses. Verify each optional runtime with your own proof before relying on it.
