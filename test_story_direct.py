"""Exercise the direct CLI and real review/assembly without requiring a model."""
import contextlib
import io
import json
import subprocess
import sys
from unittest.mock import patch

from test_reference_video import Files, movie, picture
from tools import local_cut, story_direct


class Direction(Files):
    def setUp(self):
        super().setUp()
        self.out = self.root/"my scene"
        self.args = ["--prompt","A robot listens. Then it points.","--out",str(self.out)]

    def run_direct(self, *args):
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            return story_direct.main(self.args+list(args))

    def test_plan_is_local_and_escaped(self):
        script = self.root/"story.txt"
        script.write_text("A robot listens.\nThen <script>alert(1)</script>.",encoding="utf8")
        subprocess.run([sys.executable,"video.py","direct","--file",script,"--out",self.out,
                        "--image",self.image,"--frames","25"],check=True,capture_output=True)
        board = (self.out/"storyboard.html").read_text(encoding="utf8")
        self.assertIn("&lt;script&gt;",board)
        self.assertNotIn("<script>",board)
        self.assertIn("data:image/jpeg",board)
        self.assertFalse((self.out/"takes").exists())
        self.assertEqual(self.run_direct(),1)
        self.assertEqual(json.loads((self.out/"storyboard.json").read_text())["frames"],49)

    def test_footage_only_needs_no_model(self):
        a = movie(self.root/"one.mp4",[picture(10+2*i) for i in range(9)])
        b = movie(self.root/"two.mp4",[picture(26+2*i) for i in range(9)])
        with patch("tools.story_direct.subprocess.call",side_effect=AssertionError("model invoked")):
            self.assertEqual(self.run_direct("--clip","1="+str(a),"--clip","2="+str(b),"--render"),0)
        local_cut.verify(self.out/"edit/master.mp4",24,17)
        self.assertTrue((self.out/"contact-sheet.html").is_file())
        self.assertEqual(json.loads((self.out/"storyboard.json").read_text())["frames"],17)

    def test_rejected_clip_cannot_publish(self):
        clip = movie(self.root/"static.mp4",[picture()]*9)
        self.assertEqual(self.run_direct("--clip","1="+str(clip),"--clip","2="+str(clip),"--render"),2)
        self.assertFalse((self.out/"edit").exists())
        self.assertFalse((self.out/"contact-sheet.html").exists())

    def test_no_partial_plan_for_bad_assets(self):
        for args in (["--clip","0=bad"],["--clip","1=missing.mp4"],["--frames","16"]):
            self.assertEqual(self.run_direct(*args),1)
            self.assertFalse(self.out.exists())

    def test_generation_forwards_budget_and_deferral(self):
        with patch("tools.story_direct.subprocess.call",return_value=75) as worker:
            self.assertEqual(self.run_direct("--bits","4","--wait","3600","--max-renders","2","--render"),75)
        cmd = worker.call_args.args[0]
        self.assertIn("sequence",cmd)
        self.assertEqual(cmd[cmd.index("--bits")+1],"4")
        self.assertEqual(cmd[cmd.index("--wait")+1],"3600")
        self.assertIn("--assemble",cmd)
        plan = json.loads((self.out/"plan.json").read_text())
        self.assertEqual(plan["shots"][0]["retries"],1)
        self.assertFalse((self.out/"edit").exists())
