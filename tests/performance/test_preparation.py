import importlib.util
import tempfile
import unittest
import json
from pathlib import Path
from types import SimpleNamespace
from tools.prepare_actor import prepare


@unittest.skipUnless(
    importlib.util.find_spec("numpy") and importlib.util.find_spec("PIL"), "cutout libraries"
)
class PrepareTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image, ImageDraw

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = d = Path(temp.name)
        self.args = SimpleNamespace(
            source=d / "in.png", actor="Lead", joints=d / "map.json", model=None, classes=None, repair=None
        )
        im = Image.new("RGBA", (200, 200))
        draw = ImageDraw.Draw(im)
        draw.rectangle((80, 5, 120, 110), fill="grey")
        self.points = {"nose": [0.5, 0.1]}
        for side, s, color in (("near", 1, "red"), ("far", -1, "blue")):
            for key, x, y in (
                ("Shoulder", 0.09, 0.25),
                ("Elbow", 0.25, 0.25),
                ("Wrist", 0.39, 0.25),
                ("Hand", 0.45, 0.25),
                ("Hip", 0.07, 0.5),
                ("Knee", 0.07, 0.7),
                ("Ankle", 0.07, 0.87),
                ("Foot", 0.07, 0.94),
            ):
                self.points[side + key] = [0.5 + s * x, y]
            draw.line([(100, 50), (100 + 96 * s, 50)], fill=color, width=13)
            draw.line([(100 + 14 * s, 100), (100 + 14 * s, 195)], fill=color, width=14)
        im.save(self.args.source)

    def run_prepare(self):
        self.args.joints.write_text(json.dumps(self.points))
        prepare(self.args, self.folder)

    def test_distinct_limbs(self):
        self.run_prepare()
        skin = json.loads((self.folder / "skins.json").read_text())["Lead"]
        self.assertEqual(len(skin), 14)
        self.assertNotEqual(
            (self.folder / "arm.png").read_bytes(), (self.folder / "far_arm.png").read_bytes()
        )

    def test_invalid_joint(self):
        self.points["nose"] = [-1, 0.2]
        with self.assertRaisesRegex(ValueError, "normalized"):
            self.run_prepare()

    def test_degenerate_arm(self):
        self.points["nearElbow"] = self.points["nearWrist"]
        with self.assertRaisesRegex(ValueError, "Collapsed"):
            self.run_prepare()
