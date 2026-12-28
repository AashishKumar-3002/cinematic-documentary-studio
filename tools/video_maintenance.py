"""Local library management. No torch imports, installations or network requests."""
import argparse
import json
import re

from tools import video_registry as registry


def show(root):
    return dict(managed_root=str(root),
                detected=[dict(name=name, path=str(p), format=registry.kind(p))
                          for name, p in registry.catalog(root).items()])


def report_candidates(base):
    # Only superseded successful check-only reports. Preserve all trials, logs and media.
    candidates = []
    for p in base.glob("ltx-report-*"):
        if registry.linked(p) or not p.is_dir() or not re.fullmatch(r"ltx-report-[a-z0-9_]{8}",p.name):
            continue
        f = p / "report.json"
        if list(p.iterdir()) != [f] or registry.linked(f) or not f.is_file():
            continue
        try:
            data = json.loads(f.read_text(encoding="utf8"))
        except (ValueError, OSError):
            continue
        if (isinstance(data,dict) and data.get("action") == "check"
                and data.get("status") == "passed" and "trials" not in data):
            candidates.append(f)
    return sorted(candidates,key=lambda f:f.stat().st_mtime_ns,reverse=True)[1:]


def cleanup(base, apply=False):
    checks = report_candidates(base)
    result = dict(mode="applied" if apply else "preview", old_checks=[])
    for f in checks:
        if not registry.linked(f.parent) and not registry.linked(f) and list(f.parent.iterdir()) == [f]:
            if apply:
                f.unlink()
                f.parent.rmdir()
            result["old_checks"].append(str(f.parent))
    return result


def run(argv, base, root):
    parser = argparse.ArgumentParser(prog="video.py " + argv[0])
    if argv[0] == "cleanup":
        parser.add_argument("--apply",action="store_true",help="Remove superseded check-only reports")
    args = parser.parse_args(argv[1:])
    try:
        result = show(root) if argv[0] == "models" else cleanup(base, args.apply)
        print(json.dumps(result,indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 0
