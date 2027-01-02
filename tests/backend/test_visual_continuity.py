"""Canonical reference binding, persistence and bounded continuity gates."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from studio_backend.adapters import registry, visual_continuity as vc
from studio_backend.contracts import Bible, CreateProject, InputRef, ProductionRun, ProductionStep, Render, StepInput
from studio_backend.service import Studio


class VisualContinuityTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.studio = Studio(self.root / "state")
        self.studio.create(CreateProject(project="p", title="Film", mode="autonomous"))
        self.anchor = self.fake("canonical", "image")
        self.subject = {"kind": "character", "description": "The fictional clockmaker's face and glasses"}
        self.options = {"primary": "hero", "references": [
            {**self.subject, "entity": "hero", "input_index": 0, "visible_details": "Face and glasses"}],
            "review_mode": "local-vision", "require_audio": True}

    def fake(self, name, kind):
        path = self.root / (name + (".png" if kind == "image" else ".mp4"))
        path.write_bytes(name.encode())
        return self.studio.store.import_take("p", name, path, kind)["id"]

    def op(self, take=None):
        return Render(capability="video.animate", slot="shot", prompt="He nods",
                      inputs=[InputRef(take=take or self.anchor)], visual_continuity=self.options)

    def complete(self, receipt, kind="video"):
        job = self.studio.store.claim()
        self.assertIsNotNone(job)
        file = self.root / ("result-" + job["id"])
        file.write_bytes(job["id"].encode())
        return self.studio.store.finish(job, result={"kind": kind, "blob": self.studio.store.save_blob(file),
            "extension": ".json" if kind == "report" else ".mp4", "receipt": receipt})["result"]["take"]

    def start(self, attempts=2, policy="technical-preview"):
        plan = ProductionRun(title="Continuity", expected_revision=0, policy=policy,
            steps=[ProductionStep(id="shot", operation=self.op(), attempts=attempts)])
        key = self.studio.pipeline.create("p", plan, "owner")["id"]
        self.studio.pipeline.advance("p", key)
        return key

    def step(self, key):
        return self.studio.pipeline.status("p", key)["steps"][0]

    def test_reject_wrong_mapping_and_recast(self):
        registry.validate(self.op(), ["image"])
        with self.assertRaises(ValueError):
            registry.validate(self.op(), ["image", "video"])
        with self.assertRaises(ValueError):
            registry.validate(self.op().model_copy(update={"capability": "video.generate"}), ["image"])
        self.studio.update_bible("p", Bible(expected_revision=0, brief="Film",
            visual_anchors={"hero": {**self.subject, "take": self.anchor}}))
        with patch.object(registry, "choose", return_value="local-video"):
            with self.assertRaisesRegex(ValueError, "change the project anchor"):
                self.studio.enqueue("p", self.op(self.fake("wrong", "image")))

    def test_generated_anchor_is_snapshot_across_revision(self):
        with patch.object(registry, "choose", return_value="local-video"):
            self.studio.enqueue("p", Render(capability="video.generate", slot="hero", prompt="Hero"))
            generated = self.complete({"quality": "technical_pass"})
            result = self.studio.update_bible("p", Bible(expected_revision=0, brief="Film",
                visual_anchors={"hero": {**self.subject, "take": generated}}))
            pinned = result["bible"]["visual_anchors"]["hero"]["take"]
            self.assertNotEqual(pinned, generated)
            self.assertTrue(self.studio.store.take("p", generated)["stale"])
            self.assertFalse(self.studio.store.take("p", pinned)["stale"])
            self.assertEqual(self.studio.store.take("p", pinned)["recipe"]["source_take"], generated)
            self.studio.enqueue("p", self.op(pinned))
            self.assertIsNotNone(self.studio.store.claim())

    def test_drift_rerenders_same_anchor_then_accepts(self):
        with patch.object(registry, "choose", return_value="local-video"):
            key = self.start()
            first = self.complete({"quality": "needs_review", "visual_binding": {"primary": "hero"}})
            self.studio.pipeline.advance("p", key)
            review = self.studio.store.job("p", self.step(key)["review_job"])
            self.assertEqual([x["take"] for x in review["spec"]["inputs"]], [first, self.anchor])
            self.assertTrue(review["spec"]["review"]["require_audio"])
            self.complete({"quality": "needs_review", "visual_continuity": {"verdict": "revise",
                "entities": [{"entity": "hero", "visible_details": "Face and glasses",
                              "verdict": "revise", "evidence": "Glasses changed"}]}}, "report")
            self.studio.pipeline.advance("p", key)
            self.studio.pipeline.advance("p", key)
            job = self.studio.store.job("p", self.step(key)["job"])
            self.assertIn("Glasses changed", job["spec"]["prompt"])
            self.assertEqual(job["spec"]["inputs"][0]["take"], self.anchor)
            self.assertEqual(job["spec"]["seed"], 43)
            self.assertFalse(self.studio.store.take("p", first)["selected"])
            second = self.complete({"quality": "needs_review", "visual_binding": {"primary": "hero"}})
            self.studio.pipeline.advance("p", key)
            self.complete({"quality": "technical_pass", "visual_continuity": {"verdict": "pass"}}, "report")
            self.studio.pipeline.advance("p", key)
            self.assertEqual(self.step(key)["state"], "accepted")
            self.assertTrue(self.studio.store.take("p", second)["selected"])

    def test_unknown_or_manual_does_not_burn_seed(self):
        for verdict in ("manual_required", "uncertain", "unavailable"):
            with self.subTest(verdict=verdict), patch.object(registry, "choose", return_value="local-video"):
                key = self.start(attempts=3)
                self.complete({"quality": "needs_review", "visual_binding": {"primary": "hero"}})
                self.studio.pipeline.advance("p", key)
                self.complete({"quality": "needs_review", "visual_continuity": {"verdict": verdict}}, "report")
                self.studio.pipeline.advance("p", key)
                self.assertEqual(self.step(key)["state"], "awaiting_review")
                self.assertEqual(self.step(key)["attempts"], 1)
                self.studio.pipeline.cancel("p", key)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg")
    def test_executor_binds_only_primary_and_requires_proof(self):
        from PIL import Image
        for name, color in (("hero", "red"), ("prop", "blue")):
            Image.new("RGB", (96, 64), color).save(self.root/(name+".png"))
        hero = self.studio.import_asset("p", "hero", self.root/"hero.png")["id"]
        prop = self.studio.import_asset("p", "prop", self.root/"prop.png")["id"]
        options = {**self.options, "references": [
            {"entity": "bell", "input_index": 0, "kind": "prop", "description": "Blue bell",
             "visible_details": "Bell silhouette"},
            {**self.options["references"][0], "input_index": 1}]}
        operation = Render(capability="video.animate", slot="shot", prompt="Hero nods",
                           inputs=[InputRef(take=prop), InputRef(take=hero)], visual_continuity=options)
        verified = False

        def build(root, folder, spec, inputs):
            self.assertEqual(inputs, [{"file": "continuity-anchor.png", "kind": "image"}])
            with Image.open(folder / inputs[0]["file"]) as anchor:
                self.assertEqual(anchor.convert("RGB").getpixel((0,0)), (255,0,0))
            self.assertIn("Bell silhouette", spec["prompt"])
            output, report = folder/"generated.mp4", folder/"report.json"
            report.write_text(json.dumps({"status": "passed", "conditioning": {"verified": verified}}))
            return ([shutil.which("ffmpeg"), "-v", "error", "-loop", "1", "-i",
                     str(folder/inputs[0]["file"]), "-t", "0.5", "-c:v", "libx264",
                     "-threads", "1", "-pix_fmt", "yuv420p", str(output)], output, report)

        adapter = registry.Adapter("fixture-continuity", ("video.animate",), lambda root: (True,"fixture"), build)
        # The fixture encodes a still solely to verify the shared executor's
        # routing/receipt contract; this is not a neural or motion benchmark.
        with patch.dict(registry.ADAPTERS, {"fixture-continuity": adapter}), patch.object(
                registry, "choose", return_value="fixture-continuity"):
            self.studio.enqueue("p", operation)
            failed = self.studio.work_once()
            self.assertEqual(failed["state"], "failed")
            self.assertIn("did not verify opening-frame", failed["error"])
            verified = True
            self.studio.enqueue("p", operation)
            success = self.studio.work_once()
            self.assertEqual(success["state"], "succeeded", success)
            receipt = self.studio.store.take("p", success["result"]["take"])["recipe"]["receipt"]
            self.assertEqual(receipt["quality"], "needs_review")
            self.assertTrue(receipt["visual_binding"]["conditioning"]["verified"])
            self.assertEqual([r["binding"] for r in receipt["visual_binding"]["references"]],
                             ["review-only", "opening-frame"])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg")
    def test_real_media_binding_and_review(self):
        from PIL import Image
        from studio_backend.adapters.operations import review
        image = self.root/"hero.png"
        Image.new("RGB", (96, 64), "#bb8866").save(image)
        video = self.root/"candidate.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=96x64:rate=24",
                        "-t", "1", "-c:v", "libx264", "-threads", "1", "-pix_fmt", "yuv420p", str(video)], check=True)
        op = self.op().model_dump(mode="json")
        op["visual_continuity"]["review_mode"] = "manual"
        bound = vc.bind(self.root, op, [{"file": image.name, "kind": "image"}])
        self.assertEqual(bound["frame_sha256"], vc.digest(self.root/"continuity-anchor.png"))
        self.assertEqual(bound["references"][0]["source_sha256"], vc.digest(image))
        op.update(capability="video.review", inputs=[{"take": "a"*64}, {"take": self.anchor}])
        review(self.root, op, video, [image])
        report = json.loads((self.root/"review.json").read_text())
        self.assertEqual(report["status"], "needs_review")
        self.assertEqual(report["visual_continuity"]["verdict"], "manual_required")
        self.assertIn("missing_audio", report["events"])
        self.assertEqual(len(report["visual_continuity"]["samples"]), 3)
        op["visual_continuity"]["review_mode"] = "local-vision"
        with patch.object(vc, "_local_model", return_value="fixture"), patch.object(vc, "_assess",
                return_value={"verdict": "revise", "evidence": "Changed glasses", "defects": []}):
            # Use new output folder; never overwrite evidence of another review.
            folder = self.root/"semantic"
            folder.mkdir()
            value = vc.review(folder, op, video, [image])
            self.assertEqual(value["verdict"], "revise")


if __name__ == "__main__":
    unittest.main()
