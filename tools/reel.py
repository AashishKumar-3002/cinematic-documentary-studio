"""Project-local FFmpeg Skill runtime; no global agent registration or cloud calls."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import motion

ROOT = motion.ROOT
SOURCE = json.loads((ROOT / 'tools/reel_sources.json').read_text())['sources']['ffmpeg-skill']


def setup():
    review = ROOT / '.cache/reel-tool-review/ffmpeg-skill'
    target = review if (review / '.git').is_dir() else ROOT / '.cache/reel-tools/ffmpeg-skill'
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        motion.run(['git', 'clone', '--no-checkout', '--filter=blob:none',
                    'https://github.com/' + SOURCE['repo'], target])
        motion.run(['git', '-C', target, 'checkout', '--detach', SOURCE['revision']])
    actual = subprocess.check_output(['git', '-C', str(target), 'rev-parse', 'HEAD'], text=True).strip()
    if actual != SOURCE['revision']:
        raise ValueError('Cached toolkit differs from the reviewed revision; preserving it untouched.')
    if not (target / 'scripts/probe.py').is_file():
        motion.run(['git', '-C', target, 'sparse-checkout', 'add', 'scripts', 'references', 'templates', 'mcp'])
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('setup')
    for name in ['doctor', 'contract']:
        command = sub.add_parser(name)
        command.add_argument('args', nargs=argparse.REMAINDER)
    edit = sub.add_parser('edit')
    edit.add_argument('tool')
    edit.add_argument('args', nargs=argparse.REMAINDER)
    args, extra = parser.parse_known_args()
    if extra:
        if args.command in {'doctor', 'contract'}:
            args.args.extend(extra)
        else:
            parser.error('Unrecognized arguments: ' + ' '.join(extra))
    try:
        target = setup()
        os.environ['FFMPEG_SKILL_ROOTS'] = str(ROOT)
        if args.command == 'setup':
            print('Local FFmpeg editor ready:', target)
        elif args.command in {'doctor', 'contract'}:
            motion.run([sys.executable, target / 'scripts/_contract.py', args.command, *args.args])
        else:
            if not re.fullmatch('[a-z][a-z0-9_]*', args.tool):
                raise ValueError('Use a public toolkit name such as probe, cut, fit, caption or look.')
            script = target / 'scripts' / (args.tool + '.py')
            if not script.is_file():
                raise ValueError('Unknown tool; inspect the local contract first.')
            motion.run([sys.executable, script, *args.args])
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print('Reel tool failed:', exc, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
