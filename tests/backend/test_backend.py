import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from studio_backend.api import create_app
from studio_backend.contracts import CreateProject, Bible, Render, InputRef, Selection, Feedback, Rederive
from studio_backend.service import Studio, ROOT
from studio_backend.store import Conflict
from studio_backend.mcp_server import build_server

OWNER = "o"*40
AGENT = "a"*40


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.s = Studio(self.path / "data")
        self.s.create(CreateProject(project="test", title="Test", workflow="fiction"))

    def source(self, name, content):
        p = self.path / name
        p.write_bytes(content)
        return self.s.store.import_take("test", "character", p, "image")

    def test_neural_memory_wait_and_structured_errors(self):
        from studio_backend.adapters import registry
        spec = Render(capability="video.generate", slot="shot", prompt="Original motion", timeout_seconds=1200)
        with patch.object(registry, "video_python", return_value=Path(sys.executable)):
            args, _, _ = registry.video_build(ROOT, self.path, spec.model_dump(), [])
            self.assertEqual(args[args.index("--wait")+1], "600")
            explicit = spec.model_copy(update={"memory_wait_seconds":0})
            args, _, _ = registry.video_build(ROOT, self.path, explicit.model_dump(), [])
            self.assertEqual(args[args.index("--wait")+1], "0")
        for code, state, reason in ((1, "failed", "Pinned model or runtime fingerprint changed"),
                                     (75, "deferred", "Memory deferred: pressure warning")):
            with self.subTest(code=code):
                def fake_build(root, folder, spec, inputs):
                    report = folder / "report.json"
                    script = ("from pathlib import Path; import sys; "
                              f"Path({str(report)!r}).write_text({json.dumps({'reason':reason})!r}); "
                              f"sys.exit({code})")
                    return [sys.executable, "-c", script], None, report
                self.s.store.enqueue("test", spec, "owner", "local-video")
                with patch.object(registry.ADAPTERS["local-video"], "build", fake_build):
                    row = self.s.work_once()
                self.assertEqual(row["state"], state)
                self.assertIn(reason, row["error"])

    def test_generation_prompt_excludes_project_review_metadata(self):
        from studio_backend.adapters import registry, comfy, operations
        from studio_backend.prompting import generation_prompt
        criterion = "Clean cuts and preserved timing"
        bible = Bible(expected_revision=0, brief="Three shots about a clock.",
                      style="Amber window light.", continuity={"hero": "Blue coat."},
                      constraints=["Internal delivery instruction"],
                      acceptance=[criterion])
        self.s.update_bible("test", bible)
        op = Render(capability="video.generate", slot="shot",
                    prompt="Clock ticks softly. No dialogue or narration.")
        job = self.s.store.enqueue("test", op, "owner", "local-video")
        spec = job["spec"]
        expected = op.prompt + "\nAmber window light.\nBlue coat."
        self.assertEqual(generation_prompt(spec), expected)
        self.assertIn(criterion, self.s.store.project("test")["bible"]["acceptance"])
        # Persisted pre-fix jobs store the JSON Bible rather than the projection.
        legacy = dict(spec, context=json.dumps(bible.model_dump()))
        legacy.pop("context_format")
        self.assertEqual(generation_prompt(legacy), expected)
        with patch.object(registry, "video_python", return_value=Path(sys.executable)):
            for value in (spec, legacy):
                args, _, _ = registry.video_build(ROOT, self.path, value, [])
                self.assertIn("--prompt=" + expected, args)
                self.assertNotIn(criterion, " ".join(args))
        # Exercise the actual Comfy request, not a second prompt implementation.
        workflow = {"bindings": {"prompt": ["1", "text"], "frames": ["2", "frames"],
                                 "seed": ["2", "seed"]},
                    "graph": {"1": {"inputs": {"text": ""}},
                              "2": {"inputs": {"frames": 0, "seed": 0}}}}
        with patch.object(comfy, "request", side_effect=RuntimeError("stop after submission")) as req:
            with self.assertRaisesRegex(RuntimeError, "stop after submission"):
                comfy.render(self.path, {"spec": legacy, "workflow": workflow, "inputs": []})
            payload = json.loads(req.call_args.args[1])
            self.assertEqual(payload["prompt"]["1"]["inputs"]["text"], expected)
        for fmt in ("film", "episode"):
            plan = operations.build_plan(dict(legacy, production={"format": fmt}))
            self.assertNotIn(criterion, json.dumps(plan))
            self.assertIn("Blue coat.", json.dumps(plan))
        self.assertEqual(generation_prompt(dict(legacy, context=legacy["context"][:-2])), op.prompt)
        explicit = dict(op.model_dump(), context="A spoken line: It is time.")
        self.assertEqual(generation_prompt(explicit), op.prompt + "\nA spoken line: It is time.")

    def test_graph_and_history(self):
        a = self.source("design.png", b"first")
        a2 = self.source("design.png", b"first")
        self.assertEqual(a["id"], a2["id"])
        self.s.select("test", "character", Selection(take=a["id"]))
        old = self.s.store.take("test", a["id"])
        self.assertTrue(old["selected"])
        spec = Render(capability="video.hold", slot="shot", inputs=[InputRef(take=a["id"], slot="character")])
        job = self.s.store.enqueue("test", spec, "agent", "cut-room")
        claimed = self.s.store.claim()
        self.assertEqual(claimed["id"], job["id"])
        self.assertIsNone(self.s.store.claim())
        out = self.s.store.finish(claimed, result={"kind":"video","blob":a["blob"],"extension":".mp4","receipt":{}})
        shot = out["result"]["take"]
        self.assertFalse(self.s.store.take("test", shot)["selected"])
        self.s.select("test", "shot", Selection(take=shot))
        nextjob = self.s.store.enqueue("test", Render(capability="video.compose", slot="sequence",
                 inputs=[InputRef(take=shot,slot="shot")]), "agent", "cut-room")
        out = self.s.store.finish(self.s.store.claim(), result={"kind":"video","blob":a["blob"],"extension":".mp4","receipt":{}})
        sequence = out["result"]["take"]
        b = self.source("design.png", b"second")
        self.s.select("test", "character", Selection(take=b["id"], expected=a["id"]))
        self.assertTrue(self.s.store.take("test", shot)["stale"])
        self.assertTrue(self.s.store.take("test", sequence)["stale"])
        with self.assertRaises(Conflict):
            self.s.store.enqueue("test", spec, "agent", "cut-room")
        self.s.store.undo("test", "character", b["id"])
        self.assertFalse(self.s.store.take("test", sequence)["stale"])
        self.assertEqual(self.s.store.take("test", a["id"])["blob"], a["blob"])
        reopened = Studio(self.path / "data")
        self.assertEqual(reopened.store.job("test", nextjob["id"])["state"], "succeeded")
        self.assertTrue(any(r["operation"] == "selection.undo" for r in reopened.store.events("test")))

    def test_bible_revision_and_context(self):
        self.s.update_bible("test", Bible(expected_revision=0, brief="An original story", continuity={"hero":"Blue coat"}))
        with self.assertRaises(Conflict):
            self.s.update_bible("test", Bible(expected_revision=0, brief="Stale"))
        context = self.s.context("test", "anime camera direction cinematic", "direction")
        self.assertLessEqual(len(context["skills"]), 5)
        self.assertGreater(len(context["skills"]), 0)
        self.assertEqual(context["revision"], 1)
        self.assertIn("Blue coat", context["bible_excerpt"])
        self.assertLess(len(json.dumps(context)), 12000)
        self.assertEqual(context["lead_skill"], "video-director")
        self.assertIn("docs/DIRECTOR.md", self.s.knowledge.guides("director"))
        guide = self.s.knowledge.guide_page("docs/DIRECTOR.md", chars=100)
        self.assertEqual(len(guide["text"]), 100)
        self.assertTrue(self.s.model_catalog("cinematic")["models"])
        with self.assertRaises(KeyError):
            self.s.knowledge.guide_page("docs/../AGENTS.md")
        p = self.s.knowledge.read("video-director", chars=200)
        self.assertEqual(len(p["text"]), 200)
        self.assertEqual(self.s.knowledge.read("video-director", offset=200, chars=50, revision=p["sha256"])["sha256"], p["sha256"])
        with self.assertRaises(ValueError):
            self.s.knowledge.read("video-director", "../../../AGENTS.md")
        with self.assertRaises(ValueError):
            self.s.knowledge.read("video-director", revision="bad")

    def test_http_api_auth_and_shared_job(self):
        a = self.source("a.png", b"one")
        c = TestClient(create_app(self.s, OWNER, AGENT), base_url="http://127.0.0.1")
        agent = {"Authorization": "Bearer "+AGENT}
        owner = {"Authorization": "Bearer "+OWNER}
        self.assertEqual(c.get("/v1/discover").status_code, 401)
        self.assertEqual(c.get("/v1/discover", headers={**agent,"Host":"evil.test"}).status_code, 403)
        self.assertEqual(c.get("/v1/discover", headers={**agent,"Origin":"https://evil.test"}).status_code, 403)
        self.assertEqual(c.get("/v1/schema", headers=agent).status_code, 200)
        self.assertEqual(c.put("/v1/projects/test/selections/character", headers=agent,
                              json={"take":a["id"]}).status_code, 403)
        self.assertEqual(c.put("/v1/projects/test/selections/character", headers=owner,
                              json={"take":a["id"]}).status_code, 200)
        self.assertEqual(c.post("/v1/projects/test/feedback", headers=agent,
                               json={"take":a["id"],"note":"approved","decision":"approve"}).status_code, 422)
        # Server and CLI share the same store.
        if shutil.which("ffmpeg") and shutil.which("ffprobe"):
            j = c.post("/v1/projects/test/jobs", headers=agent,
                       json={"capability":"video.hold","slot":"shot","inputs":[{"take":a["id"],"slot":"character"}]})
            self.assertEqual(j.status_code, 202, j.text)
            key = j.json()["id"]
            self.assertEqual(self.s.store.job("test", key)["state"], "queued")
            self.assertEqual(c.post(f"/v1/projects/test/jobs/{key}/cancel", headers=agent).json()["state"], "cancelled")
        server = build_server(self.s)
        import asyncio
        names = {t.name for t in asyncio.run(server.list_tools())}
        self.assertIn("enqueue", names)
        self.assertIn("task_context", names)
        self.assertNotIn("select", names)

    def test_malformed_and_cross_project(self):
        a = self.source("a.png", b"one")
        self.s.create(CreateProject(project="other", title="Other"))
        with self.assertRaises(KeyError):
            self.s.store.take("other", a["id"])
        with self.assertRaises(ValidationError):
            Render(capability="video.hold", slot="../bad")
        with self.assertRaises(ValidationError):
            Render(capability="video.generate", slot="ok", prompt="test", shell="true")
        with self.assertRaises(KeyError):
            self.s.store.enqueue("other", Render(capability="video.hold", slot="shot",
                inputs=[InputRef(take=a["id"])]), "agent", "cut-room")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg unavailable")
    def test_real_media(self):
        image = self.path / "original.png"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=c=blue:s=160x90",
                        "-frames:v","1","-threads","1",str(image)], check=True)
        a = self.s.import_asset("test", "character", image)
        self.s.select("test", "character", Selection(take=a["id"]))
        job = self.s.enqueue("test", Render(capability="video.hold",slot="shot",
                             inputs=[InputRef(take=a["id"],slot="character")],timeout_seconds=120))
        result = self.s.work_once()
        if result["state"] != "succeeded":
            self.fail(str(result)+"\n"+(self.s.store.jobs/job["id"]/"engine.log").read_text())
        shot = self.s.store.take("test", result["result"]["take"])
        self.assertEqual(shot["recipe"]["receipt"]["size"], [1280,720])
        self.assertEqual(shot["recipe"]["receipt"]["frames"], "72")
        self.assertTrue(self.s.store.valid_blob(shot["blob"]))
        self.s.select("test","shot",Selection(take=shot["id"]))
        job = self.s.enqueue("test", Render(capability="video.compose", slot="cut",
            inputs=[InputRef(take=shot["id"],slot="shot"),InputRef(take=shot["id"],slot="shot")],
            trims=[[0,12],[12,36]], timeout_seconds=120))
        result = self.s.work_once()
        if result["state"] != "succeeded":
            self.fail(str(result)+"\n"+(self.s.store.jobs/job["id"]/"engine.log").read_text())
        cut = self.s.store.take("test", result["result"]["take"])
        self.assertEqual(cut["recipe"]["receipt"]["frames"], "36")
        self.assertFalse(cut["selected"])
        changed = self.path / "changed.png"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=c=red:s=160x90",
                        "-frames:v","1","-threads","1",str(changed)], check=True)
        b = self.s.import_asset("test", "character", changed)
        self.s.select("test", "character", Selection(take=b["id"], expected=a["id"]))
        self.assertTrue(self.s.store.take("test", cut["id"])["stale"])
        revised = self.s.rederive("test", Rederive(take=shot["id"]), "agent")
        self.assertEqual(revised["spec"]["inputs"][0]["take"], b["id"])
        updated = self.s.work_once()
        self.assertEqual(updated["state"], "succeeded")
        self.assertNotEqual(updated["result"]["take"], shot["id"])
        self.assertTrue(self.s.store.take("test", shot["id"])["selected"])
        self.assertFalse(self.s.store.take("test", updated["result"]["take"])["selected"])
        c = TestClient(create_app(self.s, OWNER, AGENT), base_url="http://127.0.0.1")
        response = c.get(f"/v1/projects/test/takes/{cut['id']}/media", headers={"Authorization":"Bearer "+AGENT})
        self.assertEqual(response.status_code, 200)
        import hashlib
        self.assertEqual(hashlib.sha256(response.content).hexdigest(), cut["blob"])


if __name__ == "__main__":
    unittest.main()
