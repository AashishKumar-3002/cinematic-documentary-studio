"""Collect dated RSS/Atom research leads with the Python standard library."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
import os
from pathlib import Path
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / ".cache/monitor/config.json"


def now():
    return datetime.now(timezone.utc)


def atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


@contextmanager
def locked(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        handle.seek(0)
        handle.write(b"0")
        handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            if os.name == "nt":
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "ContentStudioMonitor/1.0"})
    with urllib.request.urlopen(request, timeout=25) as response:
        data = response.read(4 * 1024 * 1024 + 1)
    if len(data) > 4 * 1024 * 1024:
        raise ValueError("Feed exceeds 4 MB")
    return data


def parse_feed(data):
    root = ET.fromstring(data)
    atom = "{http://www.w3.org/2005/Atom}"
    if root.tag == atom + "feed":
        entries = root.findall(atom + "entry")
    elif root.tag == "rss":
        entries = root.findall("./channel/item")
    else:
        raise ValueError("Expected RSS or Atom feed")
    rows = []
    for entry in entries:
        title = entry.findtext("title") or entry.findtext(atom + "title") or ""
        link = entry.findtext("link")
        if not link:
            link = next((e.get("href") for e in entry.findall(atom + "link")
                         if e.get("rel", "alternate") == "alternate"), "")
        if urllib.parse.urlsplit(link).scheme not in ("http", "https"):
            continue
        published = (entry.findtext("pubDate") or entry.findtext(atom + "published")
                     or entry.findtext(atom + "updated") or "")
        rows.append({"title": " ".join(title.split()), "url": link, "published": published})
    return rows


def publication_time(value):
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            result = parsedate_to_datetime(value)
        except (ValueError, TypeError):
            return None
    return result.replace(tzinfo=result.tzinfo or timezone.utc)


def run(config_path, fetcher=fetch, clock=now):
    config_path = Path(config_path).resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    timestamp = clock()
    if timestamp >= datetime.fromisoformat(config["expires_at"]):
        print("Monitor expired. Extend expires_at to resume.")
        return 0
    directory = config_path.parent
    with locked(directory / "run.lock"):
        state_path = directory / "state.json"
        state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {"items": {}}
        errors = []
        added = 0
        successful = 0
        for source in config["sources"]:
            try:
                rows = parse_feed(fetcher(source["url"]))
                successful += 1
            except Exception as error:
                errors.append({"source": source["name"], "error": str(error)})
                continue
            for row in rows:
                published = publication_time(row["published"])
                if published and timestamp - published > timedelta(days=config.get("max_age_days", 3)):
                    continue
                key = hashlib.sha256(row["url"].encode()).hexdigest()
                if key in state["items"]:
                    continue
                row.update(source=source["name"], first_seen=timestamp.isoformat())
                state["items"][key] = row
                added += 1
        state.update(last_run=timestamp.isoformat(), errors=errors,
                     successful_sources=successful, new_items=added)
        # A single state file is authoritative. Repeated runs can rebuild the inbox.
        atomic_write(state_path, json.dumps(state, indent=2, ensure_ascii=False) + "\n")
        lines = ["# Topic monitor inbox", "", "Last checked " + timestamp.isoformat(), "",
                 "Collected leads require source verification and assess-format-demand review.", ""]
        for error in errors:
            lines.append("Feed error - " + error["source"] + " - " + error["error"])
        for row in sorted(state["items"].values(), key=lambda item: item["first_seen"], reverse=True):
            # Plain URLs and normalized titles keep feed text out of Markdown link syntax.
            lines.extend(["", "## " + row["title"].replace("#", ""),
                          "", row["url"], "", "Source " + row["source"],
                          "Published " + (row["published"] or "unknown"),
                          "First seen " + row["first_seen"]])
        atomic_write(directory / "inbox.md", "\n".join(lines) + "\n")
    print(json.dumps({"new_items": added, "total_items": len(state["items"]),
                      "successful_sources": successful, "errors": errors,
                      "inbox": str(directory / "inbox.md")}, indent=2))
    return 0 if successful else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["init", "run", "status"])
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--hours", type=int, default=72)
    args = parser.parse_args()
    if args.command == "init":
        if args.config.exists():
            parser.error("Config already exists. Edit it to extend or change the watch.")
        if args.hours <= 0:
            parser.error("--hours must be positive")
        template = ROOT / "tools/monitor-sources.example.json"
        config = json.loads(template.read_text(encoding="utf-8"))
        config["expires_at"] = (now() + timedelta(hours=args.hours)).isoformat()
        atomic_write(args.config, json.dumps(config, indent=2) + "\n")
        print(args.config)
        return 0
    if args.command == "run":
        return run(args.config)
    config = json.loads(args.config.read_text(encoding="utf-8"))
    state_path = args.config.parent / "state.json"
    print(json.dumps({"config": config, "expired": now() >= datetime.fromisoformat(config["expires_at"]),
                      "state": json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else None},
                     indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
