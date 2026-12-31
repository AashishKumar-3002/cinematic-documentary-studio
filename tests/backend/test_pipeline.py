"""Run orchestration, typed adapters, authorization and real media regression tests."""
import json
from pathlib import Path
import tempfile
import unittest
import shutil
import subprocess
from unittest.mock import patch

from fastapi.testclient import TestClient
from studio_backend.api import create_app
from studio_backend.contracts import (
    Bible, CreateProject, InputRef, ProductionOptions, ProductionRun, ProductionStep,
    Render, ReviewOptions, RunDecision, RunDraft, Selection, StepInput, PerformanceOptions, LipsyncOptions, MouthKey,
)
from studio_backend.service import Studio
from studio_backend.store import Conflict
from studio_backend.adapters import registry


HAS_MEDIA = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.s = Studio(self.root / "data")
        self.s.create(CreateProject(project="p", title="Film", workflow="fiction", mode="autonomous"))

    def fake(self, slot, kind):
        path = self.root / (slot + {"image": ".png", "video": ".mp4", "audio": ".wav"}[kind])
        path.write_bytes(slot.encode())
        return self.s.store.import_take("p", slot, path, kind)

    def plan(self, source, policy="manual", attempts=1):
        return ProductionRun(title="Two shots", expected_revision=0, policy=policy, steps=[
            ProductionStep(id="shot", operation=Render(capability="video.hold", slot="shot"),
                           sources=[StepInput(take=source["id"])], attempts=attempts),
            ProductionStep(id="cut", operation=Render(capability="video.compose", slot="master"),
                           sources=[StepInput(step="shot"), StepInput(step="shot")]),
        ])

    def completed_job(self, result_kind="video", quality="technical_pass"):
        job = self.s.store.claim()
        self.assertIsNotNone(job)
        path = self.root / "output.mp4"
        path.write_bytes(job["id"].encode())
        return self.s.store.finish(job, result={"kind": result_kind, "blob": self.s.store.save_blob(path),
            "extension": ".mp4", "receipt": {"quality": quality}})

    def test_manual_gate_and_resume_after_restart(self):
        source = self.fake("source", "image")
        run = self.s.pipeline.create("p", self.plan(source), "agent")["id"]
        with patch.object(registry, "choose", return_value="cut-room"):
            self.s.pipeline.advance("p", run)
            self.s.pipeline.advance("p", run)
            self.assertEqual(len(self.s.store.list_jobs("p")), 1)
            result = self.completed_job()
            self.s = Studio(self.root / "data")
            self.s.pipeline.advance("p", run)
            row = self.s.pipeline.status("p", run)
            self.assertEqual(row["state"], "waiting_review")
            candidate = result["result"]["take"]
            self.assertFalse(self.s.store.take("p", candidate)["selected"])
            self.s.pipeline.decide("p", run, "shot", RunDecision(take=candidate, action="accept", note="Reviewed"))
            self.s.pipeline.advance("p", run)
            second = self.completed_job()
            self.s.pipeline.advance("p", run)
            self.s.pipeline.decide("p", run, "cut", RunDecision(take=second["result"]["take"], action="accept", note="Reviewed cut"))
            self.s.pipeline.advance("p", run)
            self.assertEqual(self.s.pipeline.status("p", run)["state"], "completed")
            self.assertTrue(self.s.store.take("p", second["result"]["take"])["selected"])

    def test_autonomy_requires_owner_and_revision(self):
        source = self.fake("source", "image")
        plan = self.plan(source, "technical-preview")
        with self.assertRaises(ValueError):
            self.s.pipeline.create("p", plan, "agent")
        run = self.s.pipeline.create("p", plan, "owner")["id"]
        self.s.update_bible("p", Bible(expected_revision=0, brief="Changed intent"))
        self.s.pipeline.advance("p", run)
        self.assertEqual(self.s.pipeline.status("p", run)["state"], "blocked")
        self.assertEqual(self.s.store.list_jobs("p"), [])
        with self.assertRaises(Conflict):
            self.s.pipeline.resume("p", run)

    def test_invalid_graph_and_options(self):
        source = self.fake("source", "image")
        plan = self.plan(source)
        plan.steps[0].sources = [StepInput(step="cut")]
        with self.assertRaises(ValueError):
            self.s.pipeline.create("p", plan, "owner")
        with self.assertRaises(ValueError):
            registry.validate(Render(capability="video.sound", slot="sound"), ["video", "image"])
        with self.assertRaises(ValueError):
            registry.validate(Render(capability="video.hold", slot="shot", prompt="unsupported"), ["image"])

    def test_rejection_budget_and_deferred_retry(self):
        source = self.fake("source", "image")
        run = self.s.pipeline.create("p", self.plan(source, attempts=2), "owner")["id"]
        with patch.object(registry, "choose", return_value="cut-room"):
            self.s.pipeline.advance("p", run)
            job = self.s.store.claim()
            self.s.store.finish(job, error="Memory busy", deferred=True)
            self.s.pipeline.advance("p", run)
            row = self.s.pipeline.status("p", run)
            self.assertEqual(row["state"], "blocked")
            self.assertEqual(row["steps"][0]["attempts"], 0)
            self.s.pipeline.resume("p", run)
            self.s.pipeline.advance("p", run)
            result = self.completed_job(quality="needs_review")
            self.s.pipeline.advance("p", run)
            take = result["result"]["take"]
            self.s.pipeline.decide("p", run, "shot", RunDecision(take=take, action="reject", note="Bad framing"))
            self.s.pipeline.advance("p", run)
            result2 = self.completed_job(quality="needs_review")
            self.s.pipeline.advance("p", run)
            self.s.pipeline.decide("p", run, "shot", RunDecision(take=result2["result"]["take"], action="reject", note="Still bad"))
            self.assertEqual(self.s.pipeline.status("p", run)["state"], "blocked")
            self.assertFalse(self.s.store.take("p", take)["selected"])
            with self.assertRaises(Conflict):
                self.s.pipeline.resume("p", run)

    def test_running_cancel_and_retry(self):
        source = self.fake("source", "image")
        job = self.s.store.enqueue("p", Render(capability="video.hold", slot="shot",
            inputs=[InputRef(take=source["id"])]), "owner", "cut-room")
        claimed = self.s.store.claim()
        self.assertEqual(self.s.store.cancel("p", job["id"], "owner")["state"], "cancelling")
        self.assertEqual(self.s.store.finish(claimed, error="stopped")["state"], "cancelled")
        retry = self.s.store.retry("p", job["id"])
        self.assertNotEqual(retry["id"], job["id"])
        self.assertEqual(retry["spec"]["retry_of"], job["id"])

    def test_http_agent_and_context_budget(self):
        source = self.fake("source", "image")
        c = TestClient(create_app(self.s, "o"*40, "a"*40), base_url="http://127.0.0.1")
        agent, owner = {"Authorization":"Bearer "+"a"*40}, {"Authorization":"Bearer "+"o"*40}
        data = self.plan(source, "technical-preview").model_dump(mode="json")
        self.assertEqual(c.post("/v1/projects/p/runs", json=data, headers=agent).status_code, 422)
        self.assertEqual(c.post("/v1/projects/p/runs", json=data, headers=owner).status_code, 201)
        context = self.s.context("p", "anime action camera", "direction", 4000)
        self.assertLessEqual(len(json.dumps(context, ensure_ascii=False, separators=(",", ":"))), 4000)
        self.assertTrue(context["lead_skill"])
        self.assertTrue(self.s.knowledge.resources(context["lead_skill"]))

    @unittest.skipUnless(HAS_MEDIA, "FFmpeg/FFprobe required")
    def test_real_auto_sound_review_and_artifact(self):
        image = self.root/"image.png"
        audio = self.root/"tone.wav"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=c=blue:s=160x90",
                        "-frames:v","1","-threads","1",str(image)], check=True)
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=frequency=440:sample_rate=48000",
                        "-t","3",str(audio)], check=True)
        pic = self.s.import_asset("p", "source", image)
        sound = self.s.import_asset("p", "sound", audio)
        plan = ProductionRun(title="Actual finished media", expected_revision=0, policy="technical-preview", steps=[
            ProductionStep(id="shot", operation=Render(capability="video.hold",slot="shot"), sources=[StepInput(take=pic["id"])]),
            ProductionStep(id="mix", operation=Render(capability="video.sound",slot="master"),
                           sources=[StepInput(step="shot"),StepInput(take=sound["id"])]),
            ProductionStep(id="qa", operation=Render(capability="video.review",slot="review",
                            review=ReviewOptions(require_audio=True, motion="hold")), sources=[StepInput(step="mix")]),
        ])
        key = self.s.pipeline.create("p", plan, "owner")["id"]
        for _ in range(6):
            result = self.s.work_once()
            if result and result["state"] != "succeeded":
                self.fail(str(result)+"\n"+self.s.job_log("p",result["id"])["text"])
            if self.s.pipeline.status("p", key)["state"] == "completed_draft":
                break
        row = self.s.pipeline.status("p", key)
        self.assertEqual(row["state"], "completed_draft", row)
        report = json.loads(self.s.report_page("p",row["steps"][-1]["take"])["text"])
        self.assertEqual(report["status"], "technical_pass")
        self.assertTrue(report["audio"])
        self.assertGreater(report["audio_meter"]["mean_volume"], -55)
        self.assertEqual(report["semantic"]["verdict"],"not_checked")

    @unittest.skipUnless(HAS_MEDIA and registry.production_python(Path(__file__).resolve().parents[2]), "Local production dependencies required")
    def test_native_film_from_approved_storyboard_and_existing_footage(self):
        clip = self.root / "source.mp4"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=160x96:r=24","-frames:v","25",
                        "-c:v","libx264","-threads","1",str(clip)], check=True)
        src = self.s.import_asset("p","footage",clip)
        draft = self.s.draft_run("p", RunDraft(title="Native film", expected_revision=0, prompt="An abstract test pattern.",
            production=ProductionOptions(quality="preview", vision="off", audio="source", faces="off"),
            policy="technical-preview", footage=[InputRef(take=src["id"])]))
        run = self.s.pipeline.create("p", draft, "owner")["id"]
        for _ in range(4):
            result = self.s.work_once()
            if result and result["state"] != "succeeded":
                self.fail(str(result)+"\n"+self.s.job_log("p",result["id"])["text"])
            row = self.s.pipeline.status("p", run)
            if row["state"] in ("completed_draft","waiting_review"):
                break
        row = self.s.pipeline.status("p",run)
        self.assertIn(row["state"], ("completed_draft","waiting_review"), row)
        take = self.s.store.take("p",row["steps"][1]["take"])
        self.assertEqual(take["kind"],"video")
        self.assertTrue(self.s.store.valid_blob(take["blob"]))
        self.assertEqual(take["inputs"][0]["take"],row["steps"][0]["take"])

    def test_localized_motion_verification_and_frozen_rejection(self):
        from tools import local_cut

        n, w, h = 12, 96, 54
        probe = json.dumps({"streams": [{"codec_type": "video", "nb_read_frames": str(n),
                                        "r_frame_rate": "24/1"}]}).encode()
        still = bytes(w*h)
        moved = bytearray(still)
        # A small but visibly moving patch: below the global mean cutoff.
        for y in range(10, 13):
            for x in range(9, 12):
                moved[y*w+x] = 100
        visible = still + bytes(moved)*(n-1)
        with patch.object(local_cut, "run", side_effect=[probe, visible]):
            result = local_cut.verify(Path("fixture.mp4"), 24, n, moving=True, localized=True)
        self.assertEqual(result["local_motion_frames"], n-1)
        for raw in (still*n, still*(n-1)+bytes(moved),
                    still+bytes([100])+still[1:]+still*(n-2)):
            with patch.object(local_cut, "run", side_effect=[probe, raw]):
                with self.assertRaises(local_cut.NoVisibleMotion):
                    local_cut.verify(Path("fixture.mp4"), 24, n, moving=True, localized=True)
        with patch.object(local_cut, "run", side_effect=[probe, still*(n-1)]):
            with self.assertRaisesRegex(ValueError, "complete video"):
                local_cut.verify(Path("fixture.mp4"), 24, n, moving=True, localized=True)

    @unittest.skipUnless(HAS_MEDIA and registry.production_python(Path(__file__).resolve().parents[2]), "Media and Pillow required")
    def test_procedural_and_atlas_preview(self):
        op = Render(capability="character.performance", slot="puppet",
                    performance=PerformanceOptions(motion="wave", frames=24, expression="happy"))
        job = self.s.enqueue("p", op)
        result = self.s.work_once()
        self.assertEqual(result["state"],"succeeded", self.s.job_log("p",job["id"]))
        take = result["result"]["take"]
        audio = self.root/"speech-fixture.wav"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","sine=frequency=400:sample_rate=48000",
                        "-t","1",str(audio)],check=True)
        voice = self.s.import_asset("p","voice",audio)
        job = self.s.enqueue("p", Render(capability="video.sound",slot="with-audio",
            inputs=[InputRef(take=take),InputRef(take=voice["id"])]))
        result = self.s.work_once()
        self.assertEqual(result["state"],"succeeded",self.s.job_log("p",job["id"]))
        mixed = result["result"]["take"]
        image = self.root/"sprite.png"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=c=red:s=32x32",
                        "-frames:v","1","-threads","1",str(image)],check=True)
        sprite = self.s.import_asset("p","sprite",image)
        job = self.s.enqueue("p",Render(capability="video.lipsync",slot="lip",
            inputs=[InputRef(take=mixed),InputRef(take=voice["id"]),InputRef(take=sprite["id"])],
            lipsync=LipsyncOptions(frames=24,keys=[MouthKey(frame=0,box=[.40,.30,.50,.42])],
                                   atlas_shapes=["A"],shapes="A"*24)))
        result = self.s.work_once()
        self.assertEqual(result["state"],"succeeded",self.s.job_log("p",job["id"]))
        lip = self.s.store.take("p",result["result"]["take"])
        self.assertEqual(lip["recipe"]["receipt"]["quality"],"needs_review")
        self.assertFalse(lip["selected"])

    def test_changed_bible_blocks_queued_generation(self):
        source = self.fake("source", "image")
        job = self.s.store.enqueue("p",Render(capability="video.hold",slot="shot",inputs=[InputRef(take=source["id"])]),"owner","cut-room")
        self.s.update_bible("p",Bible(expected_revision=0,brief="Changed"))
        self.assertIsNone(self.s.store.claim())
        self.assertEqual(self.s.store.job("p",job["id"])["state"],"failed")

    def test_local_vision_requires_evidence_before_auto_selection(self):
        source = self.fake("source","image")
        run = self.s.pipeline.create("p",self.plan(source,"local-vision"),"owner")["id"]
        with patch.object(registry,"choose",return_value="cut-room"):
            self.s.pipeline.advance("p",run)
            video = self.completed_job()
            take = video["result"]["take"]
            self.s.pipeline.advance("p",run)
            row = self.s.pipeline.status("p",run)
            self.assertEqual(row["steps"][0]["state"],"reviewing")
            self.assertFalse(self.s.store.take("p",take)["selected"])
            review_job = self.s.store.claim()
            self.assertEqual(review_job["spec"]["capability"],"video.review")
            path = self.root/"review.json"
            path.write_text("{}")
            self.s.store.finish(review_job,result={"kind":"report","blob":self.s.store.save_blob(path),
                "extension":".json","receipt":{"quality":"technical_pass","semantic":{"verdict":"unavailable"}}})
            self.s.pipeline.advance("p",run)
            self.assertEqual(self.s.pipeline.status("p",run)["state"],"waiting_review")
            self.assertFalse(self.s.store.take("p",take)["selected"])

    @unittest.skipUnless(HAS_MEDIA and registry.production_python(Path(__file__).resolve().parents[2]), "Local production dependencies required")
    def test_longform_two_scenes_from_managed_footage(self):
        refs = []
        for n in range(2):
            clip = self.root/f"scene-{n}.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=160x96:r=24",
                            "-frames:v","25","-c:v","libx264","-threads","1",str(clip)],check=True)
            take = self.s.import_asset("p",f"scene-{n}",clip)
            refs.append(InputRef(take=take["id"]))
        draft = self.s.draft_run("p",RunDraft(title="Episode",expected_revision=0,prompt="# Chapter one\n## First scene\nA moving pattern.\n## Next scene\nA second moving pattern.",
            production=ProductionOptions(format="episode",quality="preview",vision="off",scene_beats=1),
            policy="technical-preview",footage=refs))
        key = self.s.pipeline.create("p",draft,"owner")["id"]
        for _ in range(5):
            value = self.s.work_once()
            if value and value["state"] != "succeeded":
                self.fail(str(value)+"\n"+self.s.job_log("p",value["id"])["text"])
            row = self.s.pipeline.status("p",key)
            if row["state"] in ("completed_draft","waiting_review"):
                break
        self.assertIn(row["state"],("completed_draft","waiting_review"),row)
        take = self.s.store.take("p",row["steps"][1]["take"])
        self.assertTrue(self.s.store.valid_blob(take["blob"]))
        self.assertIn("edits/",take["recipe"]["receipt"]["report"])


if __name__ == "__main__":
    unittest.main()
