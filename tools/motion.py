"""Project-local launchers for optional motion skills; no accounts or paid APIs."""
from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from studio_runtime import find_tool

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'tools/motion-runtime'
SKILLS = ROOT / '.agents/skills'


def within_workspace(value: str | Path) -> Path:
    path = Path(value).expanduser().resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError('Choose a path inside this workspace.')
    return path


def browser_path() -> Path | None:
    override = os.environ.get('STUDIO_BROWSER_EXECUTABLE')
    if override:
        path = Path(override)
        if not path.is_file():
            raise ValueError('STUDIO_BROWSER_EXECUTABLE does not point to a browser.')
        return path
    patterns = ['chromium-*/chrome-win64/chrome.exe', 'chromium-*/chrome-linux/chrome',
                'chromium-*/chrome-linux64/chrome',
                'chromium-*/chrome-mac*/Chromium.app/Contents/MacOS/Chromium']
    for pattern in patterns:
        found = sorted((ROOT / '.cache/playwright').glob(pattern), reverse=True)
        if found:
            return found[0]
    # Browser bundle layouts can differ by platform/release; ask the installed package too.
    if (RUNTIME / 'node_modules/playwright/package.json').is_file():
        env = os.environ.copy()
        env['PLAYWRIGHT_BROWSERS_PATH'] = str(ROOT / '.cache/playwright')
        result = subprocess.run(['node', '-e', "process.stdout.write(require('playwright').chromium.executablePath())"],
                                cwd=RUNTIME, env=env, capture_output=True, text=True)
        if result.returncode == 0 and Path(result.stdout).is_file():
            return Path(result.stdout)
    for command in ['chromium', 'chromium-browser', 'google-chrome']:
        found = shutil.which(command)
        if found:
            return Path(found)
    for value in ['C:/Program Files/Google/Chrome/Application/chrome.exe',
                  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome']:
        if Path(value).is_file():
            return Path(value)
    return None


def environment() -> dict[str, str]:
    env = os.environ.copy()
    paths = {
        'STUDIO_ROOT': ROOT,
        'PLAYWRIGHT_BROWSERS_PATH': ROOT / '.cache/playwright',
        'PUPPETEER_CACHE_DIR': ROOT / '.cache/puppeteer',
        'npm_config_cache': ROOT / '.cache/npm',
        'PIP_CACHE_DIR': ROOT / '.cache/pip',
        'HF_HOME': ROOT / '.cache/huggingface',
        'UV_CACHE_DIR': ROOT / '.cache/uv',
        'STUDIO_MATHJAX': RUNTIME / 'node_modules/mathjax-full/es5/tex-svg.js',
        'TEMP': ROOT / '.cache/tmp', 'TMP': ROOT / '.cache/tmp',
    }
    for key, value in paths.items():
        env[key] = str(value)
    (ROOT / '.cache/tmp').mkdir(parents=True, exist_ok=True)
    env['PUPPETEER_SKIP_DOWNLOAD'] = 'true'
    env['REMOTION_DISABLE_TELEMETRY'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    env['PYTHONUTF8'] = '1'
    tool_dirs = {str(Path(find_tool(name)).parent) for name in ['ffmpeg', 'ffprobe']}
    env['PATH'] = os.pathsep.join(sorted(tool_dirs) + [env.get('PATH', '')])
    browser = browser_path()
    if browser:
        env['STUDIO_BROWSER_EXECUTABLE'] = str(browser)
        env['REMOTION_BROWSER_EXECUTABLE'] = str(browser)
    return env


def run(command: list[str | Path], *, cwd: Path = ROOT) -> None:
    subprocess.run([str(item) for item in command], cwd=cwd, env=environment(), check=True)


def npm(*args: str) -> None:
    # Invoke npm's JS entry directly: avoids shell interpolation and .cmd quoting on Windows.
    executable = shutil.which('npm')
    if not executable:
        raise ValueError('Node.js/npm is required. Install Node 22.12+ and rerun setup.')
    candidates = [Path(executable).parent / 'node_modules/npm/bin/npm-cli.js',
                  Path(executable).resolve().parent.parent / 'lib/node_modules/npm/bin/npm-cli.js']
    cli = next((path for path in candidates if path.is_file()), None)
    if cli:
        run(['node', cli, *args], cwd=RUNTIME)
    elif os.name != 'nt':
        run([executable, *args], cwd=RUNTIME)
    else:
        raise ValueError('Cannot locate npm-cli.js beside npm; check your Node installation.')


def link_dependencies(parent: Path) -> None:
    target = parent / 'node_modules'
    source = RUNTIME / 'node_modules'
    if not source.is_dir():
        raise ValueError('Motion dependencies are missing; run setup first.')
    if target.exists():
        if target.resolve() != source.resolve():
            raise ValueError(f'Preserving existing dependencies at {target}; choose a fresh project.')
        return
    if os.name == 'nt':
        # Literal arguments to PowerShell; junctions need no administrator privileges.
        quote = lambda path: "'" + str(path).replace("'", "''") + "'"
        script = f"$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; New-Item -ItemType Junction -Path {quote(target)} -Target {quote(source)} | Out-Null"
        encoded = base64.b64encode(script.encode('utf-16le')).decode('ascii')
        run(['powershell', '-NoProfile', '-EncodedCommand', encoded])
    else:
        target.symlink_to(source, target_is_directory=True)


def setup() -> None:
    version = subprocess.check_output(['node', '--version'], text=True).strip().lstrip('v')
    if tuple(map(int, version.split('.')[:2])) < (22, 12):
        raise ValueError('This pinned runtime requires Node.js 22.12 or newer.')
    npm('ci' if (RUNTIME / 'package-lock.json').is_file() else 'install',
        '--ignore-scripts', '--no-audit', '--no-fund')
    if not browser_path():
        run(['node', RUNTIME / 'node_modules/playwright/cli.js', 'install', 'chromium'])
    for name in ['handdrawn-explainer', 'bang-motion']:
        link_dependencies(SKILLS / name)
    doctor()


def doctor() -> None:
    print('Node:', subprocess.check_output(['node', '--version'], text=True).strip())
    for name in ['ffmpeg', 'ffprobe']:
        print(name + ':', find_tool(name))
    print('Browser:', browser_path() or 'MISSING: run setup')
    print('Motion runtime:', 'installed' if (RUNTIME / 'node_modules/remotion/package.json').is_file()
          else 'MISSING: run setup')
    for item in json.loads((ROOT / 'tools/motion-sources.json').read_text())['sources']:
        print(item['skill'] + ': ' + item['status'])
    for name in ['paint-mv', 'anything2explainer']:
        installed = ROOT / '.cache/motion' / name / 'installed.json'
        print(name + ' private runtime: ' + ('installed' if installed.is_file() else 'run setup-optional'))


def new_project(kind: str, destination: str) -> None:
    target = within_workspace(destination)
    if target.exists():
        raise ValueError('Destination exists; choose a new project directory.')
    if kind == 'remotion':
        shutil.copytree(RUNTIME / 'template', target)
        link_dependencies(target)
    elif kind == 'whiteboard':
        target.mkdir(parents=True)
        shutil.copyfile(RUNTIME / 'smoke-scene.json', target / 'scene.json')
    elif kind == 'bang':
        target.mkdir(parents=True)
        shutil.copyfile(SKILLS / 'bang-motion/assets/starter-opener.html', target / 'index.html')
    print('Created:', target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('setup', help='Install the isolated, pinned optional Node runtime')
    sub.add_parser('doctor', help='Report prerequisites and integration restrictions')
    optional = sub.add_parser('setup-optional', help='Install private cached Paint/Anything engines; no rights grant')
    optional.add_argument('kind', choices=['paint', 'anything', 'both'])
    create_optional = sub.add_parser('new-optional', help='Create a local-only project from a cached optional template')
    create_optional.add_argument('kind', choices=['paint', 'anything'])
    create_optional.add_argument('destination')
    create_optional.add_argument('--audio')
    for name in ['paint', 'anything']:
        command = sub.add_parser(name, help='Run an installed optional local project')
        command.add_argument('project')
        command.add_argument('args', nargs=argparse.REMAINDER)
    new = sub.add_parser('new', help='Create an editable project without overwriting files')
    new.add_argument('kind', choices=['remotion', 'whiteboard', 'bang'])
    new.add_argument('destination')
    board = sub.add_parser('handdrawn', help='Run a whiteboard build, narrate or render script')
    board.add_argument('action', choices=['build', 'narrate', 'render'])
    board.add_argument('args', nargs=argparse.REMAINDER)
    remotion = sub.add_parser('remotion', help='Run the pinned Remotion CLI in a project')
    remotion.add_argument('project')
    remotion.add_argument('args', nargs=argparse.REMAINDER)
    bang = sub.add_parser('bang', help='Export a served Bang Motion page to PNG frames')
    bang.add_argument('url')
    bang.add_argument('out')
    args = parser.parse_args()
    try:
        if args.command == 'setup':
            setup()
        elif args.command == 'doctor':
            doctor()
        elif args.command == 'setup-optional':
            import optional_motion
            optional_motion.setup(args.kind)
        elif args.command == 'new-optional':
            import optional_motion
            optional_motion.new_project(args.kind, args.destination, args.audio)
        elif args.command in {'paint', 'anything'}:
            import optional_motion
            optional_motion.action(args.command, args.project, args.args)
        elif args.command == 'new':
            new_project(args.kind, args.destination)
        elif args.command == 'handdrawn':
            run(['node', SKILLS / f'handdrawn-explainer/scripts/{args.action}.mjs', *args.args])
        elif args.command == 'remotion':
            project = within_workspace(args.project)
            link_dependencies(project)
            run(['node', RUNTIME / 'node_modules/@remotion/cli/remotion-cli.js', *args.args], cwd=project)
        elif args.command == 'bang':
            os.environ['URL'] = args.url
            os.environ['OUT'] = str(within_workspace(args.out))
            run(['node', SKILLS / 'bang-motion/scripts/export-frames.mjs'])
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print('Motion setup/action failed:', exc, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
