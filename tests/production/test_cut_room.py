from tests.fixtures.paths import REPO_ROOT
import copy
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tools import cut_room as cut


class EditorTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.room = cut.Room(self.root)

    def test_conflict(self):
        p = dict(title="Film", version=0, id=cut.uid(), scenes=[])
        self.room.call("save", copy.deepcopy(p))
        with self.assertRaisesRegex(ValueError, "Another tab"):
            self.room.call("save", p)
        self.assertEqual(self.room.call("index", {})["projects"][0]["version"], 1)

    def test_outside_workspace(self):
        with self.assertRaises(ValueError):
            cut.inside(self.root, "..", "outside")
        with self.assertRaises(ValueError):
            self.room.call(
                "generate",
                dict(
                    prompt="Wind",
                    studio="anime",
                    reference={"id": "../etc", "frame": 0},
                ),
            )

    def test_episode_copy(self):
        base = self.root / "output" / "pilot"
        (base / "plans").mkdir(parents=True)
        cut.write(
            base / "episode.json", dict(plan="abc", scenes={"s": {"recipe": "a"}})
        )
        cut.write(
            base / "plans/abc.json",
            dict(
                plan={
                    "scenes": [
                        dict(
                            id="s",
                            title="Sea",
                            edit=dict(trim_in=1, trim_out=2, dissolve=0),
                        ),
                        dict(
                            id="s",
                            title="Sun",
                            edit=dict(trim_in=0, trim_out=1, dissolve=6),
                        ),
                    ]
                }
            ),
        )
        with patch.object(
            cut, "clip", side_effect=lambda *a: dict(start=0, end=42)
        ) as load:
            rows = self.room.call("episode", dict(name="pilot"))
        self.assertEqual(
            load.call_args.args[1], base / "scenes/s/a/project/finish/master.mp4"
        )
        self.assertEqual(
            rows, [dict(start=1, end=40, fade=0), dict(start=0, end=41, fade=6)]
        )

    @unittest.skipUnless(
        shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required"
    )
    def test_mixed_edit(self):
        folder = self.room.folder
        folder.mkdir(parents=True)
        src = REPO_ROOT / "editor/boards/0.jpg"
        clip = cut.clip(folder, src, "Light", True, True)
        self.assertTrue(max(clip["wave"]))
        scenes = [
            dict(clip, id=cut.uid(), start=7, end=31, fade=d) for d in (0, 6, 0, 6)
        ]
        result = self.room.call("render", dict(title="Test", scenes=scenes))
        video, audio = cut.probe(folder / result["file"])
        self.assertEqual(int(video["nb_frames"]), 84)
        self.assertAlmostEqual(float(audio["duration"]), 3.5, delta=0.025)
        scenes[1]["fade"] = 24
        with self.assertRaises(ValueError):
            cut.render(folder, scenes)
        original = cut.run
        with patch.object(cut, "run", wraps=cut.run) as call:
            with patch.object(cut, "clip", return_value=clip):

                def simulate(*args, **kw):
                    if "produce" in args:
                        self.assertTrue(args[args.index("--image") + 1].exists())
                        return b""
                    return original(*args, **kw)

                call.side_effect = simulate
                self.room.call(
                    "generate",
                    dict(
                        title="Wind",
                        studio="anime",
                        prompt="Breeze",
                        reference=dict(id=clip["media"], frame=7),
                    ),
                )
                self.assertIn("produce", call.call_args.args)
