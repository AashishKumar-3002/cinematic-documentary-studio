import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile
from tools import video_local as video


class LocalRouting(unittest.TestCase):
    def test_low_memory_requires_opt_in_for_shape(self):
        with tempfile.TemporaryDirectory(dir=video.ROOT / ".cache") as temp:
            root=Path(temp)
            (root/"enabled").touch()
            with patch.object(video,"CACHE",root), patch.object(video,"hardware",return_value=4096), patch.object(video,"run") as run, patch("sys.argv",["video_local.py","shape","test.png","test.glb"]):
                with self.assertRaises(SystemExit):
                    video.main()
                run.assert_not_called()

    def test_setup_on_cpu_skips_rig(self):
        with tempfile.TemporaryDirectory(dir=video.ROOT / ".cache") as temp:
            root=Path(temp)
            (root/"enabled").touch()
            with patch.object(video,"CACHE",root), patch.object(video,"hardware",return_value=0), patch.object(video,"run") as run, patch.object(video,"install_rig") as rig, patch("sys.argv",["video_local.py","provision"]):
                video.main()
                self.assertEqual([call.args[0][-1] for call in run.call_args_list],["map","shape"])
                rig.assert_not_called()

    def test_rig_rejects_invalid_options_and_shell_text(self):
        for args in (["--input","a","--bad","b"], ["--input","/tmp/a;id","--output","/tmp/out"]):
            with self.assertRaises(SystemExit):
                video.rig_arguments("skin",args)
