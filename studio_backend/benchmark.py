"""Backend-only reproducible media baseline and opt-in hardware generation benchmark."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import time

from .service import Studio
from .contracts import (CreateProject, Render, InputRef, ReviewOptions, ProductionOptions,
                        ProductionStep, StepInput, RunDraft, ProductionRun, GenerationOptions, SoundOptions)
from tools.studio_runtime import find_tool


def ff(*args):
    subprocess.run([find_tool("ffmpeg"), "-v", "error", "-nostdin", *map(str,args)], check=True)


def save(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf8")


def media(s, take, out):
    row = s.store.take("benchmark", take)
    if not s.store.valid_blob(row["blob"]):
        raise ValueError("Invalid output blob")
    shutil.copyfile(s.store.blobs / row["blob"], out)
    return row["recipe"]["receipt"]


def neural_steps(args, references, audio_take=None, footage=None):
    """Explicit shot list: generate, check each take, conform, mix and check master."""
    prompts = args.shot or [args.prompt]
    options = GenerationOptions(retry_vision=args.vision, workflow=getattr(args,"workflow",None), quality=args.quality, negative_prompt=args.negative_prompt, steps=args.steps)
    gate = ReviewOptions(motion="moving", require_audio=args.role == "sync-audio",
                         vision=args.vision, sharpness="required" if args.quality == "production" else "off")
    steps, shot_sources = [], []
    anchors = {}
    for i, prompt in enumerate(prompts, 1):
        key = f"shot-{i:02}" if args.shot else "generate"
        if footage:
            source = StepInput(take=footage[i-1])
        else:
            source = StepInput(step=key)
        shot_sources.append(source)
        refs = references[i-1:i]
        if getattr(args, "identity_group", None):
            group = args.identity_group[i-1]
            if group != "-":
                if group in anchors:
                    refs = [StepInput(step=anchors[group])]
                else:
                    anchors[group] = key
        op = Render(capability="video.animate" if refs else "video.generate", slot=key,
                    prompt=prompt, role="image-to-video" if refs else args.role, bits=args.bits, frames=args.frames,
                    timeout_seconds=args.timeout, memory_wait_seconds=args.memory_wait,
                    generation=options, seed=41+i)
        if not footage:
            steps.append(ProductionStep(id=key, operation=op, sources=refs, attempts=getattr(args,"attempts",1)))
        if args.shot:
            steps.append(ProductionStep(id=f"qa-{i:02}", operation=Render(capability="video.review",
                slot=f"review-{i:02}", prompt=prompt, review=gate), sources=[source]))
    last = shot_sources[-1].step
    if args.shot:
        last = "compose"
        steps.append(ProductionStep(id=last, operation=Render(capability="video.compose", slot="edit"),
                     sources=shot_sources))
    if audio_take:
        steps.append(ProductionStep(id="mix", operation=Render(capability="video.sound", slot="mix"),
                     sources=[StepInput(step=last), StepInput(take=audio_take)]))
    return steps


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workflow", help="Owner-installed local ComfyUI workflow name")
    p.add_argument("--attempts", type=int, choices=range(1,9), default=1)
    p.add_argument("--neural", action="store_true", help="Use an existing benchmarked model pin; never install models")
    p.add_argument("--shot-image", type=Path, action="append", help="One opening image per --shot")
    p.add_argument("--image", type=Path, help="Optional original opening image for neural image-to-video")
    p.add_argument("--prompt", default="Original cinematic scene: a sailboat glides past a quiet stone harbour at dawn, with moving mist and reflections.")
    p.add_argument("--brief", help="Plan 2–6 action beats with the local rule-based director")
    p.add_argument("--continuity", help="Shared visual constraints for generation and review of all shots")
    p.add_argument("--shot", action="append", help="Repeat 2–6 times for a multi-shot edit; each prompt is a separate shot")
    p.add_argument("--footage", type=Path, action="append", help="Repeat with matching --shot prompts to review and assemble externally generated clips")
    p.add_argument("--remix", type=Path, help="Copy an existing master and rebuild its audio only")
    p.add_argument("--sound-plan", type=Path, help="SoundOptions JSON in layer order, without paths")
    p.add_argument("--track", type=Path, action="append", help="One local audio file per sound-plan layer")
    p.add_argument("--audio-file", type=Path, help="Optional user-provided audio mixed after assembly")
    p.add_argument("--quality", choices=["preview","production"], default="preview")
    p.add_argument("--negative-prompt", help="Modern Wan negative prompt override")
    p.add_argument("--steps", type=int, help="Modern Wan sampler override (20–80)")
    p.add_argument("--role", choices=["cinematic","animation","preview","sync-audio","image-to-video"])
    p.add_argument("--bits", type=int, choices=[4,8,16])
    p.add_argument("--frames", type=int, default=49)
    p.add_argument("--vision", choices=["off","optional","required"], default=None, help="Production defaults to required; off is an explicit human-review-only run")
    p.add_argument("--timeout", type=int, default=3600)
    p.add_argument("--memory-wait", type=int, help="Seconds to wait for memory (default: up to 600, bounded by job timeout)")
    p.add_argument("--identity-group", action="append", help="One group per shot. Repeat to anchor to first take, - to skip")
    p.add_argument("--auto-foley", choices=["mix", "replace"])
    p.add_argument("--foley-beat", action="append", help="Sound description per equal-duration beat")
    args = p.parse_args(argv)
    board = None
    if args.brief is not None:
        if not args.neural or args.shot or args.image:
            p.error("--brief requires --neural without --shot or --image")
        from tools import story_plan
        try:
            if not 2 <= len(story_plan.split_story(args.brief)) <= 6:
                p.error("Use 2–6 action lines or sentences for the benchmark")
            board = story_plan.compile_story(args.brief, frames=args.frames, transition="cuts",
                                             studio="animation" if args.role == "animation" else "cinema")
            args.shot = [shot["prompt"] for shot in story_plan.sequence(board)["shots"]]
        except ValueError as exc:
            p.error(str(exc))
    if args.identity_group and (not args.neural or not args.shot or args.shot_image or
            len(args.identity_group) != len(args.shot) or args.role == "sync-audio"):
        p.error("Use one --identity-group per neural shot without --shot-image or sync-audio")
    if args.foley_beat and not args.auto_foley:
        p.error("--foley-beat requires --auto-foley")
    if args.auto_foley:
        if args.track or args.sound_plan or args.audio_file or not (args.neural or args.remix or args.footage):
            p.error("Automatic Foley requires a video source without manual audio options")
        if args.remix and not args.foley_beat:
            p.error("Describe the existing master with --foley-beat")
        try:
            sound = SoundOptions(mode=args.auto_foley, foley=args.foley_beat or args.shot or [args.prompt])
        except ValueError as exc:
            p.error(str(exc))
    if args.remix and (args.neural or args.shot or args.footage or not (args.sound_plan or args.auto_foley)):
        p.error("--remix requires --sound-plan and replaces generation or shot assembly")
    if args.track or args.sound_plan:
        if not args.sound_plan or not args.track or args.audio_file or not (args.neural or args.footage or args.remix):
            p.error("Use --sound-plan with --track files and a video source, without --audio-file")
        try:
            sound = SoundOptions.model_validate_json(args.sound_plan.read_text(encoding="utf8"))
        except (ValueError, OSError) as exc:
            p.error(str(exc))
        if len(sound.layers) != len(args.track):
            p.error("Supply exactly one --track per layer")
    if (args.workflow or args.attempts > 1) and not args.neural:
        p.error("--workflow and retries require --neural")
    if args.shot_image and (args.image or not args.shot or len(args.shot_image) != len(args.shot)):
        p.error("Supply one --shot-image per --shot without --image")
    if args.image or args.shot_image:
        if not args.neural or args.role == "sync-audio":
            p.error("--image requires --neural and an image-capable role. Joint image/audio is unavailable")
        args.role = "image-to-video"
    elif args.role == "image-to-video" and not args.footage:
        p.error("Provide --image for image-to-video")
    if (args.quality == "production" or args.shot or args.audio_file or args.negative_prompt is not None or args.steps is not None) and not (args.neural or args.footage or args.remix):
        p.error("Generation profiles, shot prompts and audio import require --neural or --footage")
    if args.footage and (args.neural or args.image or not args.shot or len(args.footage)!=len(args.shot) or args.negative_prompt is not None or args.steps is not None or args.bits is not None):
        p.error("Use one --footage per --shot, without neural generation, image or sampler overrides")
    if args.shot and (not 2 <= len(args.shot) <= 6 or args.image):
        p.error("Use 2–6 --shot prompts without --image")
    if args.quality == "production" and args.vision == "optional":
        p.error("Production review requires vision or explicit --vision off for human review")
    if args.continuity:
        if not args.shot:
            p.error("--continuity requires --shot prompts")
        args.shot = [f"{prompt}\nShared continuity: {args.continuity}" for prompt in args.shot]
    if args.shot and len("\n".join(args.shot)) > 24000:
        p.error("Combined shot and continuity text exceeds the review prompt limit")
    args.vision = args.vision or ("required" if args.quality == "production" else "off")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    if board:
        save(out/"storyboard.json", {"board": board, "render_prompts": args.shot})
    s = Studio(out/"state")
    s.create(CreateProject(project="benchmark",title="Local production baseline",mode="autonomous"))
    summary = {"mode":"neural" if args.neural else "external footage" if args.footage else "synthetic integration", "hardware":s.engine_status()["hardware"],
               "creative_review":"pending", "generation_quality":args.quality, "vision":args.vision, "runs":[], "note":"Technical evidence only, not a professional-quality certification"}
    start = time.monotonic()
    try:
        if args.remix:
            original = s.import_asset("benchmark", "original", args.remix)
            steps = []
            args.prompt = "Preserve the supplied video during audio replacement."
            summary["mode"] = "remix"
        elif args.neural or args.footage:
            references = []
            if args.image:
                image = s.import_asset("benchmark","reference",args.image)
                references = [StepInput(take=image["id"])]
            for i, path in enumerate(args.shot_image or [], 1):
                image = s.import_asset("benchmark", f"reference-{i}", path)
                references.append(StepInput(take=image["id"]))
            audio_take = s.import_asset("benchmark","soundtrack",args.audio_file)["id"] if args.audio_file else None
            footage = [s.import_asset("benchmark",f"source-{i:02}",path)["id"]
                       for i,path in enumerate(args.footage or [],1)]
            steps = neural_steps(args, references, audio_take, footage)
        else:
            footage = []
            for i, pattern in enumerate(("testsrc2=s=320x192:r=24", "testsrc2=s=320x192:r=24,hue=h=90")):
                clip = out/f"fixture-{i+1}.mp4"
                ff("-f","lavfi","-i",pattern,"-frames:v",25,"-c:v","libx264","-threads",1,clip)
                take = s.import_asset("benchmark",f"footage-{i+1}",clip)
                footage.append(InputRef(take=take["id"]))
            draft = s.draft_run("benchmark",RunDraft(title="Two-shot synthetic film", expected_revision=0,
                prompt="An original moving test pattern.\nA second moving test pattern.",policy="technical-preview",
                footage=footage,production=ProductionOptions(quality="preview",vision="off",audio="source",faces="off")))
            steps = draft.steps
            audio = out/"fixture-tone.wav"
            ff("-f","lavfi","-i","sine=frequency=440:sample_rate=48000","-t",3,audio)
            voice = s.import_asset("benchmark","test-tone",audio)
            steps.append(ProductionStep(id="mix",operation=Render(capability="video.sound",slot="mix"),
                                         sources=[StepInput(step="film"),StepInput(take=voice["id"])]))
        if args.sound_plan or args.auto_foley:
            sources = [StepInput(take=original["id"]) if args.remix else StepInput(step=steps[-1].id)]
            for i, path in enumerate(args.track or []):
                take = s.import_asset("benchmark", f"track-{i}", path)
                sources.append(StepInput(take=take["id"]))
            steps.append(ProductionStep(id="mix", operation=Render(capability="video.sound",
                slot="mix", sound=sound), sources=sources))
            summary["mix"] = sound.model_dump()
        last = steps[-1].id
        steps.append(ProductionStep(id="qa",operation=Render(capability="video.review",slot="review",
            prompt="\n".join(args.shot or [args.prompt]) if args.neural or args.footage or args.remix else "Two moving synthetic test patterns",
            review=ReviewOptions(equal_shots=len(args.shot) if args.neural and args.shot else 1,
                                 motion="auto" if args.remix else "moving",require_audio=bool(args.auto_foley or args.sound_plan or not (args.neural or args.footage) or args.audio_file or args.role=="sync-audio"),vision=args.vision,
                                 sharpness="required" if args.quality=="production" else "off")),
            sources=[StepInput(step=last)]))
        plan = ProductionRun(title="Backend benchmark",expected_revision=0,policy="technical-preview",steps=steps)
        key = s.pipeline.create("benchmark",plan,"owner")["id"]
        for _ in range(len(steps)*5*args.attempts+2):
            result = s.work_once()
            row = s.pipeline.status("benchmark",key)
            if result:
                summary["runs"].append({"job":result["id"],"state":result["state"],"error":result["error"]})
            if row["state"] in ("completed_draft","waiting_review","blocked","cancelled"):
                break
        row = s.pipeline.status("benchmark",key)
        summary.update(state=row["state"], run=key, steps=row["steps"])
        # Preserve every generated candidate and every review, even when a shot gate
        # stops the run before the edit. Never label a rejected shot as the master.
        for step in row["steps"]:
            if not step["take"]:
                continue
            if step["id"].startswith("shot-") or step["id"] == "generate":
                receipt = media(s, step["take"], out / (step["id"] + ".mp4"))
                if "identity_reference" in receipt:
                    summary.setdefault("identity", {})[step["id"]] = receipt["identity_reference"]
            elif step["id"].startswith("qa-"):
                media(s, step["take"], out / (step["id"] + ".json"))
        candidate = next((r["take"] for r in row["steps"] if r["id"]==last),None)
        if candidate:
            summary["delivery"] = media(s,candidate,out/"master.mp4")
        qa = next((r["take"] for r in row["steps"] if r["id"]=="qa"),None)
        if qa:
            report = s.store.take("benchmark",qa)
            shutil.copyfile(s.store.blobs/report["blob"],out/"visual-review.json")
            summary["review"] = json.loads((out/"visual-review.json").read_text(encoding="utf8"))
        summary["status"] = "technical_pass" if row["state"]=="completed_draft" else "needs_review" if row["state"]=="waiting_review" else "blocked"
        if (args.auto_foley or args.identity_group or (args.quality == "production" and args.vision == "off")) and summary["status"] == "technical_pass":
            summary["status"] = "needs_review"
            summary["note"] = "Inspect appearance, action and audio before creative approval"
        if summary["status"] == "blocked":
            summary["error"] = next((r["error"] for r in reversed(row["steps"]) if r.get("error")), None)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
        summary.update(status="failed",error=str(exc))
    finally:
        summary["seconds"] = round(time.monotonic()-start,3)
        save(out/"benchmark.json",summary)
        print(json.dumps({"status":summary["status"],"report":str(out/"benchmark.json"),
                          "video":str(out/"master.mp4") if (out/"master.mp4").is_file() else None,
                          "seconds":summary["seconds"],
                          **({"error":summary["error"]} if summary.get("error") else {})},indent=2))
    return 0 if summary["status"]=="technical_pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
