"""Local long-form integration tests. No model weights or online services."""

import json
import os
import unittest
from unittest.mock import patch

from test_reference_video import Files, movie, picture
from tools import episode, episode_edit, episode_jobs, episode_plan, local_cut
from tools.video_batch import read, write
from tools.video_characters import digest


class Episode(Files):
    def setUp(self):
        super().setUp()
        self.script = self.root / "story.json"
        self.out = self.root / "result"
        self.args = [
            str(self.script),
            "--quality",
            "preview",
            "--out",
            str(self.out),
            "--vision",
            "off",
            "--jobs",
            "2",
        ]
        self.rows = [
            {"id": n, "text": "A box slides.", "clips": {"1": "my clip.mp4"}}
            for n in ("open", "close")
        ]
        self.book = {
            "version": 1,
            "chapters": [
                {"title": f"Part #{i}", "scenes": [row]}
                for i, row in enumerate(self.rows)
            ],
        }
        self.resume = ["--resume", str(self.out)]

    def media(self):
        movie(self.root / "my clip.mp4", [picture(10 + i) for i in range(25)])

    def test_episode_recut_and_selective_redo(self):
        self.media()
        local_cut.run(
            "ffmpeg",
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=color=pink:amplitude=0.25:r=48000",
            "-t",
            "0.5",
            self.root / "room.wav",
        )
        self.book.update(bed="room.wav", bed_db=-4)
        self.rows[0]["trim_out"] = 1
        self.rows[1]["dissolve"] = 4
        write(self.script, self.book)
        self.assertEqual(episode.main(self.args + ["--plan-only"]), 0)
        self.assertFalse((self.out / "scenes").exists())
        self.assertEqual(episode.main(self.resume + ["--jobs", "2"]), 0)
        first = episode.load(self.out)
        folder = self.out / "edits" / first["edition"]
        self.assertEqual(first["delivery"]["frames"], 45)
        self.assertTrue(first["delivery"]["audio"])
        self.assertIn("Part #1", (folder / "review.html").read_text())
        self.assertEqual(
            len(
                json.loads(
                    local_cut.run(
                        "ffprobe",
                        "-show_chapters",
                        "-of",
                        "json",
                        folder / "master.mp4",
                    )
                )["chapters"]
            ),
            2,
        )
        with patch.object(
            episode_jobs, "launch", side_effect=AssertionError("unexpected worker")
        ):
            self.assertEqual(episode.main(self.resume), 0)
            self.assertEqual(first["edition"], episode.load(self.out)["edition"])
            self.rows[1]["dissolve"] = 0
            write(self.script, self.book)
            self.assertEqual(episode.main(self.args), 0)
            self.assertEqual(episode.load(self.out)["delivery"]["frames"], 49)
        self.assertEqual(episode.main(self.args + ["--redo", "close"]), 0)
        changed = episode.load(self.out)
        self.assertTrue(changed["scenes"]["open"]["reused"])
        self.assertNotEqual(
            changed["scenes"]["close"]["recipe"], first["scenes"]["close"]["recipe"]
        )
        self.assertEqual(episode.verify(folder), first["delivery"])
        final = self.out / "edits" / changed["edition"]
        (final / "master.mp4").write_bytes(b"changed")
        self.assertEqual(episode.main(self.resume), 1)

    def test_recurring_feature_and_next_episode(self):
        self.media()
        self.book["entities"] = {
            "crate": {
                "kind": "prop",
                "description": "red box",
                "state": {"seal": "closed"},
                "features": {"paint": {"box": [0.1, 0.22, 0.28, 0.7]}},
            }
        }
        self.rows[1]["changes"] = {"crate": {"seal": "open"}}
        write(self.script, self.book)
        self.assertEqual(episode.main(self.args), 0)
        prev = episode.previous(self.out)
        self.assertEqual(len(prev["world"]["memory"]), 1)
        self.assertEqual(prev["world"]["entities"]["crate"]["state"]["seal"], "open")
        del self.book["entities"]
        del self.rows[1]["changes"]
        write(self.script, self.book)
        arg = episode.arguments(self.args)
        plan = episode_plan.compile_episode(self.script, arg, prev)
        self.assertEqual(plan["history"], ["episode-001", "episode-002"])
        self.assertEqual(plan["scenes"][0]["features"], list(prev["world"]["memory"]))
        self.assertIn("Previous episode", plan["scenes"][0]["context"])
        self.book["episode"] = "episode-001"
        write(self.script, self.book)
        with self.assertRaises(ValueError):
            episode_plan.compile_episode(self.script, arg, prev)

    def test_script_and_dependencies(self):
        story = episode_plan.script(
            "# Day\n## Pier\nA boat leaves. It turns. Fog rises.\n# Night\nRain falls.",
            2,
        )
        self.assertEqual([len(c["scenes"]) for c in story["chapters"]], [2, 1])
        scene = story["chapters"][0]["scenes"][1]
        scene["continue"] = True
        write(self.script, story)
        opts = episode.arguments(self.args)
        plan = episode_plan.compile_episode(self.script, opts)
        self.assertEqual(plan["scenes"][1]["dependencies"], ["scene-001"])
        self.assertIn("It turns.", plan["scenes"][1]["context"])
        self.assertFalse(episode_jobs.light(plan["scenes"][0], opts))
        self.assertEqual(plan["take_limit"], 4)
        scene["image"] = "subject.png"
        write(self.script, story)
        self.assertEqual(episode.main(self.args + ["--plan-only"]), 1)

    def test_handoff_uses_retained_frame_and_removes_duplicate(self):
        self.media()
        self.rows[0]["trim_out"] = 3
        self.rows[1].pop("clips")
        self.rows[1]["continue"] = True
        write(self.script, self.book)
        opts = episode.arguments(self.args)
        row = episode_plan.compile_episode(self.script, opts)["scenes"][1]
        self.assertEqual(row["edit"]["trim_in"], 1)
        path = self.root / "my clip.mp4"
        prior = {
            "open": {
                "path": str(path),
                "sha256": digest(path),
                "frames": 25,
                "trim_out": 3,
            }
        }
        self.out.mkdir()
        _, job = episode_jobs.prepare(self.out, row, opts, 0, {}, prior)
        self.assertIn("-21", job["spec"]["options"]["image"])
        self.assertEqual(
            [
                len(c["scenes"])
                for c in episode_plan.script("Rain. Wind. Sun.", 1, 2)["chapters"]
            ],
            [2, 1],
        )

    def test_blocked_and_independent(self):
        self.media()
        self.rows.insert(
            1, {"id": "middle", "continue": True, "text": "The box moves."}
        )
        self.book["chapters"][0]["scenes"].append(self.rows[1])
        write(self.script, self.book)
        with patch.object(episode_jobs, "launch") as launch:
            launch.return_value.poll.return_value = 75
            self.assertEqual(episode.main(self.args), 75)
            self.assertEqual(launch.call_count, 2)
        self.assertEqual(
            episode.load(self.out)["scenes"]["middle"]["status"], "blocked"
        )
        self.assertFalse((self.out / "edits").exists())

    def test_captions_and_overlaps(self):
        path = self.root / "captions.srt"
        path.write_text("1\n00:00:00,000 --> 00:00:01,000\nVoice: Wait.\n\n")
        rows = [
            {
                "id": str(i),
                "path": str(self.root / "master.mp4"),
                "captions": digest(path),
                "frames": 24,
                "trim_in": 0,
                "trim_out": 0,
                "dissolve": i * 6,
            }
            for i in range(2)
        ]
        out = self.root / "cut.srt"
        self.assertEqual(episode_edit.captions(episode_edit.timeline(rows), out), 2)
        self.assertIn("00:00:00,750 --> 00:00:01,750", out.read_text())
        rows[1]["dissolve"] = 24
        with self.assertRaises(ValueError):
            episode_edit.timeline(rows)

    def test_narration_snapshot_and_source_change(self):
        self.media()
        voice = self.root / "voice.txt"
        voice.write_text("At dawn.\n", encoding="utf8")
        self.rows[0]["narration"] = voice.name
        write(self.script, self.book)
        opts = episode.arguments(self.args)
        row = episode_plan.compile_episode(self.script, opts)["scenes"][0]
        self.out.mkdir()
        _, job = episode_jobs.prepare(self.out, row, opts, 0, {}, {})
        self.assertEqual(job["spec"]["options"]["lines"], ["At dawn."])
        voice.write_text("By noon.\n", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "input changed"):
            episode_jobs.prepare(self.out, row, opts, 0, {}, {})

    def test_source_change_and_invalid_scene(self):
        self.media()
        write(self.script, self.book)
        self.assertEqual(episode.main(self.args + ["--plan-only"]), 0)
        (self.root / "my clip.mp4").write_bytes(b"different")
        self.assertEqual(episode.main(self.resume), 1)
        self.rows[0]["id"] = "../outside"
        write(self.script, self.book)
        self.assertEqual(episode.main(self.args), 1)

    @unittest.skipUnless(
        os.getenv("STUDIO_TEST_LONGFORM") == "1", "Optional five-minute media test"
    )
    def test_five_minutes(self):
        local_cut.run(
            "ffmpeg",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=160x96:rate=24",
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=color=pink:amplitude=0.24:r=48000",
            "-t",
            "100.5",
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            self.root / "source.mp4",
        )
        chapters = [
            {
                "title": str(i),
                "scenes": [
                    {
                        "id": str(i),
                        "text": "A wheel spins.",
                        "clips": {"1": "source.mp4"},
                        "trim_in": 2,
                        "trim_out": 2,
                        "dissolve": 12 if i else 0,
                    }
                ],
            }
            for i in range(3)
        ]
        write(self.script, {"version": 1, "chapters": chapters})
        self.assertEqual(episode.main(self.args), 0)
        state = episode.load(self.out)
        report = read(self.out / "edits" / state["edition"] / "cinema.json")
        self.assertEqual(report["frames"], 7200)
        self.assertEqual(report["sound"]["after"]["samples_per_channel"], 14400000)
