"""Validate optional tool pins and dependency isolation without installing runtimes."""
from tests.fixtures.paths import REPO_ROOT
import json
from pathlib import Path
import re
import unittest

ROOT = REPO_ROOT


class CreativeSetupTests(unittest.TestCase):
    def test_reviewed_checkouts_are_pinned(self):
        data = json.loads((ROOT / 'tools/creative-sources.json').read_text())['sources']
        self.assertEqual(set(data), {'lemo', 'pixelfx', 'librosa', 'rapier'})
        for name in ['lemo', 'pixelfx']:
            self.assertTrue(re.fullmatch('[0-9a-f]{40}', data[name]['revision']))

    def test_physics_stack_matches_source_record(self):
        data = json.loads((ROOT / 'tools/creative-sources.json').read_text())['sources']
        deps = json.loads((ROOT / 'tools/effects-runtime/package.json').read_text())['dependencies']
        self.assertEqual(deps['@react-three/rapier'], data['rapier']['version'])
        self.assertEqual(deps['react'], deps['react-dom'])
        self.assertTrue(deps['@react-three/fiber'].startswith('9.'))

    def test_optional_node_runtimes_do_not_depend_on_the_checkout(self):
        for name in ['motion-runtime', 'effects-runtime']:
            data = json.loads((ROOT / 'tools' / name / 'package.json').read_text())
            self.assertNotIn('cinematic-documentary-studio', data['dependencies'])
            self.assertFalse(any(value.startswith('file:') for value in data['dependencies'].values()))


if __name__ == '__main__':
    unittest.main()
