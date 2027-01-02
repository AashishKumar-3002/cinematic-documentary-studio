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


SOUND_DIRECTION = " Only natural location sounds. No speech, narration or music."


ANCHORS = {
    "clockmaker": {"kind": "character", "description": "The same elderly clockmaker as the reference, with unchanged facial design, hair, spectacles and outfit."},
    "clock": {"kind": "prop", "description": "The same brass clock as the reference, preserving dial count, shape, markings and casing."},
    "workshop": {"kind": "environment", "description": "The same workshop and workbench as the reference, preserving layout and recognizable materials."},
}


def production_plan(revision, bits=None, reference=None, review_mode="manual", continuity_only=False,
                    scene_audio=False, replace_native=False, audio_resource_mode="auto"):
    steps = []

    def add(key, cap, sources=(), **options):
        steps.append(ProductionStep(
            id=key, operation=Render(capability=cap, slot=key, **options),
            sources=[x if isinstance(x, StepInput) else StepInput(step=x) for x in sources],
            attempts=2 if cap in ("video.generate", "video.animate", "video.audio-direct") else 1,
        ))

    if reference:
        # The approved source remains unchanged. Every new shot uses the same
        # canonical take, not the immediately previous generated shot.
        for i, shot in enumerate(SHOTS[1:], 2):
            details = ({"clockmaker": "Visible sleeves and hands; do not require an off-screen face.",
                        "clock": "Original casing, controls and visible dial design.",
                        "workshop": "Visible workbench surface and surrounding workshop details."}
                       if i == 2 else
                       {"clockmaker": "Same visible face shape, hair, glasses and clothing.",
                        "clock": "Same casing and visible dial arrangement.",
                        "workshop": "Same recognizable workshop details in view."})
            # A single source contains the co-located hero and objects.
            refs = [{"entity": name, "input_index": 0, **anchor, "visible_details": details[name]}
                    for name, anchor in ANCHORS.items()]
            # Fixture-specific composition coordinates, not a model policy.
            # The crop is the opening CONDITION for inference, not an edit of
            # generated footage. The full reference remains identity evidence.
            framing = ("Tight detail of hands working beside the clock; no face in frame. "
                       "Hold the detail composition and show the hands completing the action."
                       if i == 2 else "Medium view of the clockmaker's face and clock; "
                       "start with the satisfied expression and move toward the clock.")
            opening_crop = {"x": .375, "y": .375, "width": .625, "height": .625} if i == 2 else None
            add(f"shot-{i}", "video.animate", [StepInput(take=reference)],
                prompt=shot + SOUND_DIRECTION + " Start in the supplied composition; avoid repeating the establishing action.",
                role="image-to-video", visual_continuity={"primary": "clockmaker", "references": refs,
                    "review_mode": review_mode, "require_audio": not replace_native,
                    "opening_crop": opening_crop, "framing": framing},
                bits=bits, frames=81, seed=41+i, timeout_seconds=7200,
                memory_wait_seconds=3600, generation={"quality": "production"})
        add("compose", "video.compose", [StepInput(take=reference), "shot-2", "shot-3"])
    else:
        for i, shot in enumerate(SHOTS, 1):
            add(f"shot-{i}", "video.generate", prompt=shot + SOUND_DIRECTION, role="cinematic" if replace_native else "sync-audio",
                bits=bits, frames=81, seed=41+i, timeout_seconds=7200,
                memory_wait_seconds=3600,
                generation={"quality": "production", "retry_vision": "off"})
        add("compose", "video.compose", ["shot-1", "shot-2", "shot-3"])
    if continuity_only and not scene_audio:
        return ProductionRun(title=TITLE, expected_revision=revision,
                             policy="technical-preview", steps=steps)
    # Prefer native sound; resolve an absent/inaudible cue only with approved
    # installed resources. Do not authorize downloading or mask failures.
    add("audio", "video.audio-direct", ["compose"], timeout_seconds=7200, audio_direction={
        "memory_wait_seconds": 600,
        "policy": {"resource_mode": audio_resource_mode, "mode": "auto"},
        "score": {"native_mix": "replace" if replace_native else "preserve", "cues": [
            {"key": "clock-ticking-workshop", "kind": "bed", "start": 0.0, "duration": 10.125,
             "description": "One continuous quiet wooden workshop acoustic, steady natural antique clock ticks. No hiss, buzzing, music, chimes or voices. Do not restart ambience on the cuts.",
             "gain": .55},
            {"key": "workbench-contact", "kind": "effect", "start": 0.0, "duration": 3.375,
             "description": "Soft close contact of fingers, sleeves and small brass clock parts on wooden workbench, only when visible."},
            {"key": "clock-winding", "kind": "effect", "start": 3.375, "duration": 3.375,
             "description": "Quiet precise mechanical ratchet clicks and delicate metallic tool movement synchronized to the visible working hands."},
            {"key": "hands-lowering", "kind": "effect", "start": 6.75, "duration": 3.375,
             "description": "Very subtle sleeve and hand movement as the work ends; no invented chime or dialogue."},
        ]},
    })
    if scene_audio:
        return ProductionRun(title=TITLE, expected_revision=revision, policy="technical-preview", steps=steps)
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
    # Export the continuity review evidence next to the candidate.
    for step in state["steps"]:
        if not step.get("review_job"):
            continue
        job = studio.store.job(PROJECT, step["review_job"])
        if not job.get("result"):
            continue
        receipt = studio.store.take(PROJECT, job["result"]["take"])["recipe"]["receipt"]
        visual = receipt.get("visual_continuity")
        if not visual:
            continue
        folder = studio.store.directory / receipt["report"]
        target = out/(step["id"]+"-continuity")
        target.mkdir(exist_ok=True)
        shutil.copyfile(folder, target/"review.json")
        from studio_backend.adapters.visual_continuity import digest
        for row in visual["entities"] + visual["samples"]:
            name = row.get("sample") or row["file"]
            source = folder.parent/name
            if Path(name).name == name and digest(source) == (row.get("sample_sha256") or row["sha256"]):
                shutil.copyfile(source, target/name)
    # Report and retain the actual finishing candidate even before manual
    # review. Never alias a rejected output to the name of the final master.
    if state["state"] == "completed_draft":
        final = next((x for x in state["steps"] if x["id"] == "finish"),
                     next((x for x in state["steps"] if x["id"] == "audio"),
                          next(x for x in state["steps"] if x["id"] == "compose")))
        media(studio, final["take"], out/"master.mp4")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--bits", type=int, choices=[4,8,16])
    parser.add_argument("--plan-only", action="store_true")
    decision = parser.add_mutually_exclusive_group()
    decision.add_argument("--accept", metavar="STEP", help="Explicit acceptance after owner review")
    decision.add_argument("--reject", metavar="STEP", help="Retry only this shot after owner feedback")
    decision.add_argument("--retry-blocked", action="store_true", help="Resume only the blocked step within its existing attempt budget")
    parser.add_argument("--reference", type=Path, help="Approved first shot; condition subsequent shots on it")
    parser.add_argument("--continuity-review", choices=["manual", "local-vision"], default="manual")
    parser.add_argument("--continuity-only", action="store_true", help="Stop after assembling the approved continuity test shots")
    parser.add_argument("--scene-audio", action="store_true", help="Run the audio director after composition, stop before finishing")
    parser.add_argument("--replace-native", action="store_true", help="Request a complete new scene mix, not a partial overlay; use only for no-dialogue footage or a complete dialogue score")
    parser.add_argument("--audio-resource-mode", choices=["auto", "low", "balanced", "quality"], default="auto")
    parser.add_argument("--note", default="Owner inspected this candidate for the validation run.")
    args = parser.parse_args(argv)
    out = args.out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    keyfile = out/"run-id"
    if not keyfile.exists() and args.replace_native and args.continuity_only and not args.scene_audio:
        parser.error("--replace-native requires audio direction; add --scene-audio")
    if not keyfile.exists() and args.continuity_only and not args.reference:
        parser.error("--continuity-only requires the approved first shot (--reference)")
    if not keyfile.exists() and (args.accept or args.reject or args.retry_blocked):
        parser.error("No existing run to review")
    if not keyfile.exists() and (out/"state").exists():
        parser.error("Existing state without a run-id; inspect it rather than creating a duplicate")
    studio = Studio(out/"state")
    if not keyfile.exists():
        studio.create(CreateProject(project=PROJECT, title=TITLE, mode="autonomous"))
        reference = studio.import_asset(PROJECT, "canonical-shot", args.reference)["id"] if args.reference else None
        project = studio.update_bible(PROJECT, Bible(
            expected_revision=0,
            brief="A three-shot original workshop scene about winding a clock.",
            style="Cinematic live-action, warm amber window light, sharp natural detail.",
            continuity={"subject": "Use the approved visual anchors without recasting." if reference else CONTINUITY},
            visual_anchors={name: {**anchor, "take": reference} for name, anchor in ANCHORS.items()} if reference else {},
            constraints=["No music or speech", "Natural action and synchronized location sound"],
            acceptance=["Consistent clock and character", "Clear actions and stable anatomy",
                        "Audible, relevant sound", "Clean cuts and preserved timing"],
        ))
        plan = production_plan(project["revision"], args.bits, reference, args.continuity_review, args.continuity_only,
                               args.scene_audio, args.replace_native, args.audio_resource_mode)
        key = studio.pipeline.create(PROJECT, plan, "owner")["id"]
        keyfile.write_text(key, encoding="utf8")
        (out/"plan.json").write_text(plan.model_dump_json(indent=2), encoding="utf8")
    key = keyfile.read_text(encoding="utf8").strip()
    state = save_status(studio, key, out)
    if args.plan_only:
        print(json.dumps({"run": key, "state": state["state"], "report": str(out/"plan.json")}))
        return 0
    if args.retry_blocked:
        studio.pipeline.resume(PROJECT, key)
    if args.accept or args.reject:
        candidates = [r for r in state["steps"] if r["id"] == (args.accept or args.reject) and
                      r["state"] == "awaiting_review" and r["take"]]
        if len(candidates) != 1:
            parser.error("The specified step is not awaiting review")
        studio.pipeline.decide(PROJECT, key, args.accept or args.reject, RunDecision(
            take=candidates[0]["take"], action="accept" if args.accept else "reject", note=args.note))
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
