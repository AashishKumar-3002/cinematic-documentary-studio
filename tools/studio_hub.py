"""Discover workflows, scaffold projects and install local agent bridge skills."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

from tools import director, production_engine

ROOT = Path(__file__).resolve().parents[1]
AGENTS = {'claude': '.claude/skills', 'cursor': '.cursor/skills',
          'copilot': '.github/skills', 'codex': '.agents/skills',
          'generic': '.agent-skills'}
INTENTS = ('create', 'repurpose', 'revise', 'review', 'research', 'package', 'resume')
FORMATS = ('short-form', 'long-form')
VIDEO_KINDS = ('documentary', 'explainer', 'fiction', 'campaign', 'custom')


def catalog(root=ROOT):
    return json.loads((root / 'hub/catalog.json').read_text(encoding='utf-8'))


def selection(data, pack):
    if pack == 'all':
        return sorted(data['skills'])
    if pack not in data['packs']:
        raise ValueError(f'Unknown pack: {pack}')
    return list(dict.fromkeys(['content-studio'] + data['packs'][pack]['skills']))


def digest(value):
    return hashlib.sha256(value).hexdigest()


def route(intent, video_format=None, kind=None):
    """Resolve workflow from the intent extracted by the conversational agent."""
    decision = {'intent': intent, 'format': video_format, 'workflow': None}
    if intent not in ('create', 'repurpose'):
        return {**decision, 'next': 'select-skill'}
    if video_format is None:
        return {**decision, 'next': 'clarify-format',
                'question': 'Do you want a short-form or long-form video?'}
    if intent == 'repurpose':
        workflow = 'repurpose'
    elif kind in ('fiction', 'campaign', 'custom'):
        workflow = kind
    elif video_format == 'short-form':
        workflow = 'short'
    else:
        workflow = kind or 'documentary'
    return {**decision, 'workflow': workflow, 'next': 'select-skill'}


def install(root, destination, pack, dry_run=False):
    """Write small loaders, retaining canonical source paths and all upstream files."""
    data = catalog(root)
    destination = destination.expanduser().resolve()
    names = selection(data, pack)
    plans = []
    for name in names:
        source = (root / '.agents/skills' / name).resolve()
        target = destination / name
        if target.resolve() == source:
            plans.append((name, 'native', None, None))
            continue
        source_text = (source / 'SKILL.md').read_text(encoding='utf-8')
        header = source_text.split('---', 2)[1].strip()
        text = (f'---\n{header}\n---\n\n'
                f'# Studio bridge: {name}\n\n'
                f'Read the canonical skill at `{(source / "SKILL.md").as_posix()}` in full. '
                f'Resolve its relative resources against `{source.as_posix()}`. '
                f'The studio workspace is `{root.as_posix()}`; run its commands there.\n\n'
                'Read the workspace AGENTS.md and hub/START_HERE.md for studio routing, '
                'project handoffs, budgets and publishing boundaries. '
                'If the workspace moved or is unavailable, stop and reinstall this bridge. '
                'This bridge does not install dependencies or grant external-action permission.\n')
        body = text.encode('utf-8')
        marker = target / '.studio-bridge.json'
        if target.exists():
            if target.is_symlink() or not marker.is_file():
                raise ValueError(f'Refusing to replace unmanaged skill: {target}')
            record = json.loads(marker.read_text(encoding='utf-8'))
            if record.get('studio_root') != str(root.resolve()):
                raise ValueError(f'Bridge belongs to another workspace: {target}')
            if digest((target / 'SKILL.md').read_bytes()) != record.get('sha256'):
                raise ValueError(f'Bridge has local edits; refusing overwrite: {target}')
        plans.append((name, 'bridge', target, body))
    # Preflight every collision before any writes. No recursive deletes or symlink privileges.
    if not dry_run:
        for name, mode, target, body in plans:
            if mode == 'native':
                continue
            target.mkdir(parents=True, exist_ok=True)
            (target / 'SKILL.md').write_bytes(body)
            (target / '.studio-bridge.json').write_text(json.dumps({
                'studio_root': str(root.resolve()), 'skill': name, 'sha256': digest(body)
            }, indent=2) + '\n', encoding='utf-8')
    return [{'skill': name, 'mode': mode} for name, mode, _, _ in plans]


def new_project(root, slug, workflow, title):
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', slug) or len(slug) > 64:
        raise ValueError('Use a lowercase project slug with letters, digits and hyphens (max 64).')
    if workflow not in catalog(root)['workflows']:
        raise ValueError(f'Unknown workflow: {workflow}')
    destination = root / 'projects' / slug
    if destination.exists():
        raise ValueError(f'Project already exists: {destination}')
    if not destination.resolve().is_relative_to((root / 'projects').resolve()):
        raise ValueError('Project must remain under projects/.')
    profile = json.loads((root / 'projects/production-profile.json').read_text(encoding='utf-8'))
    shutil.copytree(root / 'templates/content-project', destination)
    if workflow != 'documentary':
        profile = {'tools_budget': profile['tools_budget'], 'primary_workflow': workflow, 'voice': {}}
        (destination / 'brief.md').write_text(
            '# Creative brief\n\n- Viewer and intended response\n- Required beats or deliverables\n'
            '- Source material, credits and restrictions\n- Sound, dialogue or silence\n'
            '- Destination, duration and canvas\n- Acceptance criteria\n', encoding='utf-8')
        (destination / 'editorial-review.md').write_text(
            '# Editorial review\n\n- Version and objective\n- Fidelity to the brief\n'
            '- Timing and clarity\n- Asset availability, rights and feasibility\n'
            '- Revisions before sign-off\n', encoding='utf-8')
        (destination / 'script.md').write_text(
            '# Script or edit outline\n\n## Intent and constraints\n\n'
            '## Sequence\n\n| Beat | Picture or source | Dialogue, text or sound | Timing |\n'
            '| --- | --- | --- | --- |\n\n## Ending or loop point\n', encoding='utf-8')
    manifest = {'schema_version': 1, 'id': slug, 'title': title or slug,
                'workflow': workflow, 'stage': 'brief', 'profile': profile,
                'reviews': [], 'editorial_gates': {}, 'feedback': [], 'outputs': [],
                'next_action': 'Complete brief.md and confirm the intended outcome.'}
    (destination / 'project.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    return destination


def status(root, slug):
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', slug):
        raise ValueError('Invalid project slug.')
    folder = root / 'projects' / slug
    if not folder.resolve().is_relative_to((root / 'projects').resolve()):
        raise ValueError('Project must remain under projects/.')
    manifest = json.loads((folder / 'project.json').read_text(encoding='utf-8'))
    workflow = catalog(root)['workflows'][manifest['workflow']]
    stages = []
    for stage in workflow['stages']:
        records = [r for r in manifest.get('reviews', []) if r.get('stage') == stage]
        stages.append({'stage': stage, 'reviews': records,
                       'artifacts': [{'path': p, 'exists': (folder / p).is_file()}
                                     for p in catalog(root)['stages'][stage]['artifacts']]})
    return {'id': slug, 'stage': manifest['stage'], 'next_action': manifest['next_action'],
            'director': manifest.get('director'),
            'editorial_gates': production_engine.gate_status(folder, manifest),
            'note': 'Existence is not approval. Reviews are human/agent records, not automatic quality proof.',
            'stages': stages}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    director.register(subs, FORMATS)
    from tools import motion_cli
    motion_cli.register(subs)
    engines = subs.add_parser('engines', help='Check offline render routes and dependencies')
    mode = engines.add_mutually_exclusive_group()
    for flag, desc in [('discover', 'Find installed engines and report versions'),
                       ('setup', 'Install locked web runtimes in the project cache'),
                       ('repair', 'Rebuild the cached web runtimes'),
                       ('verify', 'Render sample scenes with available engines'),
                       ('benchmark', 'Measure sample render time and optional memory use')]:
        mode.add_argument('--' + flag, action='store_true', help=desc)
    engines.add_argument('--only', action='append', help='Limit verification to this route (repeatable)')
    produce = subs.add_parser('produce', help='Plan, render, review and assemble local shots')
    produce.add_argument('slug')
    produce.add_argument('action', choices=('plan', 'benchmark', 'render', 'assess', 'correct', 'batch', 'review', 'assemble'))
    produce.add_argument('--shot')
    produce.add_argument('--note')
    dashboard = subs.add_parser('dashboard', help='Run the local studio dashboard')
    dashboard.add_argument('--port', type=int, default=8765)
    ls = subs.add_parser('list', help='List skill packs and content workflows')
    ls.add_argument('--json', action='store_true')
    plan = subs.add_parser('plan', help='Show stage handoffs and skills for a workflow')
    plan.add_argument('workflow', choices=list(catalog()['workflows']))
    routing = subs.add_parser('route', help='Resolve a workflow from agent-interpreted intent')
    routing.add_argument('--intent', required=True, choices=INTENTS)
    routing.add_argument('--format', choices=FORMATS)
    routing.add_argument('--kind', choices=VIDEO_KINDS, help='Type of new video')
    new = subs.add_parser('new', help='Create an editable content-project scaffold')
    new.add_argument('slug'); new.add_argument('--workflow', default='documentary', choices=list(catalog()['workflows']))
    new.add_argument('--title', default='')
    state = subs.add_parser('status', help='Read project state and artifact existence; does not approve')
    state.add_argument('slug')
    subs.add_parser('queue', help='Show candidate slate and project sign-off status')
    bench = subs.add_parser('benchmark', help='Summarize a local comparable-video snapshot CSV')
    bench.add_argument('csv', type=Path)
    gate = subs.add_parser('gate', help='Submit an artifact or record an explicit user decision')
    gate.add_argument('slug')
    gate.add_argument('gate', choices=production_engine.GATES)
    gate.add_argument('action', choices=('submit', 'approve', 'revise'))
    gate.add_argument('--version', required=True)
    gate.add_argument('--artifact', action='append', default=[])
    gate.add_argument('--note', default='')
    inst = subs.add_parser('install', help='Install project-local agent bridges; no packages or accounts')
    inst.add_argument('--agent', choices=list(AGENTS), default='codex')
    inst.add_argument('--pack', default='core', choices=list(catalog()['packs']) + ['all'])
    inst.add_argument('--target', type=Path, help='Exact skills directory; overrides agent default')
    inst.add_argument('--dry-run', action='store_true')
    subs.add_parser('doctor', help='Check hub integrity and report core runtime presence').add_argument(
        '--deep', action='store_true', help='Include local engine diagnostics')
    args = parser.parse_args(argv)
    try:
        data = catalog()
        if args.command == 'motion':
            print(json.dumps(motion_cli.execute(ROOT, args), indent=2))
        elif args.command == 'engines' or (args.command == 'doctor' and args.deep):
            from tools import engine_runtime, engine_checks, local_cut
            if args.command == 'doctor':
                director.library(ROOT)
                args.setup = args.repair = args.verify = args.benchmark = False
                args.discover, args.only = True, None
            if args.only and not (args.verify or args.benchmark):
                raise ValueError('--only needs --verify or --benchmark.')
            if set(args.only or []) - set(local_cut.ROUTES):
                raise ValueError('Unknown route. Choose from ' + ', '.join(local_cut.ROUTES))
            installed = engine_runtime.setup(ROOT, args.repair) if args.setup or args.repair else None
            result = local_cut.capabilities(ROOT)
            if installed:
                result['setup'] = installed
            if args.discover or args.benchmark:
                result['versions'] = engine_runtime.details(result['tools'])
                result['accelerators'] = engine_runtime.acceleration()
                result['python'] = sys.executable
                result['skills'] = len(data['skills'])
            if args.verify or args.benchmark:
                result['checks'] = engine_checks.verify(ROOT, result, args.only, args.benchmark)
            print(json.dumps(result, indent=2))
            if 'checks' in result:
                states = [row['state'] for row in result['checks'].values()]
                return int('failed' in states or 'passed' not in states or (bool(args.only) and 'skipped' in states))
        elif args.command == 'produce':
            from tools import local_cut
            print(json.dumps(local_cut.execute(ROOT, args.slug, args.action, args.shot, args.note), indent=2))
        elif args.command == 'dashboard':
            from tools.dashboard import serve
            serve(ROOT, args.port, new_project)
        elif args.command == 'bible':
            value = director.lookup(ROOT, args.query, args.html)
            print(value if args.html else json.dumps(value, indent=2))
        elif args.command == 'direct':
            print(json.dumps(director.intake(ROOT, args, new_project), indent=2))
        elif args.command == 'shots':
            print(json.dumps(director.shots(ROOT, args.slug, args.export), indent=2))
        elif args.command == 'list':
            if args.json:
                print(json.dumps(data, indent=2))
            else:
                print('WORKFLOWS')
                for name, value in data['workflows'].items(): print(f'  {name}: {value["purpose"]}')
                print('SKILL PACKS (installation does not install runtimes)')
                for name, value in data['packs'].items(): print(f'  {name}: {value["purpose"]}')
        elif args.command == 'plan':
            for name in data['workflows'][args.workflow]['stages']:
                stage = data['stages'][name]
                print(f'{name}: {stage["purpose"]}\n  Skills: {", ".join(stage["skills"])}\n'
                      f'  Handoff: {", ".join(stage["artifacts"])}\n  Review: {stage["review"]}')
        elif args.command == 'route':
            print(json.dumps(route(args.intent, args.format, args.kind), indent=2))
        elif args.command == 'new':
            print(new_project(ROOT, args.slug, args.workflow, args.title))
        elif args.command == 'status':
            print(json.dumps(status(ROOT, args.slug), indent=2))
        elif args.command == 'queue':
            print(json.dumps(production_engine.queue(ROOT), indent=2))
        elif args.command == 'benchmark':
            print(json.dumps(production_engine.benchmark(args.csv), indent=2))
        elif args.command == 'gate':
            entry = production_engine.record_gate(ROOT, args.slug, args.gate, args.action,
                                                  args.version, args.artifact, args.note)
            print(json.dumps(entry, indent=2))
        elif args.command == 'install':
            target = args.target or ROOT / AGENTS[args.agent]
            print(json.dumps({'dry_run': args.dry_run, 'target': str(target.resolve()),
                              'skills': install(ROOT, target, args.pack, args.dry_run)}, indent=2))
        elif args.command == 'doctor':
            director.library(ROOT)
            actual = {p.parent.name for p in (ROOT / '.agents/skills').glob('*/SKILL.md')}
            if actual != set(data['skills']): raise ValueError('Catalogue does not match installed skills.')
            for pack in data['packs']: selection(data, pack)
            python = ROOT / '.venv' / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')
            print(json.dumps({'hub': 'ok', 'skills': len(actual), 'core_python_present': python.is_file(),
                              'runtime_check': 'Run tools/setup.ps1 -CheckOnly or bash tools/setup.sh --check-only.',
                              'scope': 'Hub integrity and file presence only; no render or account checks.'}, indent=2))
        return 0
    except (ValueError, OSError, KeyError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1
