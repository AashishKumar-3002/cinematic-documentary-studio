"""Durable, owner-authorized production plans over the shared immutable take graph."""
from __future__ import annotations

import json
from uuid import uuid4
from .contracts import ProductionRun, ProductionStep, RunDecision, Render, Selection, InputRef, ReviewOptions
from .store import Conflict, canonical, decode, now
from .adapters import registry

NEURAL = {"video.generate", "video.animate"}
NATIVE = {"production.film", "production.episode"}
ACTIVE_JOBS = {"queued", "running", "cancelling"}
TERMINAL = {"completed", "completed_draft", "cancelled"}
MAX_ACTIVE_RUNS = 32


def correction(evidence):
    advice = {
        "limited_motion": "Show the requested action progressing clearly from start to finish.",
        "possible_freeze": "Keep the subject moving continuously through the shot.",
        "possible_moving_region_blur": "Keep moving edges in sharp focus with minimal motion smear.",
        "black": "Maintain visible detail in shadows.",
        "white": "Preserve highlight detail.",
        "inaudible_audio": "Make the requested sound clearly audible.",
    }
    events = evidence.get("events") or {}
    fixes = [message for key, message in advice.items() if key in events]
    semantic = evidence.get("semantic") or {}
    if semantic.get("verdict") == "revise":
        for defect in semantic.get("defects", [])[:3]:
            fixes.append(f"Sample {defect['frame']}: {defect['issue'][:120]}")
        fixes.append(str(semantic.get("evidence", ""))[:300])
    for entity in (evidence.get("visual_continuity") or {}).get("entities", []):
        if entity.get("verdict") == "revise":
            fixes.append(f"Preserve {entity['entity']}: {entity['visible_details']}. "
                         f"Observed drift: {str(entity.get('evidence', ''))[:180]}")
    if "missing_audio" in events:
        fixes.append("Include the requested audible synchronized location sound.")
    return "Visual revision: " + (" ".join(fixes) or "Review the action and composition.")


