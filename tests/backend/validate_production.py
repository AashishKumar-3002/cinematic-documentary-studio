"""Opt-in, real-device production validation; no provisioning or paid services.

Run with python -m tests.backend.validate_production --out DIRECTORY --bits 4.
The same directory resumes the saved run. Explicitly accept a reviewed step
with --accept STEP; never bypass an unresolved or failed quality gate.
"""
import argparse
import json
from pathlib import Path
import shutil

from studio_backend.benchmark import media
from studio_backend.contracts import (
    Bible, CreateProject, ProductionRun, ProductionStep, Render, RunDecision, StepInput,
)
from studio_backend.service import Studio


PROJECT = "benchmark"
TITLE = "The clockmaker"
CONTINUITY = (
    "One elderly clockmaker with short silver hair, round spectacles, navy knit "
    "sweater and brown leather apron. The same brass mechanical mantel clock "
    "with a cream dial and black hands, in a warm wooden workshop."
)
SHOTS = [
    "Medium shot. The clockmaker carefully sets the brass clock on his workbench "
    "and steadies it. Audible soft contact and quiet ticking.",
    "Close-up. The same clockmaker's hands gently turn the clock's winding key. "
    "Visible continuous rotation of the key, accurate hand anatomy and synchronized "
    "metallic ratchet clicks.",
    "Medium close-up. The clockmaker watches the clock, smiles gently and lowers "
    "his hands as the pendulum swings. Audible ticking and a soft mechanical chime.",
]


def production_plan(revision, bits=None):
    steps = []

    def add(key, cap, sources=(), **options):
        steps.append(ProductionStep(
            id=key, operation=Render(capability=cap, slot=key, **options),
            sources=[StepInput(step=x) for x in sources],
            attempts=2 if cap == "video.generate" else 1,
        ))

    for i, shot in enumerate(SHOTS, 1):
        add(f"shot-{i}", "video.generate", prompt=shot, role="sync-audio",
            bits=bits, frames=81, seed=41+i, timeout_seconds=7200,
            memory_wait_seconds=3600,
            generation={"quality": "production", "retry_vision": "off"})
    add("compose", "video.compose", ["shot-1", "shot-2", "shot-3"])
    # Prefer native sound; resolve an absent/inaudible cue only with approved
    # installed resources. Do not authorize downloading or mask failures.
    add("audio", "video.audio-direct", ["compose"], audio_direction={
        "policy": {"resource_mode": "auto", "mode": "auto"},
        "score": {"cues": [
            {"key": "workbench-contact", "kind": "effect", "start": 0.0, "duration": 3.2},
            {"key": "clock-winding", "kind": "effect", "start": 3.375, "duration": 3.2},
            {"key": "clock-chime", "kind": "effect", "start": 6.75, "duration": 3.2},
        ]},
    })
    add("finish", "video.finish", ["audio"], timeout_seconds=14400, finishing={
        "resolution": "1080p", "fps": 48, "style": "cinematic", "cadence": "smooth",
        "upscaler": {"mode": "strict", "provider": "realesrgan"},
        "interpolator": {"mode": "strict", "provider": "rife"},
        "window_frames": 8, "overlap": 2, "faces": "auto", "compare": True,
    })
    add("qa", "video.review", ["finish"], prompt=CONTINUITY+"\n"+"\n".join(SHOTS),
        review={"motion": "moving", "equal_shots": 3, "require_audio": True,
                "vision": "off", "sharpness": "required"})
    return ProductionRun(title=TITLE, expected_revision=revision,
                         policy="technical-preview", steps=steps)


def save_status(studio, key, out):
    state = studio.pipeline.status(PROJECT, key)
    (out/"run.json").write_text(json.dumps(state, indent=2), encoding="utf8")
    return state


def export_candidates(studio, state, out):
    for step in state["steps"]:
        if not step["take"]:
            continue
        row = studio.store.take(PROJECT, step["take"])
        destination = out / (step["id"] + row["extension"])
        receipt = media(studio, step["take"], destination)
        if receipt.get("report") and row["kind"] != "report":
            source = studio.store.directory / receipt["report"]
            if source.is_file():
                shutil.copyfile(source, out/(step["id"]+".json"))
    # Report and retain the actual finishing candidate even before manual
    # review. Never alias a rejected output to the name of the final master.
    if state["state"] == "completed_draft":
        final = next(x for x in state["steps"] if x["id"] == "finish")
        media(studio, final["take"], out/"master.mp4")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--bits", type=int, choices=[4,8,16])
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--accept", metavar="STEP", help="Explicit acceptance after owner review")
    parser.add_argument("--note", default="Owner inspected this candidate for the validation run.")
    args = parser.parse_args(argv)
    out = args.out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    keyfile = out/"run-id"
    if not keyfile.exists() and args.accept:
        parser.error("No existing run to review")
    if not keyfile.exists() and (out/"state").exists():
        parser.error("Existing state without a run-id; inspect it rather than creating a duplicate")
    studio = Studio(out/"state")
    if not keyfile.exists():
        studio.create(CreateProject(project=PROJECT, title=TITLE, mode="autonomous"))
        project = studio.update_bible(PROJECT, Bible(
            expected_revision=0,
            brief="A three-shot original workshop scene about winding a clock.",
            style="Cinematic live-action, warm amber window light, sharp natural detail.",
            continuity={"subject": CONTINUITY},
            constraints=["No music or speech", "Natural action and synchronized location sound"],
            acceptance=["Consistent clock and character", "Clear actions and stable anatomy",
                        "Audible, relevant sound", "Clean cuts and preserved timing"],
        ))
        plan = production_plan(project["revision"], args.bits)
        key = studio.pipeline.create(PROJECT, plan, "owner")["id"]
        keyfile.write_text(key, encoding="utf8")
        (out/"plan.json").write_text(plan.model_dump_json(indent=2), encoding="utf8")
    key = keyfile.read_text(encoding="utf8").strip()
    state = save_status(studio, key, out)
    if args.plan_only:
        print(json.dumps({"run": key, "state": state["state"], "report": str(out/"plan.json")}))
        return 0
    if args.accept:
        candidates = [r for r in state["steps"] if r["id"] == args.accept and
                      r["state"] == "awaiting_review" and r["take"]]
        if len(candidates) != 1:
            parser.error("The specified step is not awaiting review")
        studio.pipeline.decide(PROJECT, key, args.accept, RunDecision(
            take=candidates[0]["take"], action="accept", note=args.note))
    while True:
        state = save_status(studio, key, out)
        if state["state"] != "active":
            break
        step = next((r for r in state["steps"] if r["state"] != "accepted"), None)
        print("Working:", step["id"] if step else "finalization", flush=True)
        job = studio.work_once()
        if job is None:
            break
        print(job["id"], job["state"], job.get("error") or "", flush=True)
    state = save_status(studio, key, out)
    export_candidates(studio, state, out)
    print(json.dumps({"state": state["state"], "report": str(out/"run.json"),
        "steps": [{k: r[k] for k in ("id", "state", "error")} for r in state["steps"]],
        "video": str(out/"master.mp4") if (out/"master.mp4").is_file() else None}, indent=2))
    return 0 if state["state"] == "completed_draft" else 2


if __name__ == "__main__":
    raise SystemExit(main())
