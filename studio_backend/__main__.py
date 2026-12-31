"""Local operator CLI. Run python -m studio_backend --help."""
import argparse
import json
import os
from pathlib import Path
import sys
import time

from .contracts import Bible, CreateProject, Feedback, Render, Selection, Rederive
from .service import Studio, DEFAULT_DATA


def load(path, schema):
    return schema.model_validate_json(Path(path).read_text(encoding="utf-8-sig"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path(os.environ.get("RUSHES_DATA", DEFAULT_DATA)))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("discover")
    sub.add_parser("engines")
    models = sub.add_parser("models")
    models.add_argument("--role", default="cinematic")
    serve = sub.add_parser("serve")
    serve.add_argument("--port", type=int, default=8787)
    sub.add_parser("mcp")
    work = sub.add_parser("work")
    work.add_argument("--loop", action="store_true")
    new = sub.add_parser("new")
    new.add_argument("project")
    new.add_argument("--title", required=True)
    new.add_argument("--workflow", default="custom")
    new.add_argument("--mode", choices=["assisted", "autonomous"], default="assisted")
    for name in ("project", "takes", "history", "selections", "jobs"):
        p = sub.add_parser(name)
        p.add_argument("project")
    p = sub.add_parser("context")
    p.add_argument("project")
    p.add_argument("query")
    p.add_argument("--stage", default="brief")
    for name in ("bible", "submit", "feedback", "rederive"):
        p = sub.add_parser(name)
        p.add_argument("project")
        p.add_argument("file", type=Path)
    p = sub.add_parser("import")
    p.add_argument("project")
    p.add_argument("slot")
    p.add_argument("file", type=Path)
    p = sub.add_parser("select")
    p.add_argument("project")
    p.add_argument("slot")
    p.add_argument("take")
    p.add_argument("--expected")
    p = sub.add_parser("undo")
    p.add_argument("project")
    p.add_argument("slot")
    p.add_argument("expected")
    for name in ("job", "cancel", "recover"):
        p = sub.add_parser(name)
        p.add_argument("project")
        p.add_argument("job")
        if name == "recover":
            p.add_argument("--worker-stopped", action="store_true", required=True,
                           help="Confirm all worker and engine processes are stopped")
    args = parser.parse_args(argv)
    s = Studio(args.data)
    c = args.command
    if c == "serve":
        import uvicorn
        from .api import create_app
        token = os.environ.get("RUSHES_OWNER_TOKEN", "")
        uvicorn.run(create_app(s, token, os.environ.get("RUSHES_AGENT_TOKEN")), host="127.0.0.1", port=args.port)
        return 0
    if c == "mcp":
        from .mcp_server import build_server
        build_server(s).run(transport="stdio")
        return 0
    if c == "work":
        while True:
            result = s.work_once()
            if result is not None or not args.loop:
                print(json.dumps(result, ensure_ascii=False), flush=True)
            if not args.loop:
                return 0
            if result is None:
                time.sleep(1)
    if c == "discover":
        result = s.discover()
    elif c == "engines":
        result = s.engine_status()
    elif c == "models":
        result = s.model_catalog(args.role)
    elif c == "new":
        result = s.create(CreateProject(project=args.project, title=args.title, workflow=args.workflow, mode=args.mode))
    elif c == "context":
        result = s.context(args.project, args.query, args.stage)
    elif c == "import":
        result = s.import_asset(args.project, args.slot, args.file)
    elif c == "bible":
        result = s.update_bible(args.project, load(args.file, Bible))
    elif c == "submit":
        result = s.enqueue(args.project, load(args.file, Render))
    elif c == "rederive":
        result = s.rederive(args.project, load(args.file, Rederive))
    elif c == "select":
        result = s.select(args.project, args.slot, Selection(take=args.take, expected=args.expected))
    elif c == "undo":
        result = s.store.undo(args.project, args.slot, args.expected)
    elif c == "feedback":
        result = s.feedback(args.project, load(args.file, Feedback), "owner")
    elif c == "recover":
        result = s.store.recover(args.project, args.job)
    elif c == "cancel":
        result = s.store.cancel(args.project, args.job, "owner")
    elif c == "job":
        result = s.store.job(args.project, args.job)
    else:
        fn = {"project": s.store.project, "takes": s.store.list_takes, "history": s.store.events,
              "selections": s.store.selections, "jobs": s.store.list_jobs}[c]
        result = fn(args.project)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, KeyError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
