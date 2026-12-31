"""Transactional project graph, immutable takes and durable job queue."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
from uuid import uuid4

from .contracts import Bible, CreateProject, Feedback, Render, Selection

SCHEMA = """
CREATE TABLE IF NOT EXISTS project (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, workflow TEXT NOT NULL, mode TEXT NOT NULL,
 bible TEXT NOT NULL DEFAULT '{}', revision INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS take (
 project TEXT NOT NULL REFERENCES project(id), id TEXT NOT NULL, slot TEXT NOT NULL,
 kind TEXT NOT NULL, blob TEXT NOT NULL, extension TEXT NOT NULL, recipe TEXT NOT NULL,
 inputs TEXT NOT NULL, created TEXT NOT NULL, PRIMARY KEY(project,id)
);
CREATE TABLE IF NOT EXISTS selection (
 project TEXT NOT NULL REFERENCES project(id), slot TEXT NOT NULL, take TEXT NOT NULL,
 PRIMARY KEY(project,slot), FOREIGN KEY(project,take) REFERENCES take(project,id)
);
CREATE TABLE IF NOT EXISTS job (
 id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES project(id),
 spec TEXT NOT NULL, state TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL,
 result TEXT, error TEXT
);
CREATE TABLE IF NOT EXISTS event (
 seq INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL REFERENCES project(id),
 actor TEXT NOT NULL, operation TEXT NOT NULL, detail TEXT NOT NULL, created TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS event_project ON event(project,seq);
CREATE INDEX IF NOT EXISTS job_state ON job(state,created);
CREATE INDEX IF NOT EXISTS take_slot ON take(project,slot,created);
PRAGMA user_version=1;
"""


class Conflict(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def decode(row, fields):
    result = dict(row)
    for field in fields:
        if result.get(field) is not None:
            result[field] = json.loads(result[field])
    return result


class Store:
    def __init__(self, directory: Path):
        self.directory = directory.expanduser().resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.blobs = self.directory / "blobs"
        self.blobs.mkdir(exist_ok=True)
        self.jobs = self.directory / "jobs"
        self.jobs.mkdir(exist_ok=True)
        with self.db() as db:
            if db.execute("PRAGMA user_version").fetchone()[0] not in (0, 1):
                raise RuntimeError("Unsupported database schema")
            db.executescript(SCHEMA)

    @contextmanager
    def db(self, write=False):
        con = sqlite3.connect(self.directory / "studio.sqlite3", timeout=20)
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA foreign_keys=ON")
            if write:
                con.execute("BEGIN IMMEDIATE")
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()

    @staticmethod
    def one(db, sql, *args):
        row = db.execute(sql, args).fetchone()
        if row is None:
            raise KeyError("Resource not found")
        return row

    @staticmethod
    def event(db, project, actor, operation, detail):
        db.execute("INSERT INTO event(project,actor,operation,detail,created) VALUES(?,?,?,?,?)",
                   (project, actor, operation, canonical(detail), now()))

    def create(self, value: CreateProject, actor):
        with self.db(True) as db:
            if db.execute("SELECT 1 FROM project WHERE id=?", (value.project,)).fetchone():
                raise Conflict("Project already exists")
            db.execute("INSERT INTO project(id,title,workflow,mode,created) VALUES(?,?,?,?,?)",
                       (value.project, value.title, value.workflow, value.mode, now()))
            self.event(db, value.project, actor, "project.create", value.model_dump())
        return self.project(value.project)

    def project(self, project):
        with self.db() as db:
            return decode(self.one(db, "SELECT * FROM project WHERE id=?", project), ["bible"])

    def list_projects(self, limit=30, offset=0):
        with self.db() as db:
            return [dict(r) for r in db.execute(
                "SELECT id,title,workflow,mode,revision,created FROM project ORDER BY created DESC,id LIMIT ? OFFSET ?",
                (limit, offset))]

    def update_bible(self, project, value: Bible, actor):
        payload = value.model_dump(exclude={"expected_revision"})
        with self.db(True) as db:
            row = self.one(db, "SELECT * FROM project WHERE id=?", project)
            if row["revision"] != value.expected_revision:
                raise Conflict("Bible changed; fetch current revision")
            db.execute("UPDATE project SET bible=?,revision=revision+1 WHERE id=?", (canonical(payload), project))
            self.event(db, project, actor, "bible.update",
                       {"revision": row["revision"]+1, "before": json.loads(row["bible"]), "after": payload})
        return self.project(project)

    def save_blob(self, path):
        # Hash the copied bytes, not the source before copying (which could change).
        h = hashlib.sha256()
        with tempfile.NamedTemporaryFile(dir=self.blobs, delete=False) as dst:
            temp = Path(dst.name)
            try:
                with Path(path).open("rb") as src:
                    while block := src.read(1024*1024):
                        h.update(block)
                        dst.write(block)
                dst.close()
                digest = h.hexdigest()
                target = self.blobs / digest
                if not target.exists():
                    temp.replace(target)
                elif not self.valid_blob(digest):
                    raise ValueError("Existing blob is corrupt")
            finally:
                temp.unlink(missing_ok=True)
        return digest

    def valid_blob(self, digest):
        path = self.blobs / digest
        if not path.is_file():
            return False
        with path.open("rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest() == digest

    def take_row(self, db, project, take):
        return decode(self.one(db, "SELECT * FROM take WHERE project=? AND id=?", project, take),
                      ["recipe", "inputs"])

    def take(self, project, take):
        with self.db() as db:
            row = self.take_row(db, project, take)
            return {**row, "stale": self.stale(db, project, take), "selected":
                    self.current(db, project, row["slot"]) == take}

    @staticmethod
    def current(db, project, slot):
        row = db.execute("SELECT take FROM selection WHERE project=? AND slot=?", (project, slot)).fetchone()
        return row["take"] if row else None

    def stale(self, db, project, take, memo=None):
        # Immutable takes can reference only already-existing takes: the graph is acyclic.
        # Iterative traversal avoids recursion limits on long productions.
        if memo is None:
            memo = {}
        stack = [(take, False)]
        while stack:
            key, expanded = stack.pop()
            if key in memo:
                continue
            row = self.take_row(db, project, key)
            refs = row["inputs"]
            if expanded:
                memo[key] = any(
                    (ref.get("slot") and self.current(db, project, ref["slot"]) != ref["take"])
                    or memo[ref["take"]] for ref in refs)
            else:
                stack.append((key, True))
                stack.extend((ref["take"], False) for ref in refs if ref["take"] not in memo)
        return bool(memo[take])

    def new_take(self, db, project, slot, kind, blob, extension, recipe, inputs, actor):
        self.one(db, "SELECT id FROM project WHERE id=?", project)
        for ref in inputs:
            self.take_row(db, project, ref["take"])
        identity = dict(slot=slot, kind=kind, blob=blob, extension=extension, recipe=recipe, inputs=inputs)
        take = hashlib.sha256(canonical(identity).encode()).hexdigest()
        cur = db.execute("INSERT OR IGNORE INTO take VALUES(?,?,?,?,?,?,?,?,?)",
                         (project, take, slot, kind, blob, extension, canonical(recipe), canonical(inputs), now()))
        if cur.rowcount:
            self.event(db, project, actor, "take.propose", {"take": take, "slot": slot, "kind": kind})
        return take

    def import_take(self, project, slot, path, kind, actor="owner"):
        self.project(project)
        digest = self.save_blob(path)
        with self.db(True) as db:
            take = self.new_take(db, project, slot, kind, digest, path.suffix.lower(),
                                 {"capability": "asset.import", "source_name": path.name}, [], actor)
        return self.take(project, take)

    def list_takes(self, project, limit=30, offset=0, slot=None):
        with self.db() as db:
            self.one(db, "SELECT id FROM project WHERE id=?", project)
            sql = "SELECT id,slot,kind,blob,created FROM take WHERE project=?"
            params = [project]
            if slot is not None:
                sql += " AND slot=?"
                params.append(slot)
            rows = db.execute(sql+" ORDER BY created DESC,id LIMIT ? OFFSET ?", (*params, limit, offset))
            memo = {}
            return [{**dict(r), "selected": self.current(db, project, r["slot"]) == r["id"],
                     "stale": self.stale(db, project, r["id"], memo)} for r in rows]

    def select(self, project, slot, value: Selection):
        with self.db(True) as db:
            row = self.take_row(db, project, value.take)
            if row["slot"] != slot:
                raise ValueError("Take belongs to a different slot")
            previous = self.current(db, project, slot)
            if previous != value.expected:
                raise Conflict("Selection changed; fetch current slot")
            if self.stale(db, project, value.take):
                raise Conflict("Take has stale dependencies; re-derive before selecting")
            if previous != value.take:
                db.execute("INSERT INTO selection VALUES(?,?,?) ON CONFLICT(project,slot) DO UPDATE SET take=excluded.take",
                           (project, slot, value.take))
                self.event(db, project, "owner", "selection.set",
                           {"slot": slot, "before": previous, "after": value.take})
        return self.take(project, value.take)

    def undo(self, project, slot, expected):
        with self.db(True) as db:
            if self.current(db, project, slot) != expected:
                raise Conflict("Selection changed")
            # Latest selection operation for this slot (including a previous undo).
            changes = db.execute("SELECT detail FROM event WHERE project=? AND operation IN ('selection.set','selection.undo') "
                                 "ORDER BY seq DESC", (project,))
            change = next((d for r in changes if (d := json.loads(r["detail"]))["slot"] == slot), None)
            if not change or change["after"] != expected:
                raise Conflict("No selection to undo")
            previous = change["before"]
            if previous is not None:
                if self.stale(db, project, previous):
                    raise Conflict("Previous take has stale dependencies")
                db.execute("UPDATE selection SET take=? WHERE project=? AND slot=?", (previous, project, slot))
            else:
                db.execute("DELETE FROM selection WHERE project=? AND slot=?", (project, slot))
            self.event(db, project, "owner", "selection.undo",
                       {"slot": slot, "before": expected, "after": previous})
        return {"slot": slot, "selected": previous}

    def selections(self, project, limit=30, offset=0):
        with self.db() as db:
            self.one(db, "SELECT id FROM project WHERE id=?", project)
            rows = db.execute("SELECT * FROM selection WHERE project=? ORDER BY slot LIMIT ? OFFSET ?",
                              (project, limit, offset))
            memo = {}
            return [{"slot": r["slot"], "take": r["take"], "stale": self.stale(db, project, r["take"], memo)}
                    for r in rows]

    def feedback(self, project, value: Feedback, actor):
        if actor != "owner" and value.decision == "approve":
            raise ValueError("Only the owner can approve a take")
        with self.db(True) as db:
            self.take_row(db, project, value.take)
            self.event(db, project, actor, "take.feedback", value.model_dump())
        return {"recorded": True}

    def events(self, project, after=0, limit=30):
        with self.db() as db:
            self.one(db, "SELECT id FROM project WHERE id=?", project)
            return [decode(r, ["detail"]) for r in db.execute(
                "SELECT * FROM event WHERE project=? AND seq>? ORDER BY seq LIMIT ?", (project, after, limit))]

    def enqueue(self, project, value: Render, actor, engine):
        spec = value.model_dump(mode="json")
        with self.db(True) as db:
            row = self.one(db, "SELECT * FROM project WHERE id=?", project)
            for ref in spec["inputs"]:
                parent = self.take_row(db, project, ref["take"])
                if ref["slot"] is not None and (ref["slot"] != parent["slot"] or
                                                self.current(db, project, ref["slot"]) != ref["take"]):
                    raise Conflict("Input slot changed or is not selected")
                if self.stale(db, project, ref["take"]):
                    raise Conflict("Input has stale dependencies")
            queued = db.execute("SELECT count(*) FROM job WHERE state='queued'").fetchone()[0]
            if queued >= 32:
                raise Conflict("Local queue is full; finish or cancel pending jobs (no lifetime generation quota)")
            spec["bible_revision"] = row["revision"]
            spec["executor"] = engine
            key = uuid4().hex
            db.execute("INSERT INTO job(id,project,spec,state,created,updated) VALUES(?,?,?,?,?,?)",
                       (key, project, canonical(spec), "queued", now(), now()))
            self.event(db, project, actor, "job.queue", {"job": key, "capability": value.capability, "slot": value.slot})
        return self.job(project, key)

    def job(self, project, key):
        with self.db() as db:
            return decode(self.one(db, "SELECT * FROM job WHERE project=? AND id=?", project, key), ["spec", "result"])

    def list_jobs(self, project, limit=30, offset=0):
        with self.db() as db:
            self.one(db, "SELECT id FROM project WHERE id=?", project)
            return [dict(r) for r in db.execute(
                "SELECT id,state,created,updated,error FROM job WHERE project=? ORDER BY created DESC,id LIMIT ? OFFSET ?",
                (project, limit, offset))]

    def claim(self):
        with self.db(True) as db:
            # One active job across the local store; do not race a GPU job.
            if db.execute("SELECT 1 FROM job WHERE state IN ('running','cancelling') LIMIT 1").fetchone():
                return None
            row = db.execute("SELECT * FROM job WHERE state='queued' ORDER BY created,id LIMIT 1").fetchone()
            if row is None:
                return None
            db.execute("UPDATE job SET state='running',updated=? WHERE id=?", (now(), row["id"]))
            self.event(db, row["project"], "worker", "job.start", {"job": row["id"]})
            return {**decode(row, ["spec", "result"]), "state": "running"}

    def cancel(self, project, key, actor):
        with self.db(True) as db:
            row = self.one(db, "SELECT state FROM job WHERE project=? AND id=?", project, key)
            # Running jobs may already have spawned engine children. Do not promise unsafe kill.
            if row["state"] != "queued":
                raise Conflict("Only queued jobs can be cancelled safely in this release")
            db.execute("UPDATE job SET state='cancelled',updated=? WHERE id=?", (now(), key))
            self.event(db, project, actor, "job.cancel", {"job": key})
        return self.job(project, key)

    def finish(self, job, result=None, error=None, deferred=False):
        project, key, spec = job["project"], job["id"], job["spec"]
        with self.db(True) as db:
            row = self.one(db, "SELECT state FROM job WHERE id=?", key)
            if row["state"] != "running":
                raise Conflict("Job is no longer running")
            if result:
                take = self.new_take(db, project, spec["slot"], result["kind"], result["blob"], result["extension"],
                                     {"operation": spec, "receipt": result["receipt"]}, spec["inputs"], "worker")
                data, state = {"take": take}, "succeeded"
            else:
                data, state = None, "deferred" if deferred else "failed"
            db.execute("UPDATE job SET state=?,result=?,error=?,updated=? WHERE id=?",
                       (state, canonical(data) if data else None, error, now(), key))
            self.event(db, project, "worker", "job."+state, {"job": key, "result": data, "error": error})
        return self.job(project, key)

    def recover(self, project, key):
        # Operator must verify worker/engine processes are stopped before calling.
        with self.db(True) as db:
            row = self.one(db, "SELECT state FROM job WHERE project=? AND id=?", project, key)
            if row["state"] != "running":
                raise Conflict("Only interrupted running jobs can be recovered")
            db.execute("UPDATE job SET state='failed',error=?,updated=? WHERE id=?",
                       ("Interrupted; see job logs and submit a replacement", now(), key))
            self.event(db, project, "owner", "job.recover", {"job": key})
        return self.job(project, key)
