"""Discover canonical material without injecting entire packs into agent context."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

MAX_PAGE = 12000
# Routing vocabulary supplements upstream descriptions; it never replaces them.
ALIASES = {
    "video-director": "plan storyboard script cinematic anime fiction camera character production",
    "cinematic-film": "render video film footage narration audio montage edit compose timeline",
    "video-shotcraft": "camera lighting composition shot footage motion review",
    "animation-style-library": "anime illustration cartoon hand drawn art character style",
    "atmospheric-scene-direction": "lighting environment mood background anime camera",
    "documentary-production-playbook": "documentary research narration quality feedback review",
    "remotion-motion-graphics": "motion graphics animation titles captions typography",
    "narration-led-editorial-graphics": "narration speech timing graphics subtitles sync",
    "threejs-scene": "3d scene camera procedural animation rig",
    "studio-self-improvement": "failure feedback quality improvement regression",
}
STOP = set("a an and for the to of with in on is it my this make want please video".split())


class Knowledge:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.data = json.loads((root / "hub/catalog.json").read_text(encoding="utf-8"))
        self._entries = {}

    def path(self, skill: str) -> Path:
        if skill not in self.data["skills"]:
            raise KeyError("Unknown skill")
        path = (self.root / self.data["skills"][skill]["path"]).resolve()
        if not path.is_relative_to(self.root / ".agents/skills") or not path.is_file():
            raise KeyError("Canonical skill is unavailable")
        return path

    def entries(self):
        # Read each canonical header only when its file changes. No embeddings,
        # network requests or token-heavy indexing of vendored source trees.
        for name, item in self.data["skills"].items():
            description, available = "", False
            try:
                path = self.path(name)
                stat = path.stat()
                signature = (stat.st_mtime_ns, stat.st_size)
                cached = self._entries.get(name)
                if cached and cached[0] == signature:
                    yield dict(cached[1])
                    continue
                with path.open(encoding="utf-8-sig") as f:
                    header = f.read(8192)
                if header.startswith("---"):
                    front = header.split("---", 2)[1]
                    match = re.search(r"^description:\s*(.*(?:\n[ \t]+[^\n]+)*)", front, re.M)
                    if match:
                        description = " ".join(match[1].split()).strip("'\"")
                available = True
            except (KeyError, OSError, UnicodeError):
                signature = None
            row = {"id": name, "description": description[:600], "type": item["type"], "available": available}
            self._entries[name] = (signature, row)
            yield dict(row)

    def resources(self, skill, query="", limit=12):
        base = self.path(skill).parent
        terms = set(re.findall(r"[a-z0-9]+", query.lower())) - STOP
        rows = []
        # Only Markdown/text references. Never enumerate source code, assets or third-party binaries.
        for path in base.rglob("*"):
            if path.suffix.lower() not in (".md", ".txt") or not path.is_file() or path.is_symlink():
                continue
            if not path.resolve().is_relative_to(base) or path.stat().st_size > 2_000_000:
                continue
            name = path.relative_to(base).as_posix()
            score = len(terms & set(re.findall(r"[a-z0-9]+", name.lower())))
            if name == "SKILL.md" or not terms or score:
                rows.append((score + (100 if name == "SKILL.md" else 0), name))
        return [name for _, name in sorted(rows, key=lambda x: (-x[0], x[1]))[:max(1, min(limit, 40))]]

    def search(self, query: str, workflow: str | None = None, stage: str | None = None,
               limit: int = 5):
        def words(s):
            return {w for w in re.findall(r"[\w]+", s.lower()) if w not in STOP}
        terms = words(query)
        if workflow is not None and workflow not in self.data["workflows"]:
            raise KeyError("Unknown workflow")
        if stage is not None and stage not in self.data["stages"]:
            raise KeyError("Unknown stage")
        if workflow and stage and stage not in self.data["workflows"][workflow]["stages"]:
            raise ValueError("Stage does not belong to workflow")
        stage_skills = self.data["stages"].get(stage, {}).get("skills", [])
        scored = []
        for row in self.entries():
            if not row["available"]:
                continue
            name = row["id"]
            name_hits = terms & words(name)
            description_hits = terms & words(row["description"] + " " + ALIASES.get(name, ""))
            if not (name_hits or description_hits or name in stage_skills):
                continue
            score = 5 * len(name_hits) + 2 * len(description_hits) + (5 if name in stage_skills else 0)
            if stage_skills and name == stage_skills[0]:
                score += 5
            scored.append((score, name, {**row, "matches": sorted(name_hits | description_hits),
                                          "stage_match": name in stage_skills}))
        return [row for _, _, row in sorted(scored, key=lambda x: (-x[0], x[1]))[:max(1, min(limit, 12))]]

    def guides(self, query: str = "", limit: int = 8):
        # Only checked-in instruction domains; no project, cache or arbitrary file access.
        index = [self.root / "AGENTS.md", self.root / "hub/START_HERE.md"]
        for directory in ("docs", "workflows"):
            index.extend((self.root / directory).glob("*.md"))
        terms = set(re.findall(r"[a-z0-9]+", query.lower())) - STOP
        rows = []
        for path in index:
            if path.is_file() and path.resolve() == path:
                key = path.relative_to(self.root).as_posix()
                score = len(terms & set(re.findall(r"[a-z0-9]+", key.lower())))
                if not terms or score:
                    rows.append((score, key))
        return [key for _, key in sorted(rows, key=lambda row: (-row[0], row[1]))[:max(1,min(limit,100))]]

    def guide_page(self, guide: str, offset: int = 0, chars: int = 8000, revision: str | None = None):
        rel = Path(guide)
        path = self.root / rel
        permitted = (guide in {"AGENTS.md", "hub/START_HERE.md"} or
                     len(rel.parts) == 2 and rel.parts[0] in {"docs", "workflows"} and rel.suffix == ".md")
        if not permitted or rel.is_absolute() or path.resolve() != path or not path.is_file():
            raise KeyError("Guide unavailable")
        return {"guide": guide, **self.page(path, offset, chars, revision)}

    def read(self, skill: str, resource: str = "SKILL.md", offset: int = 0,
             chars: int = 8000, revision: str | None = None):
        base = self.path(skill).parent
        rel = Path(resource)
        path = (base / rel).resolve()
        if rel.is_absolute() or not path.is_relative_to(base) or path.suffix.lower() not in {".md", ".txt"}:
            raise ValueError("Choose a text reference inside the canonical skill")
        if not path.is_file():
            raise KeyError("Reference is unavailable")
        return {"skill": skill, "resource": resource, **self.page(path, offset, chars, revision)}

    @staticmethod
    def page(path, offset, chars, revision):
        if path.stat().st_size > 2_000_000:
            raise ValueError("Reference too large for this interface")
        raw = path.read_bytes()
        if len(raw) > 2_000_000:
            raise ValueError("Reference too large for this interface")
        digest = hashlib.sha256(raw).hexdigest()
        if revision and revision != digest:
            raise ValueError("Reference changed; restart from offset zero")
        body = raw.decode("utf-8-sig")
        if not 0 <= offset <= len(body) or not 1 <= chars <= MAX_PAGE:
            raise ValueError("Invalid context page")
        end = min(len(body), offset + chars)
        return {"sha256": digest, "text": body[offset:end],
                "next_offset": end if end < len(body) else None, "total_chars": len(body)}

    def handoff(self, query, workflow, stage):
        row = self.data["stages"].get(stage)
        if not row:
            raise KeyError("Unknown stage")
        skills = self.search(query, workflow, stage)
        guide_query = {
            "brief": "director capabilities", "research": "research skills", "story": "director production engine",
            "development": "director local video", "screenplay": "director produce", "direction": "director local video performance",
            "visuals": "local video produce", "narration": "audio performance", "review": "produce local cut",
            "release": "production engine", "learn": "production engine",
        }.get(stage, "")
        return {"workflow": workflow, "stage": stage, "purpose": row["purpose"],
                "required_artifacts": row["artifacts"], "review": row["review"],
                "lead_skill": skills[0]["id"] if skills else None, "skills": skills,
                "guides": self.guides(guide_query, 4),
                "lead_resources": self.resources(skills[0]["id"], query, 6) if skills else [],
                "policy": ["Read selected lead skill and necessary references only.",
                           "Local execution by default; no automatic downloads or paid calls.",
                           "Review proposals against the brief and evidence before selection.",
                           "No publishing or account actions through this API."]}
