"""Regression checks for portrait review sheets losing the bottom of a frame."""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
try:
    from PIL import Image
except ImportError:
    Image = None
from learn_media import contact_sheet


@unittest.skipIf(Image is None, 'Optional Pillow runtime is not installed')
class ContactSheetTests(unittest.TestCase):
    def test_portrait_bottom_survives_and_source_is_unchanged(self):
        cache = ROOT / '.cache/tmp'
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            root = Path(tmp)
            image = Image.new('RGB', (640, 1138), 'blue')
            image.paste((255, 0, 0), (0, 1000, 640, 1138))
            image.save(root / 'frame.png')
            before = (root / 'frame.png').read_bytes()
            output = contact_sheet(root, [{'file': 'frame.png', 'seconds': 1.5}], root / 'sheet.png')
            with Image.open(output) as sheet:
                colors = sheet.getcolors(maxcolors=sheet.width * sheet.height)
                self.assertTrue(any(r > 220 and g < 30 and b < 30 for _, (r, g, b) in colors))
            self.assertEqual((root / 'frame.png').read_bytes(), before)

    def test_empty_samples_fail_explicitly(self):
        with self.assertRaises(ValueError):
            contact_sheet(ROOT, [])
