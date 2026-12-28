"""Local production queue and versioned editorial decisions."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from statistics import mean, median
import tempfile

GATES = ('script', 'final-cut', 'release')


def benchmark(path):
    """Summarize recorded public snapshots by cohort and format."""
    groups = {}
    with path.open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            observed = datetime.fromisoformat(row['observed_at']).date()
            published = datetime.fromisoformat(row['published_at']).date()
            views = int(row['views'])
            age = (observed - published).days
            if views < 0 or age < 0:
                raise ValueError('Benchmark rows require nonnegative views and upload age.')
            key = row['cohort'], row['format'], observed
            videos = groups.setdefault(key, {})
            if row['video_url'] in videos:
                raise ValueError(f"Duplicate video snapshot in cohort {row['cohort']}: {row['video_url']}")
            videos[row['video_url']] = (views, age)
    results = []
    for (cohort, video_format, observed), videos in sorted(groups.items()):
        views, ages = zip(*videos.values())
        rates = [count / age for count, age in videos.values() if age >= 1]
        results.append({'cohort': cohort, 'format': video_format, 'observed_on': observed.isoformat(),
                        'sample_size': len(views), 'upload_age_days': [min(ages), max(ages)],
                        'mean_views': mean(views), 'median_views': median(views),
                        'views_per_day_sample_size': len(rates),
                        'median_views_per_day': round(median(rates), 2) if rates else None})
    return results


def project_folder(root, slug):
    parent = (root / 'projects').resolve()
    folder = (parent / slug).resolve()
    if Path(slug).name != slug or folder.parent != parent:
        raise ValueError('Choose a project directly under projects/.')
    return folder


def fingerprint(folder, paths):
    result = {}
    for item in paths:
        relative = Path(item)
        path = (folder / relative).resolve()
        if relative.is_absolute() or '..' in relative.parts or not path.is_relative_to(folder):
            raise ValueError(f'Review artifacts must be inside the project: {item}')
        if path == folder / 'project.json':
            raise ValueError('Submit the reviewed files separately from project.json, which stores the decision.')
        with path.open('rb') as source:
            result[relative.as_posix()] = hashlib.file_digest(source, 'sha256').hexdigest()
    return result


def gate_status(folder, manifest):
    """Check only the latest submission and its decision for each gate."""
    statuses = {}
    upstream_current = True
    history = manifest.get('editorial_gates', {})
    for gate in GATES:
        entries = history.get(gate, [])
        if not entries:
            statuses[gate] = {'state': 'not-submitted'}
            upstream_current = False
            continue
        entry = entries[-1]
        state = entry['state']
        try:
            unchanged = fingerprint(folder, entry['artifacts']) == entry['artifacts']
        except (FileNotFoundError, ValueError):
            unchanged = False
        if gate == "final-cut" and "director" in manifest:
            from tools.local_cut import RECEIPT
            unchanged = unchanged and RECEIPT in entry["artifacts"]
        if not unchanged or not upstream_current:
            state = 'stale'
        statuses[gate] = {**entry, 'state': state}
        upstream_current = state == 'approved'
    return statuses


def save_manifest(path, manifest):
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     suffix='.tmp', delete=False) as temp:
        pending = Path(temp.name)
        json.dump(manifest, temp, indent=2, ensure_ascii=False)
        temp.write('\n')
    try:
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def check_export(folder, manifest, script):
    info = manifest.get('director', {})
    snapshot = fingerprint(folder, ['production.json', 'direction.csv'])
    if (info.get('script_version') != script
            or info.get('plan_sha256') != snapshot['production.json']
            or info.get('direction_sha256') != snapshot['direction.csv']):
        raise ValueError('Run shots --export for the current plan and approved script first.')


def record_gate(root, slug, gate, action, version, artifacts, note):
    folder = project_folder(root, slug)
    path = folder / 'project.json'
    manifest = json.loads(path.read_text(encoding='utf-8'))
    statuses = gate_status(folder, manifest)
    history = manifest.setdefault('editorial_gates', {})
    entries = history.setdefault(gate, [])
    timestamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
    if action == 'submit':
        if not artifacts:
            raise ValueError('Submit at least one project-relative artifact.')
        if any(item['version'] == version for item in entries):
            raise ValueError('Use a new version for each submission.')
        earlier = GATES[:GATES.index(gate)]
        if any(statuses[item]['state'] != 'approved' for item in earlier):
            raise ValueError('Earlier sign-offs must be current before submission.')
        if 'director' in manifest:
            if gate == 'script':
                artifacts = [*artifacts, 'brief.md', 'script.md']
            elif gate == 'final-cut':
                from tools.local_cut import final_artifacts
                version_id = statuses['script']['version']
                check_export(folder, manifest, version_id)
                artifacts = [*artifacts, *final_artifacts(folder, version_id, artifacts)]
        for later in GATES[GATES.index(gate) + 1:]:
            later_entries = history.get(later, [])
            if later_entries and later_entries[-1]['state'] != 'stale':
                later_entries.append({**later_entries[-1], 'state': 'stale', 'recorded_at': timestamp})
        entry = {'version': version, 'artifacts': fingerprint(folder, artifacts),
                 'state': 'awaiting-signoff', 'note': note, 'recorded_at': timestamp}
    else:
        if artifacts:
            raise ValueError('Decisions apply to the artifacts already submitted.')
        if not note.strip():
            raise ValueError('Record the explicit user decision or feedback in --note.')
        current = statuses[gate]
        if current['state'] != 'awaiting-signoff' or current['version'] != version:
            raise ValueError('Decision requires the current, unchanged submission and its version.')
        entry = {**entries[-1], 'state': 'approved' if action == 'approve' else 'changes-requested',
                 'decision_note': note, 'recorded_at': timestamp}
        manifest.setdefault('feedback', []).append({
            'gate': gate, 'version': version, 'decision': entry['state'],
            'note': note, 'recorded_at': timestamp,
        })
    entries.append(entry)
    save_manifest(path, manifest)
    return entry


def queue(root):
    slate = root / 'research/studio-slate.csv'
    candidates = []
    if slate.is_file():
        with slate.open(encoding='utf-8-sig', newline='') as stream:
            candidates = list(csv.DictReader(stream))
    projects = []
    for path in sorted((root / 'projects').glob('*/project.json')):
        try:
            folder = project_folder(root, path.parent.name)
            manifest = json.loads((folder / path.name).read_text(encoding='utf-8'))
            gates = {gate: result['state'] for gate, result in gate_status(folder, manifest).items()}
            projects.append({'id': path.parent.name, 'stage': manifest.get('stage'),
                             'next_action': manifest.get('next_action'), 'gates': gates})
        except (OSError, ValueError, KeyError) as exc:
            projects.append({'id': path.parent.name, 'error': str(exc)})
    return {'slate': 'research/studio-slate.csv', 'candidates': candidates, 'projects': projects}
