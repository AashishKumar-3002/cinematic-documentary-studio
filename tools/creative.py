"""Project-local setup and launchers for Lemo, PixelFX, librosa and Rapier."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import motion
from optional_motion import npm_at

ROOT = motion.ROOT
CACHE = ROOT / '.cache/creative'
EFFECTS = ROOT / 'tools/effects-runtime'
AUDIO = ROOT / '.audio-venv'
SOURCES = json.loads((ROOT / 'tools/creative-sources.json').read_text())['sources']


def audio_python() -> Path:
    return AUDIO / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')


def environment() -> None:
    os.environ.update({
        'NUMBA_CACHE_DIR': str(ROOT / '.cache/numba'),
        'LIBROSA_CACHE_DIR': str(ROOT / '.cache/librosa'),
        'LIBROSA_DATA_DIR': str(ROOT / '.cache/librosa-data'),
        'XDG_CACHE_HOME': str(ROOT / '.cache/xdg'),
        'MPLCONFIGDIR': str(ROOT / '.cache/matplotlib'),
        'RENDER_SLOT_DIR': str(ROOT / '.cache/lemo-render-slots'),
        'PYTHONUTF8': '1', 'PYTHONIOENCODING': 'utf-8',
    })
    browser = motion.browser_path()
    if browser:
        os.environ['PLAYWRIGHT_CHROME'] = str(browser)


def checkout(name: str) -> Path:
    source = SOURCES[name]
    reviewed = ROOT / '.cache/tool-review' / source['repo'].split('/')[1]
    target = reviewed if (reviewed / '.git').is_dir() else CACHE / 'sources' / name
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        motion.run(['git', 'clone', '--no-checkout', '--filter=blob:none',
                    'https://github.com/' + source['repo'], target])
        if name == 'lemo':
            motion.run(['git', '-C', target, 'sparse-checkout', 'set', '--no-cone',
                        '/*', '!/styles/*/demo/', '!/styleboard/', '!/docs/readme/', '!/styles/*/poster.jpg'])
        motion.run(['git', '-C', target, 'checkout', '--detach', source['revision']])
    revision = subprocess.check_output(['git', '-C', str(target), 'rev-parse', 'HEAD'], text=True).strip()
    if revision != source['revision']:
        raise ValueError('Preserving a checkout whose revision differs from the reviewed source pin: ' + str(target))
    return target


def link(parent: Path, runtime: Path = EFFECTS) -> None:
    previous = motion.RUNTIME
    try:
        motion.RUNTIME = runtime
        motion.link_dependencies(parent)
    finally:
        motion.RUNTIME = previous


def setup_audio(python: str | None) -> None:
    if not audio_python().is_file():
        candidates = [python] if python else [
            str(ROOT / '.research-venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')),
            'python3.12', 'python3.13', sys.executable]
        for candidate in candidates:
            try:
                result = subprocess.run([candidate, '-c', 'import sys;sys.exit(sys.version_info<(3,12))'], capture_output=True)
            except OSError:
                continue
            if result.returncode == 0:
                motion.run([candidate, '-m', 'venv', AUDIO])
                break
        else:
            raise ValueError('Supply an existing Python 3.12+ interpreter with setup audio --python PATH.')
    lock = ROOT / 'requirements-audio-lock.txt'
    motion.run([audio_python(), '-m', 'pip', 'install', '--disable-pip-version-check',
                '-r', lock if lock.is_file() else ROOT / 'requirements-audio.txt'])


def setup(kind: str, python: str | None) -> None:
    if kind in {'audio', 'lemo', 'all'}:
        setup_audio(python)
    if kind in {'physics', 'pixelfx', 'all'}:
        npm_at(EFFECTS)
    if kind in {'lemo', 'all'}:
        library = checkout('lemo')
        npm_at(library)
        print('Lemo ready:', library, '; styles:', len(list((library / 'styles').glob('*/STYLE.md'))))
    if kind in {'pixelfx', 'all'}:
        library = checkout('pixelfx')
        link(library)
        print('PixelFX ready:', library)


def status() -> None:
    print('Audio Python:', audio_python() if audio_python().is_file() else 'run setup audio')
    print('React/Rapier:', 'installed' if (EFFECTS / 'node_modules/@react-three/rapier/package.json').is_file() else 'run setup physics')
    for name in ['lemo', 'pixelfx']:
        source = SOURCES[name]
        paths = [ROOT / '.cache/tool-review' / source['repo'].split('/')[1], CACHE / 'sources' / name]
        print(name + ':', next((p for p in paths if p.is_dir()), 'run setup ' + name))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    install = sub.add_parser('setup')
    install.add_argument('kind', choices=['all', 'lemo', 'pixelfx', 'audio', 'physics'], default='all', nargs='?')
    install.add_argument('--python')
    sub.add_parser('status')
    pixel = sub.add_parser('pixelfx')
    pixel.add_argument('action', choices=['list', 'render', 'check', 'act', 'serve'])
    pixel.add_argument('args', nargs=argparse.REMAINDER)
    for name in ['lemo', 'lemo-python']:
        command = sub.add_parser(name)
        command.add_argument('script', help='Relative core/ or tools/ script inside the library')
        command.add_argument('args', nargs=argparse.REMAINDER)
    analyze = sub.add_parser('audio')
    analyze.add_argument('args', nargs=argparse.REMAINDER)
    physics = sub.add_parser('physics-check')
    physics.add_argument('--out', default='output/creative-smoke/physics')
    args = parser.parse_args()
    try:
        environment()
        if args.command == 'setup':
            setup(args.kind, args.python)
        elif args.command == 'status':
            status()
        elif args.command == 'pixelfx':
            library = checkout('pixelfx')
            extra = args.args
            if args.action in {'render', 'act'} and '--out' not in extra:
                extra = [*extra, '--out', str(ROOT / 'output/pixelfx')]
            motion.run(['node', library / f'tools/{args.action}.mjs', *extra], cwd=library)
        elif args.command.startswith('lemo'):
            library = checkout('lemo')
            script = (library / args.script).resolve()
            if not script.is_relative_to(library.resolve()) or not args.script.startswith(('core/', 'tools/')):
                raise ValueError('Choose a core/ or tools/ script inside the reviewed library.')
            os.environ['LEMO_OPUSCAR_HOME'] = str(library)
            executable = audio_python() if args.command == 'lemo-python' else 'node'
            extra = list(args.args)
            if args.script.startswith('core/render/') and extra:
                project = ROOT / extra[0]
                if (project / 'index.html').is_file():
                    extra[0] = str(project.resolve())
                if '--out' in extra:
                    index = extra.index('--out') + 1
                    extra[index] = str(motion.within_workspace(extra[index]))
            motion.run([executable, script, *extra], cwd=library)
        elif args.command == 'audio':
            motion.run([audio_python(), ROOT / 'tools/audio_analyze.py', *args.args])
        elif args.command == 'physics-check':
            motion.run(['node', EFFECTS / 'physics/check.mjs', '--out',
                        motion.within_workspace(args.out)], cwd=EFFECTS)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print('Creative tool failed:', exc, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
