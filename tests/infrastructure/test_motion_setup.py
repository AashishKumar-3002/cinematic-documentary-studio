"""Verify integration boundaries without downloading packages or calling services."""
from tests.fixtures.paths import REPO_ROOT
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = REPO_ROOT
sys.path.insert(0, str(ROOT / 'tools'))
import motion


class MotionSetupTests(unittest.TestCase):
    def test_paths_cannot_escape_workspace(self):
        with self.assertRaises(ValueError):
            motion.within_workspace(ROOT.parent / 'outside-studio')
        self.assertEqual(motion.within_workspace(ROOT / 'output/new'), ROOT / 'output/new')

    def test_all_skills_have_current_provenance(self):
        data = json.loads((ROOT / '.agents/skills/SOURCES.json').read_text())
        recorded = {entry['skill']: entry for entry in data['skills']}
        actual = {p.parent.name for p in (ROOT / '.agents/skills').glob('*/SKILL.md')}
        self.assertEqual(actual, set(recorded))
        for name in actual:
            path = ROOT / '.agents/skills' / name / 'SKILL.md'
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), recorded[name]['skill_sha256'], name)

    def test_restricted_engine_is_local_only(self):
        sources = json.loads((ROOT / 'tools/motion-sources.json').read_text())['sources']
        entry = next(item for item in sources if item['skill'] == 'anything2explainer')
        self.assertEqual(entry['status'], 'local-runtime-available-separate-terms')
        adapter = ROOT / '.agents/skills/anything2explainer'
        self.assertTrue((adapter / 'SKILL.md').is_file())
        self.assertFalse((adapter / 'template').exists())
        self.assertFalse((ROOT / '.agents/skills/paint-mv/template/render.mjs').exists())
        self.assertEqual(len({item['source'] for item in sources}), 7)

    def test_remotion_packages_use_the_same_version(self):
        deps = json.loads((ROOT / 'tools/motion-runtime/package.json').read_text())['dependencies']
        versions = {value for key, value in deps.items() if key == 'remotion' or key.startswith('@remotion/')}
        self.assertEqual(versions, {'4.0.507'})


if __name__ == '__main__':
    unittest.main()
