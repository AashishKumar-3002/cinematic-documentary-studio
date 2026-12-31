"""Backend-only reproducible media baseline and opt-in hardware generation benchmark."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import time

from .service import Studio
from .contracts import (CreateProject, Render, InputRef, ReviewOptions, ProductionOptions,
                        ProductionStep, StepInput, RunDraft, ProductionRun)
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


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--neural", action="store_true", help="Use an existing benchmarked model pin; never install models")
    p.add_argument("--image", type=Path, help="Optional original opening image for neural image-to-video")
    p.add_argument("--prompt", default="Original cinematic scene: a sailboat glides past a quiet stone harbour at dawn, with moving mist and reflections.")
    p.add_argument("--role", choices=["cinematic","animation","preview","sync-audio","image-to-video"])
    p.add_argument("--bits", type=int, choices=[4,8,16])
    p.add_argument("--frames", type=int, default=49)
    p.add_argument("--vision", choices=["off","optional","required"], default="off")
    p.add_argument("--timeout", type=int, default=3600)
    p.add_argument("--memory-wait", type=int, help="Seconds to wait for memory (default: up to 600, bounded by job timeout)")
    args = p.parse_args(argv)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    s = Studio(out/"state")
    s.create(CreateProject(project="benchmark",title="Local production baseline",mode="autonomous"))
    summary = {"mode":"neural" if args.neural else "synthetic integration", "hardware":s.engine_status()["hardware"],
               "creative_review":"pending", "runs":[], "note":"Technical evidence only, not a professional-quality certification"}
    start = time.monotonic()
    try:
        if args.neural:
            references = []
            if args.image:
                image = s.import_asset("benchmark","reference",args.image)
                references = [StepInput(take=image["id"])]
            op = Render(capability="video.animate" if references else "video.generate",slot="master",
                        prompt=args.prompt,role=args.role,bits=args.bits,frames=args.frames,timeout_seconds=args.timeout,
                        memory_wait_seconds=args.memory_wait)
            steps = [ProductionStep(id="generate",operation=op,sources=references)]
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
        last = steps[-1].id
        steps.append(ProductionStep(id="qa",operation=Render(capability="video.review",slot="review",
            prompt=args.prompt if args.neural else "Two moving synthetic test patterns",
            review=ReviewOptions(motion="moving",require_audio=not args.neural or args.role=="sync-audio",vision=args.vision)),
            sources=[StepInput(step=last)]))
        plan = ProductionRun(title="Backend benchmark",expected_revision=0,policy="technical-preview",steps=steps)
        key = s.pipeline.create("benchmark",plan,"owner")["id"]
        for _ in range(len(steps)*3+2):
            result = s.work_once()
            row = s.pipeline.status("benchmark",key)
            if result:
                summary["runs"].append({"job":result["id"],"state":result["state"],"error":result["error"]})
            if row["state"] in ("completed_draft","waiting_review","blocked","cancelled"):
                break
        row = s.pipeline.status("benchmark",key)
        summary.update(state=row["state"], run=key, steps=row["steps"])
        candidate = next((r["take"] for r in row["steps"] if r["id"]==last),None)
        if candidate:
            summary["delivery"] = media(s,candidate,out/"master.mp4")
        qa = next((r["take"] for r in row["steps"] if r["id"]=="qa"),None)
        if qa:
            report = s.store.take("benchmark",qa)
            shutil.copyfile(s.store.blobs/report["blob"],out/"visual-review.json")
            summary["review"] = json.loads((out/"visual-review.json").read_text(encoding="utf8"))
        summary["status"] = "technical_pass" if row["state"]=="completed_draft" else "needs_review" if row["state"]=="waiting_review" else "blocked"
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
