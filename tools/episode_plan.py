"""Break a script into bounded jobs. Resolve world state before scheduling work."""

import re
from pathlib import Path

from tools import story_plan, video_world
from tools.director import check
from tools.video_batch import input_path, read
from tools.video_characters import digest, identifier
from tools.video_world import fields, words


def script(text, limit, chapter_scenes=6):
    explicit = any(s.strip().startswith("# ") for s in text.splitlines())
    chapters, lines = [], []
    chapter, scene = "Opening", None
    count = 0
    new_chapter = True

    def flush():
        nonlocal scene, count, new_chapter
        check(lines or scene is None, f"Empty scene {scene}")
        if not lines:
            return
        if new_chapter:
            new_chapter = False
            chapters.append({"title": chapter, "scenes": []})
        beats = story_plan.split_story("\n".join(lines))
        for start in range(0, len(beats), limit):
            if not explicit and len(chapters[-1]["scenes"]) == chapter_scenes:
                chapters.append({"title": f"Chapter {len(chapters) + 1}", "scenes": []})
            count += 1
            title = scene or f"Scene {count}"
            if start and scene:
                title += f" ({start // limit + 1})"
            chapters[-1]["scenes"].append(
                {
                    "id": f"scene-{count:03}",
                    "title": title,
                    "text": "\n".join(beats[start : start + limit]),
                }
            )
        lines.clear()
        scene = None

    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("# "):
            flush()
            chapter = words(line[2:])
            new_chapter = True
        elif line.startswith("## "):
            flush()
            scene = words(line[3:])
        elif line:
            lines.append(line)
        elif scene is None:
            flush()
    flush()
    return {"version": 1, "chapters": chapters}


def assets(folder, row):
    sources = {}

    def pin(name):
        path = input_path(folder, name)
        sources[str(path.resolve())] = digest(path)
        return str(path.resolve())

    for key in ("image", "narration"):
        if key in row:
            row[key] = pin(row[key])
    row["clips"] = {n: pin(name) for n, name in row["clips"].items()}
    if "narration" in row:
        lines = Path(row["narration"]).read_text(encoding="utf-8-sig").splitlines()
        check(
            len(lines) == row["beats"]
            and all(line.strip() for line in lines)
            and any(line.strip() != "-" for line in lines),
            "Give one narration line per beat",
        )
        check(row.get("audio") in (None, "auto"), "Narration includes auto audio")
    if row.get("audio") not in (None, "source", "auto"):
        row["audio"] = pin(row["audio"])
        score = read(Path(row["audio"]))
        refs = [score.get("cast")]
        for line in score.get("lines", []):
            refs.extend([line.get("recording"), line.get("cues")])
        refs.extend(track.get("file") for track in score.get("tracks", []))
        for name in filter(None, refs):
            path = input_path(Path(row["audio"]).parent, name)
            sources[str(path.resolve())] = digest(path)
    row["sources"] = sources