class Pipeline:
    def __init__(self, studio):
        self.studio, self.store = studio, studio.store

    def create(self, project, plan: ProductionRun, actor):
        with self.store.db(True) as db:
            p = self.store.one(db, "SELECT * FROM project WHERE id=?", project)
            if p["revision"] != plan.expected_revision:
                raise Conflict("Bible changed; refresh the plan")
            if plan.policy != "manual" and (actor != "owner" or p["mode"] != "autonomous"):
                raise ValueError("Only owner-authorized autonomous projects may select drafts without manual review")
            if db.execute("SELECT count(*) FROM production_run WHERE state NOT IN ('completed','completed_draft','cancelled')").fetchone()[0] >= MAX_ACTIVE_RUNS:
                raise Conflict("Too many unfinished runs; complete or cancel an existing run")
            prior, slots = {}, set()
            for step in plan.steps:
                if step.id in prior or step.operation.slot in slots:
                    raise ValueError("Step IDs and destination slots must be unique within a run")
                if step.sources and step.operation.inputs:
                    raise ValueError("Use sources or operation.inputs, not both")
                kinds = []
                for ref in step.sources:
                    if (ref.take is None) == (ref.step is None):
                        raise ValueError("Each source must name exactly one take or earlier step")
                    if ref.step:
                        if ref.step not in prior:
                            raise ValueError("Sources must refer to an earlier step; cycles and forward references are not allowed")
                        earlier = prior[ref.step]
                        if ref.slot and ref.slot != earlier.operation.slot:
                            raise ValueError("Named slot does not match upstream step")
                        kinds.append(registry.output_kind(earlier.operation.capability))
                    else:
                        kinds.append(self._existing(db, project, ref.take, ref.slot))
                for ref in step.operation.inputs:
                    kinds.append(self._existing(db, project, ref.take, ref.slot))
                registry.validate(step.operation, kinds)
                slots.add(step.operation.slot)
                prior[step.id] = step
            key = uuid4().hex
            data = plan.model_dump(mode="json")
            data["initial_selections"] = {slot: self.store.current(db, project, slot) for slot in slots}
            db.execute("INSERT INTO production_run VALUES(?,?,?,?,?,?,?)",
                       (key, project, canonical(data), "active", now(), now(), None))
            for i, step in enumerate(plan.steps):
                db.execute("INSERT INTO production_step(run,ordinal,id,state) VALUES(?,?,?,?)",
                           (key, i, step.id, "pending"))
            self.store.event(db, project, actor, "run.create", {"run": key, "policy": plan.policy, "steps": len(plan.steps)})
        return self.status(project, key)

    def _existing(self, db, project, take, slot):
        row = self.store.take_row(db, project, take)
        if slot and (row["slot"] != slot or self.store.current(db, project, slot) != take):
            raise Conflict("Source slot is no longer selected")
        if self.store.stale(db, project, take):
            raise Conflict("Source take has stale dependencies")
        return row["kind"]

    def _run(self, db, project, key):
        return decode(self.store.one(db, "SELECT * FROM production_run WHERE project=? AND id=?", project, key), ["plan"])

    def status(self, project, key, offset=0, limit=30):
        if not 0 <= offset or not 1 <= limit <= 100:
            raise ValueError("Invalid run status page")
        with self.store.db() as db:
            row = self._run(db, project, key)
            plan = row.pop("plan")
            row.update(title=plan["title"], policy=plan["policy"], expected_revision=plan["expected_revision"],
                       step_count=len(plan["steps"]), next_offset=offset+limit if offset+limit<len(plan["steps"]) else None)
            row["steps"] = [dict(r) for r in db.execute(
                "SELECT * FROM production_step WHERE run=? ORDER BY ordinal LIMIT ? OFFSET ?", (key,limit,offset))]
            return row

    def plan_page(self, project, key, offset=0, chars=8000, revision=None):
        import hashlib
        with self.store.db() as db:
            body = canonical(self._run(db, project, key)["plan"])
        digest = hashlib.sha256(body.encode()).hexdigest()
        if revision and revision != digest:
            raise Conflict("Run plan revision changed")
        if not 0 <= offset <= len(body) or not 1 <= chars <= 12000:
            raise ValueError("Invalid run plan page")
        end = min(len(body),offset+chars)
        return {"run":key,"sha256":digest,"text":body[offset:end],"next_offset":end if end<len(body) else None,"total_chars":len(body)}

    def list(self, project, offset=0, limit=30):
        with self.store.db() as db:
            self.store.one(db, "SELECT id FROM project WHERE id=?", project)
            return [dict(r) for r in db.execute(
                "SELECT id,state,created,updated,error FROM production_run WHERE project=? ORDER BY created DESC,id LIMIT ? OFFSET ?",
                (project, limit, offset))]

    def _set_run(self, db, row, state, error=None):
        db.execute("UPDATE production_run SET state=?,updated=?,error=? WHERE id=?", (state, now(), error, row["id"]))
        if row["state"] != state or row.get("error") != error:
            self.store.event(db, row["project"], "orchestrator", "run."+state, {"run": row["id"], "error": error})

    def _set_step(self, db, row, state, **fields):
        fields = {"state": state, **fields}
        # Field names are internal constants, never request strings.
        db.execute("UPDATE production_step SET "+",".join(k+"=?" for k in fields)+" WHERE run=? AND id=?",
                   (*fields.values(), row["run"], row["id"]))

    def _job(self, db, project, key):
        return decode(self.store.one(db, "SELECT * FROM job WHERE project=? AND id=?", project, key), ["spec", "result"])

    def _resolve(self, db, run, step: ProductionStep):
        op = step.operation.model_dump()
        if step.sources:
            refs = []
            for ref in step.sources:
                if ref.step:
                    prior = self.store.one(db, "SELECT * FROM production_step WHERE run=? AND id=?", run["id"], ref.step)
                    if prior["state"] != "accepted" or not prior["take"]:
                        raise Conflict("Upstream step is not accepted")
                    row = self.store.take_row(db, run["project"], prior["take"])
                    # Dependencies always track upstream selection. Report nodes are data, not media.
                    refs.append({"take": row["id"], "slot": row["slot"]})
                else:
                    refs.append({"take": ref.take, "slot": ref.slot})
            op["inputs"] = refs
        return Render.model_validate(op)

    def _accept(self, db, run, step, row, take, actor, note):
        project = run["project"]
        self.store.select_in(db, project, step.operation.slot,
                             Selection(take=take, expected=run["plan"]["initial_selections"][step.operation.slot]), actor)
        self._set_step(db, row, "accepted", take=take, error=None)
        self.store.event(db, project, actor, "run.step.accept", {"run": run["id"], "step": step.id,
                         "take": take, "note": note, "draft": actor != "owner"})
        self._set_run(db, run, "active")

    def _block(self, db, run, row, reason):
        self._set_step(db, row, "blocked", error=reason)
        self._set_run(db, run, "blocked", reason)

    def _await(self, db, run, row, take, reason):
        self._set_step(db, row, "awaiting_review", take=take, error=reason)
        self._set_run(db, run, "waiting_review", reason)

    def _enqueue(self, db, run, step, row, *, retry=False):
        project = run["project"]
        op = self._resolve(db, run, step)
        last = self._job(db, project, row["job"]) if retry and row["job"] else None
        resume = None
        if last and last["state"] in ("failed", "deferred", "cancelled") and op.capability in NATIVE:
            resume = last["spec"].get("resume_from", last["id"])
            checkpoint = self.store.jobs / resume / "engine-report" / ("episode.json" if op.capability=="production.episode" else "job.json")
            if not checkpoint.is_file():
                resume = None
        if row["attempts"] and op.capability in NEURAL and not (last and last["state"] == "deferred"):
            changes = {"seed": (op.seed + row["attempts"]) % 2**31}
            if row.get("error") and str(row["error"]).startswith("Visual revision: "):
                changes["prompt"] = (op.prompt[:7000]+"\nCorrect only the following visual defects while preserving the original shot: "+
                                     str(row["error"])[17:817])
            op = op.model_copy(update=changes)
        kinds = [self.store.take_row(db, project, ref.take)["kind"] for ref in op.inputs]
        engine = registry.choose(self.studio.root, op, kinds)
        job = self.store.enqueue_in(db, project, op, "orchestrator", engine,
                                    retry_of=last["id"] if last else None, resume_from=resume)
        self._set_step(db, row, "queued", job=job, take=None, review_job=None,
                       attempts=row["attempts"]+1, error=None)
        self._set_run(db, run, "active")

    def _retry_or_review(self, db, run, step, row, take, reason):
        if run["plan"]["policy"] != "manual" and step.operation.capability in NEURAL and row["attempts"] < step.attempts:
            self._set_step(db, row, "pending", take=None, review_job=None, error=reason)
            self._set_run(db, run, "active")
            self.store.event(db, run["project"], "orchestrator", "run.step.regenerate",
                             {"run": run["id"], "step": step.id, "rejected": take, "reason": reason})
        else:
            self._await(db, run, row, take, reason)

    def advance(self, project, key):
        # One transaction claims/observes a step and writes the job and state together.
        # Multiple worker processes cannot schedule the same step twice.
        with self.store.db(True) as db:
            run = self._run(db, project, key)
            if run["state"] != "active":
                return
            p = self.store.one(db, "SELECT revision FROM project WHERE id=?", project)
            if p["revision"] != run["plan"]["expected_revision"]:
                self._set_run(db, run, "blocked", "Bible changed; create a revised plan")
                return
            rows = list(db.execute("SELECT * FROM production_step WHERE run=? ORDER BY ordinal", (key,)))
            # Earlier accepted media must still be the selected dependency; never silently rebuild on drift.
            for old in rows:
                if old["state"] != "accepted":
                    continue
                take = self.store.take_row(db, project, old["take"])
                if self.store.current(db, project, take["slot"]) != take["id"] or self.store.stale(db, project, take["id"]):
                    self._set_run(db, run, "blocked", "An accepted dependency changed; create a revised run")
                    return
            raw = next((r for r in rows if r["state"] != "accepted"), None)
            if raw is None:
                state = "completed" if run["plan"]["policy"] == "manual" else "completed_draft"
                self._set_run(db, run, state)
                return
            row = dict(raw)
            step = ProductionStep.model_validate(run["plan"]["steps"][row["ordinal"]])
            try:
                if row["state"] == "pending":
                    if row["attempts"] >= step.attempts:
                        self._block(db, run, row, "Attempt budget exhausted; create a revised plan")
                    else:
                        self._enqueue(db, run, step, row, retry=bool(row["job"]))
                    return
                if row["state"] == "reviewing":
                    review = self._job(db, project, row["review_job"])
                    if review["state"] in ACTIVE_JOBS:
                        return
                    if review["state"] != "succeeded":
                        self._await(db, run, row, row["take"], "Local review failed; manual assessment required")
                        return
                    evidence = self.store.take_row(db, project, review["result"]["take"])["recipe"]["receipt"]
                    visual = step.operation.visual_continuity
                    continuity = (evidence.get("visual_continuity") or {}).get("verdict")
                    if visual is not None:
                        # Even a technical-preview policy cannot bypass the continuity gate.
                        if continuity not in ("pass", "revise"):
                            self._await(db, run, row, row["take"], "Visual continuity requires owner review; no rerender")
                        elif run["plan"]["policy"] == "manual":
                            self._await(db, run, row, row["take"], "Owner review required")
                        elif evidence.get("semantic", {}).get("verdict") in ("unavailable", "uncertain") or evidence.get("sharpness", {}).get("verdict") == "unavailable":
                            self._await(db, run, row, row["take"], "Reviewer unavailable or uncertain; no rerender")
                        elif evidence["quality"] == "technical_pass" and continuity == "pass" and (
                                run["plan"]["policy"] == "technical-preview" or evidence.get("semantic", {}).get("verdict") == "pass"):
                            self._accept(db, run, step, row, row["take"], "orchestrator", "Continuity and technical draft gate")
                        else:
                            self._retry_or_review(db, run, step, row, row["take"], correction(evidence))
                        return
                    if evidence["quality"] == "technical_pass" and (run["plan"]["policy"] == "technical-preview"
                            or evidence.get("semantic", {}).get("verdict") == "pass"):
                        self._accept(db, run, step, row, row["take"], "orchestrator", "Local vision + technical draft gate")
                    elif evidence.get("semantic", {}).get("verdict") == "unavailable" or evidence.get("sharpness", {}).get("verdict") == "unavailable":
                        self._await(db, run, row, row["take"], "Reviewer unavailable; manual assessment required, no rerender")
                    else:
                        self._retry_or_review(db, run, step, row, row["take"], correction(evidence))
                    return
                if row["state"] != "queued":
                    return
                job = self._job(db, project, row["job"])
                if job["state"] in ACTIVE_JOBS:
                    return
                if job["state"] != "succeeded":
                    reason = job["error"] or job["state"]
                    # Deferred jobs are never busy-looped or burn through the seed budget.
                    if job["state"] == "deferred":
                        self._set_step(db, row, "blocked", attempts=max(0, row["attempts"]-1), error=reason)
                        self._set_run(db, run, "blocked", reason)
                    elif run["plan"]["policy"] != "manual" and step.operation.capability in NEURAL and row["attempts"] < step.attempts and job["state"] == "failed":
                        self._set_step(db, row, "pending", error=reason)
                    else:
                        self._block(db, run, row, reason)
                    return
                take = job["result"]["take"]
                result = self.store.take_row(db, project, take)
                receipt = result["recipe"]["receipt"]
                policy = run["plan"]["policy"]
                if step.operation.capability == "video.animate" and step.operation.visual_continuity:
                    visual = step.operation.visual_continuity
                    if not receipt.get("visual_binding"):
                        self._await(db, run, row, take, "Missing actual conditioning receipt; owner review required")
                        return
                    # Use the exact reference take IDs consumed by this attempt, never current replacements.
                    refs = [InputRef.model_validate(r) for r in job["spec"]["inputs"]]
                    review = Render(capability="video.review", slot=f"continuity-{key[:12]}-{row['ordinal']}-{row['attempts']}",
                                    inputs=[InputRef(take=take), *refs],
                                    prompt=job["spec"]["prompt"] + ("\nRequired composition: " + visual.framing if visual.framing else ""),
                                    visual_continuity=visual,
                                    review=ReviewOptions(vision="required" if policy == "local-vision" or visual.review_mode == "local-vision" else
                                        (step.operation.generation.retry_vision if step.operation.generation else "off"),
                                        motion="moving", require_audio=visual.require_audio,
                                        sharpness="required" if step.operation.generation and step.operation.generation.quality == "production" else "off"))
                    kinds = ["video"] + [self.store.take_row(db, project, ref.take)["kind"] for ref in refs]
                    engine = registry.choose(self.studio.root, review, kinds)
                    review_id = self.store.enqueue_in(db, project, review, "orchestrator", engine)
                    self._set_step(db, row, "reviewing", take=take, review_job=review_id)
                elif policy == "manual":
                    self._await(db, run, row, take, "Owner review required")
                elif receipt["quality"] != "technical_pass":
                    self._retry_or_review(db, run, step, row, take, "Native quality checks flagged the take")
                elif (policy == "technical-preview" and step.operation.capability in NEURAL
                      and step.attempts > 1 and step.operation.generation):
                    review = Render(capability="video.review", slot=f"gate-{key[:12]}-{row['ordinal']}-{row['attempts']}",
                                    inputs=[InputRef(take=take)], prompt=step.operation.prompt,
                                    review=ReviewOptions(vision=step.operation.generation.retry_vision, motion="moving",
                                        require_audio=step.operation.role == "sync-audio",
                                        sharpness="required" if step.operation.generation.quality == "production" else "off"))
                    engine = registry.choose(self.studio.root, review, ["video"])
                    review_id = self.store.enqueue_in(db, project, review, "orchestrator", engine)
                    self._set_step(db, row, "reviewing", take=take, review_job=review_id)
                elif policy == "technical-preview" or result["kind"] == "report":
                    self._accept(db, run, step, row, take, "orchestrator", "Explicit technical draft policy; not creative approval")
                elif result["kind"] == "video":
                    review = Render(capability="video.review", slot=f"review-{key[:12]}-{row['ordinal']}-{row['attempts']}",
                                    inputs=[InputRef(take=take)], prompt=step.operation.prompt,
                                    review=ReviewOptions(vision="required", motion="moving" if step.operation.capability in NEURAL else "auto",
                                        sharpness="required" if step.operation.generation and step.operation.generation.quality == "production" else "off"))
                    engine = registry.choose(self.studio.root, review, ["video"])
                    job_id = self.store.enqueue_in(db, project, review, "orchestrator", engine)
                    self._set_step(db, row, "reviewing", take=take, review_job=job_id)
                else:
                    self._await(db, run, row, take, "Local visual model cannot assess audio; owner review required")
            except (ValueError, KeyError, OSError) as exc:
                self._block(db, run, row, str(exc)[:600])

    def advance_all(self):
        with self.store.db() as db:
            rows = list(db.execute("SELECT project,id FROM production_run WHERE state='active' ORDER BY created,id"))
        for row in rows:
            self.advance(row["project"], row["id"])

    def decide(self, project, key, step_id, decision: RunDecision):
        with self.store.db(True) as db:
            run = self._run(db, project, key)
            row = dict(self.store.one(db, "SELECT * FROM production_step WHERE run=? AND id=?", key, step_id))
            if run["state"] != "waiting_review" or row["state"] != "awaiting_review" or row["take"] != decision.take:
                raise Conflict("Decision does not match the current review candidate")
            if self.store.one(db, "SELECT revision FROM project WHERE id=?", project)["revision"] != run["plan"]["expected_revision"]:
                raise Conflict("Bible changed; create a revised run")
            step = ProductionStep.model_validate(run["plan"]["steps"][row["ordinal"]])
            self.store.event(db, project, "owner", "take.feedback", {"take": decision.take, "note": decision.note,
                             "decision": "approve" if decision.action == "accept" else "reject"})
            if decision.action == "accept":
                self._accept(db, run, step, row, decision.take, "owner", decision.note)
            elif row["attempts"] < step.attempts:
                self._set_step(db, row, "pending", take=None, review_job=None, error="Visual revision: "+decision.note[:800])
                self._set_run(db, run, "active")
            else:
                self._block(db, run, row, "Attempt budget exhausted after rejection")
        return self.status(project, key)

    def resume(self, project, key):
        with self.store.db(True) as db:
            run = self._run(db, project, key)
            if run["state"] != "blocked" or self.store.one(db, "SELECT revision FROM project WHERE id=?", project)["revision"] != run["plan"]["expected_revision"]:
                raise Conflict("Only a blocked run with unchanged bible can resume")
            row = dict(self.store.one(db, "SELECT * FROM production_step WHERE run=? AND state='blocked' ORDER BY ordinal LIMIT 1", key))
            step = ProductionStep.model_validate(run["plan"]["steps"][row["ordinal"]])
            if row["attempts"] >= step.attempts:
                raise Conflict("Attempt budget exhausted; create a revised plan")
            self._set_step(db, row, "pending", error=None)
            self._set_run(db, run, "active")
        return self.status(project, key)

    def cancel(self, project, key):
        with self.store.db(True) as db:
            run = self._run(db, project, key)
            if run["state"] in TERMINAL:
                raise Conflict("Run is already terminal")
            for row in db.execute("SELECT job,review_job FROM production_step WHERE run=?", (key,)):
                for job in (row["job"], row["review_job"]):
                    if job:
                        db.execute("UPDATE job SET state=CASE WHEN state='queued' THEN 'cancelled' ELSE 'cancelling' END,updated=? "
                                   "WHERE id=? AND state IN ('queued','running')", (now(), job))
            self._set_run(db, run, "cancelled")
        return self.status(project, key)
