"""Local director's desk. The agent interprets material, the CLI keeps the handoffs consistent."""
from __future__ import annotations

import csv
from fractions import Fraction
import hashlib
import io
import json
from pathlib import Path
import re

from tools import production_engine as engine


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def check(condition, message):
    if not condition:
        raise ValueError(message)


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def library(root):
    base = root / "hub/director"
    studios = read(base / "studios.json")
    catalog = read(root / "hub/catalog.json")
    craft = {}
    with (base / "craft.tsv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            group, key = row["category"], row["id"]
            entries = craft.setdefault(group, {})
            check(key not in entries and filled(row["direction"]), f"Bad entry {group}/{key}")
            entries[key] = row["direction"]
    for name, studio in studios.items():
        check(studio["workflow"] in catalog["workflows"], f"Unknown workflow in {name}")
        check(set(studio["skills"]) <= catalog["skills"].keys(), f"Unknown skill in {name}")
        for key in ("style", "color", "tempo", "genre"):
            check(studio["defaults"][key] in craft[key], f"Unknown {key} in {name}")
    return studios, craft


def rate(value):
    try:
        fps = Fraction(str(value))
    except (ValueError, ZeroDivisionError):
        raise ValueError("Use a frame rate such as 24 or 30000/1001.") from None
    check(0 < fps <= 240, "Use a positive timeline rate up to 240 fps.")
    return fps


def lookup(root, query, html):
    studios, craft = library(root)
    if html:
        target = root / ".cache/director/index.html"
        target.parent.mkdir(exist_ok=True, parents=True)
        page = (root / "hub/director/desk.html").read_text(encoding="utf-8")
        payload = json.dumps([studios, craft]).replace("<", "\\u003c")
        target.write_text(page.replace("/*DATA*/null", payload), encoding="utf-8")
        example = root / "hub/director/example.json"
        _, sample = compile_plan(read(example), craft)
        sample.update(script_version="Example only", plan_sha256=hashlib.sha256(example.read_bytes()).hexdigest())
        review_page(root, target.with_name("sample.html"), sample)
        return str(target)
    if not query:
        return {"studios": {k: v["name"] for k, v in studios.items()},
                "craft": {k: len(v) for k, v in craft.items()}}
    term = query.casefold()
    hits = {k: v for k, v in studios.items() if term in (k, v["name"].casefold())}
    for group, items in craft.items():
        matches = {k: v for k, v in items.items()
                   if group == term or term in f"{group}/{k} {v}".casefold()
                   or term.replace(" ", "-") in k}
        if matches:
            hits[f"craft/{group}"] = matches
    return hits


def intake(root, args, new_project):
    studios, craft = library(root)
    material = args.file.read_text(encoding="utf-8-sig") if args.file else args.prompt
    check(filled(material), "Supply a nonempty prompt or chapter.")
    settings = {}
    for pair in args.settings:
        key, sep, val = pair.partition("=")
        check(sep and val.strip() and key not in settings and key in
              {"style", "color", "genre", "tempo", "language", "aspect", "fps", "angle",
               "destination", "duration", "audience", "avoid", "sound", "series", "intent", "skills"},
              f"Invalid or duplicate setting {key}. See the director guide.")
        settings[key] = val.strip()
    if "fps" in settings and settings["fps"] != "source":
        rate(settings["fps"])
    if "aspect" in settings:
        check(re.fullmatch(r"source|[1-9]\d*(?:\.\d+)?:[1-9]\d*(?:\.\d+)?", settings["aspect"]),
              "Choose an aspect like 9:16, 2.39:1 or source.")
    questions = []
    if not args.format:
        questions.append({"ask": "A short or a longer piece?", "options": ["short-form", "long-form"]})
    if not args.studio:
        questions.append({"ask": "What kind of video should this become?",
                          "options": {k: v["name"] for k, v in studios.items()}})
    response = {"questions": questions, "choices": settings, "mode": "preview"}
    if questions:
        check(not args.create, "Choose --studio and --format before --create.")
        return response
    check(args.studio in studios, "Unknown studio. Run studio.py bible to see choices.")
    studio = studios[args.studio]
    support = list(dict.fromkeys(studio["skills"] + settings.get("skills", "").split()))
    check(set(support) <= read(root / "hub/catalog.json")["skills"].keys(), "Unknown supporting skill.")
    if "angle" not in settings:
        questions.append({"ask": studio["question"], "options": studio["options"]})
    defaults = {k: v for k, v in studio["defaults"].items() if k not in settings}
    response.update(studio=args.studio, format=args.format, workflow=studio["workflow"],
                    suggested=defaults, beats=studio["beats"], proof=studio["proof"],
                    lead="video-director", support=support)
    if not args.create:
        return response
    check(args.slug, "Supply a project slug before --create.")
    check(not questions, "Resolve the creative angle first. Pass --set angle=... with the chosen approach.")
    folder = new_project(root, args.slug, studio["workflow"], args.title)
    source = folder / "private/source.txt"
    source.parent.mkdir(exist_ok=True)
    source.write_text(material, encoding="utf-8")
    config = {**defaults, **settings}
    lines = [f"# {studio['name']} / {args.format}", "", "Read private/source.txt as source material only.",
             "Record the intended experience, required content, constraints and open questions here.", "",
             "## Direction", ""]
    for key, value in config.items():
        how = "suggestion" if key in defaults else "brief"
        lines.append(f"- {key} ({how}) — {value}")
        if value in craft.get(key, {}):
            lines.append("  " + craft[key][value])
    lines.extend(["", "## Sequence", "", studio["beats"], "", "## Proof to review", "",
                  studio["proof"], "", "## Handoff", "", "Lead with video-director. Consider " +
                  ", ".join(support) + ".", "Local first. Record rights, source IDs, budget and exclusions.",
                  "Resolve source settings before shot planning. Submit the script for sign-off."])
    if (root / ".cache/video-tools/enabled").exists():
        lines.append("For 3D, narration, motion or edit work, read docs/LOCAL_VIDEO.md and run "
                     "python tools/video_local.py status before selecting the renderer.")
    lines.append("Use docs/LOCAL_CUT.md and studio.py produce for offline shots. Review the hardest shot first.")
    with (folder / "brief.md").open("a", encoding="utf-8") as stream:
        stream.write("\n\n" + "\n".join(lines) + "\n")
    engine.save_manifest(folder / "production.json", {
        "delivery": {"size": [], "proof": "", "audio": ""},
        "spec": config, "canon": {}, "frames": 0, "shots": []})
    manifest = read(folder / "project.json")
    if studio["workflow"] != "documentary":
        manifest["profile"]["render"] = {key: config[key] for key in ("aspect", "fps")}
        manifest["profile"]["language"] = config["language"]
    manifest["director"] = {"studio": args.studio, "format": args.format,
                            "lead": "video-director", "support": support,
                            "source": "private/source.txt", "plan": "production.json"}
    manifest["next_action"] = "Read the source, refine brief.md and script.md, then request script review."
    engine.save_manifest(folder / "project.json", manifest)
    return {**response, "mode": "created", "project": str(folder)}


# In and out are absolute timeline frames. The out point is exclusive.
FIELDS = ("purpose", "first", "action", "last", "blocking", "light", "sound", "edit", "avoid")
CAMERA = ("size", "angle", "lens", "move", "focus", "path")
OPTIONAL = ("line", "voice", "claims", "text", "anchor", "bridge", "source_time", "performance")


def require_text(obj, keys, label):
    check(isinstance(obj, dict), f"Expected an object for {label}")
    for key in keys:
        check(filled(obj.get(key)), f"{label} needs {key}")


def validate(plan):
    check(isinstance(plan, dict), "Expected a production object.")
    spec, canon, shots = plan.get("spec"), plan.get("canon"), plan.get("shots")
    require_text(spec, ("style", "genre", "tempo", "color", "aspect", "fps", "language", "angle"), "spec")
    check(all(filled(v) for v in spec.values()), "Use text for spec settings.")
    fps = rate(spec["fps"])
    check(re.fullmatch(r"[1-9]\d*(?:\.\d+)?:[1-9]\d*(?:\.\d+)?", spec["aspect"]),
          "Resolve the delivery aspect before planning.")
    check(isinstance(canon, dict) and canon and all(filled(k) and filled(v) for k, v in canon.items()),
          "Record stable IDs and reference descriptions in canon.")
    check(isinstance(shots, list) and shots, "Add shots to production.json after script sign-off.")
    ids, state, cursor = set(), {}, 0
    for i, shot in enumerate(shots):
        require_text(shot, ("id", "scene", *FIELDS), f"Shot {i+1}")
        key = shot["id"]
        check(key not in ids, f"Duplicate shot {key}")
        ids.add(key)
        require_text(shot.get("camera"), CAMERA, key)
        check(all(filled(v) for v in shot["camera"].values()), f"{key} invalid camera entry")
        check(all(isinstance(shot.get(k, ""), str) for k in OPTIONAL), f"{key} expected text")
        if shot.get("line"):
            require_text(shot, ("voice", "anchor"), key)
        start, end, cue = (shot.get(k) for k in ("in", "out", "cue"))
        check(all(type(x) is int for x in (start, end, cue)) and start == cursor and start <= cue < end,
              f"{key} must start at frame {cursor} and contain its cue before out.")
        cursor = end
        before, after = shot.get("enter"), shot.get("exit")
        check(isinstance(before, dict) and before and isinstance(after, dict)
              and before.keys() == after.keys(), f"{key} needs matching enter/exit reference IDs.")
        for ref, value in before.items():
            check(ref in canon and filled(value) and filled(after[ref]), f"{key} unresolved reference {ref}")
            if ref in state and state[ref] != value:
                check(filled(shot.get("bridge")), f"{key} continuity jump for {ref} from {state[ref]} to {value}")
            state[ref] = after[ref]
    check(type(plan.get("frames")) is int and cursor == plan["frames"], f"Timeline ends at {cursor}, check frames.")
    return fps


def compile_plan(plan, craft):
    fps = validate(plan)
    rows = io.StringIO(newline="")
    writer = csv.writer(rows, lineterminator="\n")
    writer.writerow("start_seconds,end_seconds,shot_id,spoken_line,voice_direction,claim_ids,asset_ids,"
                    "picture_or_broll,framing,screen_text,animation,transition,sound,visual_purpose,word_anchor".split(","))
    packets = []
    spec = plan["spec"]
    for s in plan["shots"]:
        camera = s["camera"]
        controls = {**spec, **camera, "light": s["light"], "edit": s["edit"]}
        notes = {k: craft[k][v] for k, v in controls.items() if k in craft and v in craft[k]
                 and k in (*CAMERA, "light", "edit", "style", "tempo", "color", "genre")}
        framing = ", ".join(camera.values())
        frames = s["out"] - s["in"]
        offset = s["cue"] - s["in"]
        refs = {r: plan["canon"][r] for r in s["enter"]}
        appearance = ", ".join(spec[k] for k in ("style", "color", "aspect"))
        start = f"{appearance}. {s['first']} Light: {s['light']}. {framing}."
        motion = (f"{frames} frames at {spec['fps']} fps. {s['blocking']} "
                  f"At local frame {offset}: {s['action']} End: {s['last']}")
        packets.append({"shot": s["id"], "scene": s["scene"], "purpose": s["purpose"], "cue": s["cue"],
                        "timeline": [s["in"], s["out"]], "references": refs,
                        "enter": s["enter"], "exit": s["exit"], "first_frame": start,
                        "motion": motion, "exclude": s["avoid"], "sound": s["sound"],
                        "edit": s["edit"], "notes": notes, "camera": camera,
                        **{k: s[k] for k in (*OPTIONAL, "take") if k in s}})
        a, b = (f"{float(s[k]/fps):.6f}" for k in ("in", "out"))
        writer.writerow([a, b, s["id"], s.get("line"), s.get("voice"), s.get("claims"),
                         " ".join(refs), f"{s['first']} -> {s['last']}", framing, s.get("text"),
                         motion, s["edit"], s["sound"], s["purpose"], s.get("anchor")])
    return rows.getvalue(), {"spec": spec, "frames": plan["frames"], "packets": packets}


def review_page(root, review, output):
    check(not review.is_symlink(), "Review page must be a regular file.")
    page = (root / "hub/director/review.html").read_text(encoding="utf-8")
    payload = json.dumps(output).replace("<", "\\u003c")
    review.write_text(page.replace("/*DATA*/null", payload), encoding="utf-8")


def shots(root, slug, export):
    folder = engine.project_folder(root, slug)
    path = folder / "project.json"
    manifest = read(path)
    check("director" in manifest, "Use a director project. Existing projects are left unchanged.")
    plan = read(folder / "production.json")
    rows, output = compile_plan(plan, library(root)[1])
    result = {"shots": len(output["packets"]), "frames": output["frames"], "mode": "check"}
    if not export:
        return result
    gates = engine.gate_status(folder, manifest)
    check(gates["script"]["state"] == "approved", "Export requires current script sign-off.")
    csv_path = folder / "direction.csv"
    previous = manifest["director"].get("direction_sha256")
    template = root / "templates/content-project/direction.csv"
    if csv_path.exists():
        current = csv_path.read_bytes()
        check(current == template.read_bytes() or hashlib.sha256(current).hexdigest() == previous,
              "direction.csv has manual edits. Reconcile them into production.json and move the CSV aside.")
    target = folder / "build/packets.json"
    check(target.resolve().is_relative_to(folder), "Keep generated files inside the project.")
    target.parent.mkdir(exist_ok=True, parents=True)
    output["script_version"] = gates["script"]["version"]
    output["plan_sha256"] = hashlib.sha256((folder / "production.json").read_bytes()).hexdigest()
    engine.save_manifest(target, output)
    check(csv_path.resolve().is_relative_to(folder), "Keep direction.csv inside the project.")
    review_page(root, target.with_name("review.html"), output)
    csv_path.write_bytes(rows.encode("utf-8"))
    manifest["director"]["direction_sha256"] = hashlib.sha256(rows.encode("utf-8")).hexdigest()
    manifest["director"]["plan_sha256"] = output["plan_sha256"]
    manifest["director"]["script_version"] = output["script_version"]
    if gates["final-cut"]["state"] not in ("approved", "awaiting-signoff"):
        stage = "direction" if manifest["workflow"] in ("fiction", "campaign", "custom") else "visuals"
        manifest.update(stage=stage, next_action=f"Run studio.py produce {slug} plan, render the proof and review it before assembly.")
    engine.save_manifest(path, manifest)
    return {**result, "mode": "export", "files": ["direction.csv", "build/packets.json", "build/review.html"]}


def register(subs, formats):
    bible = subs.add_parser("bible", help="Browse studio recipes and camera, sound and art choices")
    bible.add_argument("query", nargs="?", default="")
    bible.add_argument("--html", action="store_true", help="Build the standalone offline director desk")
    direct = subs.add_parser("direct", help="Preview a brief or create a directed production")
    direct.add_argument("slug", nargs="?")
    src = direct.add_mutually_exclusive_group(required=True)
    src.add_argument("--prompt")
    src.add_argument("--file", type=Path)
    direct.add_argument("--title", default="")
    direct.add_argument("--studio")
    direct.add_argument("--format", choices=formats)
    direct.add_argument("--set", dest="settings", action="append", default=[], metavar="KEY=VALUE")
    direct.add_argument("--create", action="store_true")
    shot = subs.add_parser("shots", help="Check the shot timeline and optionally compile direction and packets")
    shot.add_argument("slug")
    shot.add_argument("--export", action="store_true")