def compile_episode(path, opts, previous=None):
    story_plan.compile_story("Plan.", studio=opts.studio, frames=opts.frames)
    path = path.resolve()
    data = (
        read(path)
        if path.suffix.lower() == ".json"
        else script(
            path.read_text(encoding="utf-8-sig"), opts.scene_beats, opts.chapter_scenes
        )
    )
    fields(
        data,
        (
            "version",
            "series",
            "episode",
            "context",
            "chapters",
            "entities",
            "bed",
            "bed_db",
        ),
        "episode",
    )
    check(data.get("version") == 1, "Use episode version 1")
    prev = previous or {}
    series = identifier(data.get("series", prev.get("series", "local")))
    history = prev.get("history", [])
    episode = identifier(data.get("episode", f"episode-{len(history) + 1:03}"))
    check(
        series == prev.get("series", series) and episode not in history,
        "Wrong series or duplicate episode ID",
    )
    world = prev.get("world", {"version": 1, "entities": {}, "memory": {}})
    additions = data.get("entities", {})
    check(
        isinstance(additions, dict) and not additions.keys() & world["entities"].keys(),
        "Add only new entities. Use changes for recurring entities.",
    )
    cast = {**world["entities"], **additions}
    memory = world["memory"]
    origins, scenes = {}, {}
    last = None
    context = data.get("context", "")
    check(isinstance(context, str), "Invalid context")
    chapters = data.get("chapters")
    check(
        isinstance(chapters, list) and chapters, "Add a chapter with at least one scene"
    )
    for number, chapter in enumerate(chapters, 1):
        fields(chapter, ("title", "scenes"), "chapter")
        title = words(chapter.get("title"))
        check(
            isinstance(chapter.get("scenes"), list) and chapter["scenes"],
            "Empty chapter",
        )
        for item in chapter["scenes"]:
            fields(
                item,
                (
                    "id",
                    "title",
                    "text",
                    "image",
                    "clips",
                    "continue",
                    "context",
                    "audio",
                    "narration",
                    "present",
                    "changes",
                    "boxes",
                    "trim_in",
                    "trim_out",
                    "dissolve",
                ),
                "scene",
            )
            name = identifier(item.get("id"))
            check(name not in scenes, "Duplicate scene " + name)
            text = words(item.get("text"))
            beats = story_plan.split_story(text)
            clips = item.get("clips", {})
            fields(clips, [str(i + 1) for i in range(len(beats))], "clip indices")
            follow = item.get("continue", False)
            check(
                type(follow) is bool
                and sum((follow, "image" in item, "1" in clips)) <= 1,
                f"Choose one opening source for {name}",
            )
            check(not follow or last, "A continuation needs an earlier scene")
            edit = {k: item.get(k, 0) for k in ("trim_in", "trim_out", "dissolve")}
            check(
                all(type(x) is int and x >= 0 for x in edit.values())
                and (not edit["dissolve"] or last),
                "Use nonnegative frame counts, no opening dissolve",
            )
            check(
                not follow or not (edit["dissolve"] or edit["trim_in"]),
                "Keep the opening of a continuation intact",
            )
            if follow:
                # The previous master already contains the shared frame.
                edit["trim_in"] = 1
            cues = {k: item[k] for k in ("present", "changes", "boxes") if k in item}
            needs, deps = [], []
            spec = None
            if cast:
                snap, resolved = video_world.resolve(
                    {"version": 1, "entities": cast, "shots": {name: cues}}, [name]
                )
                cast = resolved["entities"]
                visible = snap[name]["visible"]
                if visible:
                    spec = {
                        "version": 1,
                        "entities": {k: cast[k] for k in visible},
                        "shots": {
                            f"shot-{i + 1:03}": {"boxes": cues.get("boxes", {})}
                            for i in range(len(beats))
                        },
                    }
                for track in snap[name]["tracks"].values():
                    key = track["key"]
                    needs.append(key)
                    if key not in memory and origins.setdefault(key, name) != name:
                        deps.append(origins[key])
            else:
                check(not cues, "Define entities before adding scene cues")
            notes = [context]
            if "context" in item:
                notes.append(words(item["context"]))
            if follow:
                deps.append(last)
                notes.append("Previous action: " + scenes[last]["last_action"])
            elif last and re.match(
                r"^(?:then|she|he|they|it|her|his|their|its)\b", text, re.IGNORECASE
            ):
                notes.append("Previous action: " + scenes[last]["last_action"])
            elif not last and prev.get("last_action"):
                notes.append("Previous episode ended with: " + prev["last_action"])
            row = dict(
                id=name,
                title=words(item.get("title", name)),
                chapter=number,
                chapter_title=title,
                text=text,
                context=" ".join(filter(None, notes)),
                last_action=beats[-1],
                beats=len(beats),
                clips=clips,
                follow=last if follow else None,
                edit=edit,
                world=spec,
                features=needs,
                dependencies=sorted(set(deps)),
                **{k: item[k] for k in ("audio", "image", "narration") if k in item},
            )
            assets(path.parent, row)
            scenes[name] = row
            last = name
    bed = None
    if "bed" in data:
        file = input_path(path.parent, data["bed"])
        db = data.get("bed_db", -18)
        check(type(db) in (int, float) and -60 <= db <= 0, "Invalid bed gain")
        bed = {"path": str(file), "sha256": digest(file), "db": db}
    generated = sum(row["beats"] - len(row["clips"]) for row in scenes.values())
    return {
        "version": 1,
        "series": series,
        "episode": episode,
        "history": [*history, episode],
        "bed": bed,
        "world": {"version": 1, "entities": cast, "memory": memory},
        "scenes": list(scenes.values()),
        "generated_shots": generated,
        "take_limit": generated * opts.max_renders,
        "last_action": scenes[last]["last_action"],
    }
