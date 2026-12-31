"""End-to-end local jobs, using actual FFmpeg footage without generation weights."""

import json
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from test_reference_video import Files, movie, picture
from tools import (
    hybrid,
    story_direct,
    story_plan,
    video_batch,
    video_score,
    video_speech,
)
from tools import video_job as job


class Production(Files):
    def setUp(self):
        super().setUp()
        self.out = self.root / "local production"
        self.project = self.out / "project"
        self.clip = self.root / "my film.mp4"
        self.start = ["--out", str(self.out), "--vision", "off", "--quality", "preview"]
        self.resume = ["--resume", str(self.out)]
        self.story = ["--prompt", "Wind rises.", "--clip", f"1={self.clip}"]

    def media(self, count=17):
        movie(self.clip, [picture(10 + i) for i in range(count)])

    def read(self):
        return job.load_job(self.out)

    def test_dry_plan_reuse_original_story(self):
        script = self.root / "story.txt"
        script.write_text("A lake ripples.\nThen it begins to rain.")
        with patch.object(story_direct, "render") as render:
            self.assertEqual(
                job.main(
                    self.start
                    + [
                        "--file",
                        str(script),
                        "--plan-only",
                        "--max-renders",
                        "2",
                        "--narrate",
                    ]
                ),
                0,
            )
            render.assert_not_called()
        self.assertFalse(self.project.exists())
        self.assertEqual(self.read()["estimate"]["take_limit"], 4)
        self.assertEqual(self.read()["estimate"]["drafts"], 1)
        self.assertTrue((self.out / "storyboard.html").exists())
        self.assertTrue(self.read()["spec"]["options"]["lines"][1].endswith("rain."))
        self.assertFalse((self.out / "delivery.json").exists())

    def test_preflight_budget_and_mismatched_narration(self):
        text = self.root / "voice.txt"
        text.write_text("One line")
        for flags in (
            ["--narration", str(text)],
            ["--max-shots", "1"],
            ["--audio", "source", "--narrate"],
        ):
            self.assertEqual(
                job.main(self.start + ["--prompt", "One. Two."] + flags), 1
            )
            self.assertFalse(self.out.exists())

    def test_reject_changed_source(self):
        self.media()
        self.assertEqual(job.main(self.start + self.story + ["--plan-only"]), 0)
        self.clip.write_bytes(b"changed")
        self.assertEqual(job.main(self.resume), 1)
        self.assertIn("Source changed", self.read()["error"])
        self.assertFalse(self.project.exists())

    def test_lock_and_changed_job(self):
        self.out.mkdir()
        with (
            job.exclusive(self.out),
            self.assertRaisesRegex(ValueError, "holds"),
            job.exclusive(self.out),
        ):
            self.fail("A second writer entered")
        video_batch.write(
            self.out / "job.json", {"format": job.FORMAT, "recipe": "bad", "spec": {}}
        )
        self.assertEqual(job.main(self.resume), 1)

    def test_two_shot_plan_resume_and_receipt(self):
        self.media()
        args = self.start + [
            "--prompt",
            "A light moves.\nAnother light crosses.",
            "--clip",
            f"1={self.clip}",
            "--clip",
            f"2={self.clip}",
            "--plan-only",
            "--audio",
            "auto",
        ]
        self.assertEqual(job.main(args), 0)
        with patch.object(story_plan, "compile_story", side_effect=AssertionError):
            # No sound cue. The master is preserved and reported for review.
            self.assertEqual(job.main(self.resume), 2)
        record = self.read()
        self.assertEqual(record["state"], "needs_review")
        self.assertEqual(record["delivery"]["frames"], 34)
        self.assertIn("missing_audio", record["delivery"]["events"])
        with patch.object(story_direct, "render", side_effect=AssertionError):
            self.assertEqual(job.main(self.resume), 2)
        (self.project / "finish" / "master.mp4").write_bytes(b"changed")
        self.assertEqual(job.main(self.resume), 1)

    def test_deferred_and_changed_project(self):
        self.media()
        with patch.object(story_direct, "render", return_value=75):
            self.assertEqual(job.main(self.start + self.story), 75)
        self.assertEqual(self.read()["state"], "deferred")
        (self.project / "plan.json").write_text("{}")
        self.assertEqual(job.main(self.resume), 1)
        self.assertIn("Staged inputs changed", self.read()["error"])

    def test_finish_interruption_preserves_takes(self):
        self.media()
        with patch.object(hybrid, "finish", side_effect=KeyboardInterrupt):
            self.assertEqual(
                job.main(self.start + self.story + ["--audio", "auto"]), 130
            )
        self.assertEqual(self.read()["state"], "finishing")
        self.clip.unlink()
        with patch.object(story_direct, "render", side_effect=AssertionError):
            self.assertEqual(job.main(self.resume), 0)
            self.assertEqual(job.main(self.resume), 0)
        self.assertTrue(self.read()["delivery"]["audio"])
        self.assertEqual(self.read()["delivery"]["creative_review"], "pending")

    def test_rejection_is_never_assembled(self):
        movie(self.clip, [picture()] * 17)
        self.assertEqual(job.main(self.start + self.story), 2)
        self.assertEqual(self.read()["state"], "take_review")
        self.assertFalse((self.project / "finish").exists())
        stream = StringIO()
        with redirect_stdout(stream):
            self.assertEqual(job.main(["--status", str(self.out)]), 0)
        state = json.loads(stream.getvalue())
        self.assertEqual(state["next"], ["shot-001"])
        self.assertTrue(state["issues"]["shot-001"]["best_rejected"]["events"])

    def test_voice_and_captions(self):
        if not video_speech.flite_available():
            self.skipTest("Needs local FFmpeg Flite")
        self.media(49)
        voice = self.root / "lines.txt"
        voice.write_text("Hello.")
        with patch.object(video_speech, "backend", return_value="flite"):
            self.assertEqual(
                job.main(self.start + self.story + ["--narration", str(voice)]), 0
            )
        self.assertIn("Hello.", (self.project / "finish" / "captions.srt").read_text())
        score = video_batch.read(self.project / "audio" / "score.json")
        self.assertFalse(score["lines"][0]["lead"])
        self.assertIn("captions.srt", self.read()["delivery"]["files"])

    def test_silent_beat_does_not_become_dialogue(self):
        spec = video_score.narration(
            {"shots": [{"id": "a"}, {"id": "b"}]}, ["-", "We arrived."], None
        )
        self.assertIsNone(spec["lead"])
        self.assertEqual([row["shot"] for row in spec["lines"]], ["b"])

    def test_prompt_route_draft_take_assembly_and_resume(self):
        """Substitute only the video inference worker and isolated runtime."""
        import os
        import sys
        from pathlib import Path
        from types import SimpleNamespace

        import ltx_ready
        from tools import video_sequence

        calls = []

        def draw(_renderer, folder, role, prompt, **kw):
            self.assertIn("Wind rises", prompt)
            calls.append(role)
            folder.mkdir(parents=True)
            return movie(folder / "generated.mp4", [picture(10 + i) for i in range(9)])

        def command(cmd):
            self.assertEqual(cmd[2], "sequence")
            self.assertIn("--persist-limit", cmd)
            return video_sequence.main(SimpleNamespace(ROOT=self.root), cmd[2:])

        with (
            patch.dict(os.environ),
            patch.object(ltx_ready, "PYTHON", Path(sys.executable)),
            patch.object(hybrid, "video_available", return_value=True),
            patch.object(
                video_sequence.Renderer,
                "pin",
                return_value={
                    "size": [160, 96],
                    "model": "test",
                    "sha256": "test",
                    "bits": 4,
                },
            ),
            patch.object(video_sequence.Renderer, "draw", new=draw),
            patch.object(story_direct.subprocess, "call", side_effect=command),
        ):
            self.assertEqual(
                job.main(
                    self.start
                    + ["--prompt", "Wind rises.", "--frames", "9", "--audio", "auto"]
                ),
                0,
            )
            self.assertEqual(job.main(self.resume), 0)
        self.assertEqual(calls, ["cinematic", "image-to-video"])
        self.assertTrue(self.read()["delivery"]["audio"])
