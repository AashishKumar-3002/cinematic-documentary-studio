"""Exercise hub routing, project isolation and safe agent bridge installation."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
import studio_hub as hub


class HubTests(unittest.TestCase):
    def fixture(self, folder):
        root = Path(folder) / 'studio with spaces'
        for rel in ['hub/catalog.json', 'projects/production-profile.json']:
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, dest)
        shutil.copytree(ROOT / 'templates', root / 'templates')
        for name in hub.catalog(root)['skills']:
            path = root / '.agents/skills' / name / 'SKILL.md'
            path.parent.mkdir(parents=True)
            path.write_text(f'---\nname: {name}\ndescription: Test fixture\n---\n', encoding='utf-8')
        return root

    def test_catalogue_covers_sources_and_handoffs(self):
        data = hub.catalog()
        actual = {p.parent.name for p in (ROOT / '.agents/skills').glob('*/SKILL.md')}
        self.assertEqual(set(data['skills']), actual)
        covered = {'content-studio'}
        for pack in data['packs']:
            selected = hub.selection(data, pack)
            self.assertTrue(set(selected) <= actual)
            covered.update(selected)
        self.assertEqual(covered, actual)
        for workflow in data['workflows'].values():
            for stage in workflow['stages']:
                self.assertTrue(set(data['stages'][stage]['skills']) <= actual)
                for rel in data['stages'][stage]['artifacts']:
                    # Actual timing is generated only after speech, not scaffolded as pretend data.
                    self.assertTrue(rel == 'timing.json' or (ROOT / 'templates/content-project' / rel).is_file())

    def test_project_creation_preserves_defaults_and_cannot_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = self.fixture(temp)
            before = (root / 'projects/production-profile.json').read_bytes()
            project = hub.new_project(root, 'new-story', 'short', 'A new story')
            state = hub.status(root, 'new-story')
            self.assertEqual(state['stage'], 'brief')
            self.assertTrue(all(not s['reviews'] for s in state['stages']))
            manifest = json.loads((project / 'project.json').read_text())
            manifest['profile']['voice']['speed'] = 1.1
            (project / 'project.json').write_text(json.dumps(manifest))
            self.assertEqual((root / 'projects/production-profile.json').read_bytes(), before)
            for slug in ['../escape', 'Lake Nyos', 'x/y']:
                with self.assertRaises(ValueError): hub.new_project(root, slug, 'short', '')
            with self.assertRaises(ValueError): hub.new_project(root, 'new-story', 'short', '')

    def test_bridge_dry_run_native_and_update(self):
        with tempfile.TemporaryDirectory() as temp:
            root = self.fixture(temp)
            dest = Path(temp) / 'agent skills'
            hub.install(root, dest, 'core', dry_run=True)
            self.assertFalse(dest.exists())
            native = hub.install(root, root / '.agents/skills', 'core')
            self.assertTrue(all(x['mode'] == 'native' for x in native))
            hub.install(root, dest, 'core')
            hub.install(root, dest, 'core')
            bridge = (dest / 'content-studio/SKILL.md').read_text()
            self.assertIn(root.as_posix(), bridge)
            self.assertFalse((dest / 'content-studio/scripts').exists())

    def test_collision_preflight_prevents_partial_install_and_edited_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = self.fixture(temp)
            dest = Path(temp) / 'agent'
            (dest / 'youtube-management').mkdir(parents=True)
            with self.assertRaises(ValueError): hub.install(root, dest, 'core')
            self.assertFalse((dest / 'content-studio').exists())
            other = Path(temp) / 'other-agent'
            hub.install(root, other, 'core')
            file = other / 'content-studio/SKILL.md'
            file.write_text('my edits', encoding='utf-8')
            with self.assertRaises(ValueError): hub.install(root, other, 'core')
            self.assertEqual(file.read_text(), 'my edits')


if __name__ == '__main__':
    unittest.main()
