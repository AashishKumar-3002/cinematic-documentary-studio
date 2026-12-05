"""Install optional third-party runtimes privately in the project cache.

Setup does not grant commercial-use or redistribution rights. Downloaded engine
source and upstream templates never enter the repository publication set.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import urllib.request

import motion

ROOT = motion.ROOT
CACHE = ROOT / '.cache/motion'
PAINT = CACHE / 'paint-mv'
ANYTHING = CACHE / 'anything2explainer'
ENGINE_REVISION = 'dff37f6b154e21dc21d9f27509debb059c5e0206'
ENGINE_FILES = ['render.mjs', 'studio.html', 'src/core.js', 'src/timeline.js',
                'src/props.js', 'src/clawd.js', 'src/cast.js', 'STORYBOARD.md', 'README.md']


def download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={'User-Agent': 'cinematic-documentary-studio-setup'})
    with urllib.request.urlopen(request, timeout=90) as response:
        data = response.read(4 * 1024 * 1024 + 1)
    if len(data) > 4 * 1024 * 1024:
        raise ValueError('Source download exceeds its expected size: ' + url)
    return data


def npm_at(directory: Path) -> None:
    previous = motion.RUNTIME
    try:
        motion.RUNTIME = directory
        motion.npm('ci' if (directory / 'package-lock.json').exists() else 'install',
                   '--ignore-scripts', '--no-audit', '--no-fund')
    finally:
        motion.RUNTIME = previous


def setup_paint() -> None:
    template = PAINT / 'template'
    ready = PAINT / 'installed.json'
    if ready.is_file():
        print('Paint engine already installed:', template)
        return
    shutil.copytree(motion.SKILLS / 'paint-mv/template', template, dirs_exist_ok=True)
    base = f'https://raw.githubusercontent.com/JohnHeibel/PDoomVideo/{ENGINE_REVISION}/'
    tree = json.loads(download(f'https://api.github.com/repos/JohnHeibel/PDoomVideo/git/trees/{ENGINE_REVISION}?recursive=1'))
    chapters = [entry['path'] for entry in tree['tree'] if entry['path'].startswith('src/ch/') and entry['path'].endswith('.js')]
    records = []

    def fetch(relative: str) -> tuple[str, bytes]:
        return relative, download(base + relative)

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for relative, data in pool.map(fetch, ENGINE_FILES + chapters):
            target = PAINT / 'upstream' / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            records.append({'path': relative, 'sha256': hashlib.sha256(data).hexdigest()})
            if relative in ENGINE_FILES[:7]:
                copied = template / relative
                copied.parent.mkdir(parents=True, exist_ok=True)
                copied.write_bytes(data)
    # Apply the supplied platform/song patch to the private template only.
    patch = motion.SKILLS / 'paint-mv/template.patch'
    motion.run(['git', 'apply', '--check', patch], cwd=template)
    motion.run(['git', 'apply', patch], cwd=template)
    runtime = PAINT / 'runtime'
    runtime.mkdir(parents=True, exist_ok=True)
    for name in ['package.json', 'package-lock.json']:
        shutil.copyfile(template / name, runtime / name)
    npm_at(runtime)
    ready.write_text(json.dumps({'engine_revision': ENGINE_REVISION, 'files': records,
        'scope': 'private local installation; not a redistribution or commercial licence grant'}, indent=2) + '\n')
    print('Paint template ready:', template, flush=True)


def source_checkout() -> Path:
    entry = next(item for item in json.loads((ROOT / 'tools/motion-sources.json').read_text())['sources']
                 if item['skill'] == 'anything2explainer')
    review = ROOT / '.cache/skill-review/anything2explainer'
    clone = review if (review / '.git').exists() else CACHE / 'sources/anything2explainer'
    if not clone.exists():
        clone.parent.mkdir(parents=True, exist_ok=True)
        motion.run(['git', 'clone', '--no-checkout', '--filter=blob:none', entry['source'], clone])
        motion.run(['git', '-C', clone, 'checkout', '--detach', entry['revision']])
    revision = subprocess.check_output(['git', '-C', str(clone), 'rev-parse', 'HEAD'], text=True).strip()
    if revision != entry['revision']:
        raise ValueError('Cached source revision differs from the reviewed pin; preserving it untouched.')
    return clone


def setup_anything() -> None:
    checkout = source_checkout()
    target = ANYTHING / 'template'
    if (ANYTHING / 'installed.json').is_file():
        print('Anything2explainer already installed:', target)
        return
    shutil.copytree(checkout / 'template', target, dirs_exist_ok=True)
    shutil.copyfile(checkout / 'LICENSE', ANYTHING / 'LICENSE')
    motion.link_dependencies(target)
    # Typecheck the actual upstream template using the matching shared Remotion runtime.
    motion.run(['node', motion.RUNTIME / 'node_modules/typescript/lib/tsc.js', '--noEmit'], cwd=target)
    (ANYTHING / 'installed.json').write_text(json.dumps({'template': str(target.relative_to(ROOT)),
        'source_revision': subprocess.check_output(['git', '-C', str(checkout), 'rev-parse', 'HEAD'], text=True).strip(),
        'usage': 'Noncommercial use only unless the author has authorized the intended commercial use.'}, indent=2) + '\n')
    print('Anything2explainer template ready:', target, flush=True)


def setup(kind: str) -> None:
    if kind in {'paint', 'both'}:
        setup_paint()
    if kind in {'anything', 'both'}:
        setup_anything()


def new_project(kind: str, destination: str, audio: str | None = None) -> None:
    target = motion.within_workspace(destination)
    if target.exists():
        raise ValueError('Choose a new destination; existing work will not be overwritten.')
    if kind == 'anything':
        if not (ANYTHING / 'installed.json').exists():
            raise ValueError('Run setup-optional anything first.')
        # These projects contain restricted source. Keep them in the ignored local cache.
        if not target.is_relative_to(CACHE):
            raise ValueError('Anything2explainer projects belong under .cache/motion/ until redistribution rights are supplied.')
        shutil.copytree(ANYTHING / 'template', target, ignore=shutil.ignore_patterns('node_modules'))
        shutil.copyfile(ANYTHING / 'LICENSE', target / 'LICENSE')
        motion.link_dependencies(target)
        config = target / 'src/config.ts'
        settings = config.read_text(encoding='utf-8').replace("lang: 'zh'", "lang: 'en'")
        for old, new in [("rest: '主题名'", "rest: ''"), ("tagline: '一句话钩子'", "tagline: 'Follow the explanation'"),
                         ("text: '第一节名'", "text: 'Setup check'"), ("text: '第二节名'", "text: 'Next steps'")]:
            settings = settings.replace(old, new)
        config.write_text(settings, encoding='utf-8')
        (target / 'script/narration.txt').write_text(
            '# CHAPTER 1 Getting started\n'
            'This is a local setup check.|The narration runs on this computer.\n'
            'Replace this sample with your own script.\n', encoding='utf-8')
    else:
        if not audio:
            raise ValueError('Paint initialization needs --audio <local audio file>.')
        if not (PAINT / 'installed.json').exists():
            raise ValueError('Run setup-optional paint first.')
        if not target.is_relative_to(CACHE):
            raise ValueError('Paint engine projects belong under .cache/motion/; engine source must stay out of Git.')
        motion.run(['node', motion.SKILLS / 'paint-mv/scripts/new_project.mjs', target,
                    '--audio=' + str(motion.within_workspace(audio)), '--no-install'])
        previous = motion.RUNTIME
        try:
            motion.RUNTIME = PAINT / 'runtime'
            motion.link_dependencies(target)
        finally:
            motion.RUNTIME = previous
    print('Created local-only project:', target)


def action(kind: str, project: str, arguments: list[str]) -> None:
    target = motion.within_workspace(project)
    if not target.is_relative_to(CACHE):
        raise ValueError('Use a project under .cache/motion/.')
    if kind == 'paint':
        browser = motion.browser_path()
        if not browser:
            raise ValueError('Run the motion runtime setup to install a browser.')
        motion.run(['node', target / 'render.mjs', '--chrome=' + str(browser), *arguments], cwd=target)
    elif arguments and arguments[0] == 'narrate':
        # The upstream ONNX adapter uses the same local models and approved voice.
        import os
        os.environ.update({'TTS_ENGINE': 'kokoro_onnx', 'KOKORO_ONNX_MODEL': str(ROOT / 'models/kokoro-v1.0.onnx'),
            'KOKORO_ONNX_VOICES': str(ROOT / 'models/voices-v1.0.bin'), 'KOKORO_ONNX_VOICE': 'af_heart',
            'KOKORO_ONNX_LANG': 'en-us', 'KOKORO_SPEED': '0.90'})
        motion.run([ROOT / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python'),
                    target / 'scripts/tts_build.py', *arguments[1:]], cwd=target)
    else:
        motion.run(['node', motion.RUNTIME / 'node_modules/@remotion/cli/remotion-cli.js', *arguments], cwd=target)
