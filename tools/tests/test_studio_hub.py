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
from tools import production_engine as engine


class HubTests(unittest.TestCase):
    def test_route_clarifies_only_new_video_format(self):
        for intent in ('create', 'repurpose'):
            decision = hub.route(intent)
            self.assertIsNone(decision['workflow'])
            self.assertEqual(decision['next'], 'clarify-format')
        for intent in ('revise', 'review', 'research', 'package', 'resume'):
            self.assertEqual(hub.route(intent)['next'], 'select-skill')
            self.assertIsNone(hub.route(intent)['workflow'])

    def test_route_resolves_known_formats_without_another_question(self):
        cases = [
            ('create', 'short-form', 'documentary', 'short'),
            ('create', 'long-form', 'explainer', 'explainer'),
            ('create', 'long-form', None, 'documentary'),
            ('repurpose', 'short-form', None, 'repurpose'),
            ('repurpose', 'long-form', None, 'repurpose'),
        ]
        for intent, video_format, kind, workflow in cases:
            with self.subTest(intent=intent, video_format=video_format, kind=kind):
                decision = hub.route(intent, video_format, kind)
                self.assertEqual(decision['workflow'], workflow)
                self.assertEqual(decision['format'], video_format)
                self.assertNotIn('question', decision)
                self.assertIn(workflow, hub.catalog()['workflows'])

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

    def test_production_signoffs_follow_version_and_invalidate_downstream(self):
        with tempfile.TemporaryDirectory() as temp:
            root = self.fixture(temp)
            project = hub.new_project(root, 'review-story', 'short', '')
            (project / 'cut.txt').write_text('render surrogate', encoding='utf-8')

            def gate(name, action, version, artifacts=(), note=''):
                return engine.record_gate(root, 'review-story', name, action, version, artifacts, note)

            with self.assertRaises(ValueError):
                gate('final-cut', 'submit', 'v1', ['cut.txt'])
            gate('script', 'submit', 'v1', ['script.md'])
            gate('script', 'revise', 'v1', note='User requested a clearer opening.')
            gate('script', 'submit', 'v2', ['script.md'])
            with self.assertRaises(ValueError):
                gate('script', 'approve', 'v1', note='Old approval')
            gate('script', 'approve', 'v2', note='User approved v2.')
            gate('final-cut', 'submit', 'v1', ['cut.txt'])
            gate('final-cut', 'approve', 'v1', note='User approved cut v1.')
            gate('release', 'submit', 'v1', ['release.md'])
            gate('release', 'approve', 'v1', note='User approved release v1.')
            (project / 'script.md').write_text('new opening', encoding='utf-8')
            states = engine.queue(root)['projects'][0]['gates']
            self.assertTrue(all(value == 'stale' for value in states.values()))
            gate('script', 'submit', 'v3', ['script.md'])
            gate('script', 'approve', 'v3', note='User approved revised script.')
            self.assertEqual(hub.status(root, 'review-story')['editorial_gates']['release']['state'], 'stale')
            self.assertEqual(len(json.loads((project / 'project.json').read_text())['feedback']), 5)

    def test_benchmark_keeps_formats_separate_and_ignores_same_day_rates(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'comparables.csv'
            path.write_text(
                'cohort,format,video_url,published_at,observed_at,views\n'
                'topic,short-form,short-1,2026-12-01,2026-12-11,100\n'
                'topic,short-form,short-2,2026-12-11,2026-12-11,200\n'
                'topic,long-form,long-1,2026-12-01,2026-12-11,3000\n',
                encoding='utf-8',
            )
            long_form, short_form = engine.benchmark(path)
            self.assertEqual(long_form['median_views'], 3000)
            self.assertEqual(short_form['median_views'], 150)
            self.assertEqual(short_form['sample_size'], 2)
            self.assertEqual(short_form['views_per_day_sample_size'], 1)
            self.assertEqual(short_form['median_views_per_day'], 10)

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
