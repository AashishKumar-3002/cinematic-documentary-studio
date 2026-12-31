"""Resolve a reusable cast, sets and props into independent per-shot contracts."""
from copy import deepcopy
import hashlib
import json
import re

from tools.video_characters import box, identifier


def validate(ok, message):
    if not ok:
        raise ValueError(message)


def fields(value, allowed, label):
    validate(isinstance(value, dict) and not value.keys() - set(allowed), f"Invalid {label}")
    return value


def words(value):
    validate(isinstance(value, str) and value.strip(), "Expected nonempty world text")
    return value.strip()


def entities(value):
    validate(isinstance(value, dict) and value, "Define at least one world entity")
    for name, item in value.items():
        identifier(name)
        fields(item, ("kind", "description", "state", "features"), name)
        validate(item.get("kind") in ("character", "location", "prop"), f"Invalid kind for {name}")
        words(item.get("description"))
        state = item.setdefault("state", {})
        features = item.get("features", {})
        validate(isinstance(state, dict) and isinstance(features, dict), f"Invalid state or features for {name}")
        for key, text in state.items():
            identifier(key)
            words(text)
        for feature, rule in features.items():
            identifier(feature)
            validate("--" not in name and "--" not in feature and not name.endswith("-"),
                     "Reserve double dashes for world track names")
            identifier(name + "--" + feature)
            fields(rule, ("box", "max_error", "variant_by"), feature)
            box(rule.get("box"))
            limit = rule.get("max_error", 32)
            validate(type(limit) in (int, float) and 0 <= limit <= 255, "Invalid world max_error")
            if "variant_by" in rule:
                validate(identifier(rule["variant_by"]) in state, f"Unknown state for {feature}")
    return value


def memory_key(name, item, feature, rule):
    # A wardrobe change can switch the coat reference without resetting the face.
    variant = item["state"].get(rule.get("variant_by"))
    data = [name, item["kind"], item["description"], feature, rule.get("variant_by"), variant]
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()


def validate_memory(memory):
    validate(isinstance(memory, dict), "Invalid world memory")
    for key, anchor in memory.items():
        fields(anchor, ("shot", "sha256", "layout"), "world anchor")
        identifier(anchor.get("shot"))
        for digest in (key, anchor.get("sha256")):
            validate(isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest), "Invalid anchor digest")
        layout = anchor.get("layout")
        validate(isinstance(layout, list) and len(layout) == 8*8*3 and
                 all(type(n) is int and 0 <= n <= 255 for n in layout), "Invalid world signature")


def resolve(spec, order):
    """Return independent snapshots and the next episode's state. Never mutate the plan."""
    data = fields(deepcopy(spec), ("version", "entities", "shots", "memory"), "world")
    validate(type(data.get("version")) is int and data["version"] == 1, "Use world version 1")
    cast = entities(data.get("entities"))
    overrides = fields(data.pop("shots", {}), order, "world shot IDs")
    validate_memory(data.setdefault("memory", {}))
    timeline = {}
    for shot in order:
        identifier(shot)
        cue = fields(overrides.get(shot, {}), ("present", "changes", "boxes", "match_from"), shot)
        present = cue.get("present", list(cast))
        validate(isinstance(present, list) and all(identifier(k) in cast for k in present)
                 and len(set(present)) == len(present), f"Invalid visible entities in {shot}")
        for name, changes in fields(cue.get("changes", {}), cast, "state changes").items():
            state = cast[name]["state"]
            for key, text in fields(changes, state, name + " state").items():
                state[key] = words(text)
        boxes = fields(cue.get("boxes", {}), present, "visible feature boxes")
        visible, tracks, notes = {}, {}, []
        for name in present:
            item = cast[name]
            state = item["state"]
            visible[name] = dict(state)
            detail = ", ".join(f"{k} {v}" for k, v in state.items())
            notes.append(f"{item['kind'].capitalize()} {name}, {item['description']}"
                         + (", " + detail if detail else "") + ".")
            features = item.get("features", {})
            positions = fields(boxes.get(name, {}), features, "feature boxes")
            for feature, rule in features.items():
                region = positions.get(feature, rule["box"])
                if region is None:  # Explicitly hidden or fully occluded for this shot.
                    continue
                tracks[name + "--" + feature] = dict(
                    key=memory_key(name, item, feature, rule), box=box(region),
                    max_error=rule.get("max_error", 32))
        snapshot = dict(visible=visible, notes=" ".join(notes), tracks=tracks)
        if "match_from" in cue:
            source = identifier(cue["match_from"])
            validate(source in timeline, "match_from requires an earlier shot")
            validate(set(visible) == set(timeline[source]["visible"]),
                     "Use the same visible entities when matching a previous composition")
            snapshot["match_from"] = source
        timeline[shot] = snapshot
    return timeline, data


def apply(item, snapshot):
    """Direct both the opening draft and the moving take with the same state."""
    shot = deepcopy(item)
    if "match_from" in snapshot:
        validate(not shot.keys() & {"image", "video", "clip", "continue_from", "character", "keyframe"},
                 "A matched cut supplies its own image")
        shot["match_from"] = snapshot["match_from"]
    if snapshot["notes"]:
        for key in ("prompt", "keyframe"):
            if key in shot:
                shot[key] = snapshot["notes"] + " " + words(shot[key])
    if snapshot["tracks"]:
        from tools.video_checks import validate as validate_checks
        checks = validate_checks(shot.setdefault("checks", {}))
        regions = checks.setdefault("regions", {})
        for name, rule in snapshot["tracks"].items():
            validate(name not in regions, f"World track conflicts with region {name}")
            regions[name] = {"box": rule["box"]}
    return shot


def compare(layout, reference):
    """Allow one cell of registration error after resizing a moving, tracked crop."""
    import numpy as np
    # Tiny source patches land on different pixel boundaries at different zooms.
    # Align by translation only. Never wrap the edges or tune a threshold per shot.
    padded = np.pad(layout, ((1, 1), (1, 1), (0, 0)), mode="edge")
    shifted = np.stack([padded[y:y+8, x:x+8] for y in range(3) for x in range(3)])
    delta = shifted - reference
    colours = np.abs(delta).mean(axis=(1, 2, 3))
    edges = sum(np.abs(np.diff(delta, axis=i)).mean(axis=(1, 2, 3)) for i in (1, 2)) / 2
    errors = np.maximum(colours, edges)
    best = errors.argmin()
    # Registration must never hide a whole-patch colour shift.
    tint = float(np.abs((layout - reference).mean(axis=(0, 1))).mean())
    return max(tint, float(errors[best])), max(tint, float(colours[best])), float(edges[best])


class Review:
    """Track local colour and edge layout independently for each visible feature."""
    def __init__(self, policy):
        self.rows = {}
        self.totals = {}
        self.count = 0
        self.policy = policy

    def update(self, rgb, tracks, frame):
        import numpy as np
        from PIL import Image
        self.count += 1
        for name, rule in self.policy.items():
            patch, _, _, x, y, _ = tracks.patches[name]
            h, w = patch.shape[:2]
            image = Image.fromarray(rgb[y:y+h, x:x+w].astype(np.uint8))
            layout = np.asarray(image.resize((8, 8), Image.Resampling.BOX), dtype=np.float32)
            self.totals[name] = self.totals.get(name, 0) + layout
            anchor = rule["anchor"]
            row = self.rows.setdefault(name, dict(anchor=anchor and anchor["shot"],
                limit=rule["max_error"], max_error=0., peak_frame=0))
            if anchor is None:
                continue
            reference = np.asarray(anchor["layout"], dtype=np.float32).reshape(8, 8, 3)
            error, colour, edges = compare(layout, reference)
            if error > row["max_error"]:
                row.update(max_error=round(error, 2), peak_frame=frame,
                           colour_error=round(colour, 2), edge_error=round(edges, 2))
            # A two-frame import must not evade a three-frame sustained check.
            event = "world_drift:" + name
            if rule["frames"] == 2:
                if error > row["limit"]:
                    tracks.flag(event, frame)
            else:
                tracks.sustained(event, error > row["limit"], frame)

    def report(self):
        return {name: dict(row, layout=(self.totals[name]/self.count).round().astype(int).ravel().tolist())
                for name, row in self.rows.items()}


class Ledger:
    """Only a feature's first scheduled, passing take can establish its baseline."""
    def __init__(self, shots):
        self.memory = shots.world["memory"] if shots.world else {}
        self.origins = {}
        for shot in shots.values():
            for rule in (shot.world or {}).get("tracks", {}).values():
                self.origins.setdefault(rule["key"], shot.name)

    def policy(self, shot):
        return {name: dict(rule, anchor=self.memory.get(rule["key"]), frames=shot.frames, version=1)
                for name, rule in (shot.world or {}).get("tracks", {}).items()}

    def missing(self, shot, policy):
        return {name: self.origins[rule["key"]] for name, rule in policy.items()
                if rule["anchor"] is None and self.origins[rule["key"]] != shot.name}

    def record(self, shot, policy, result):
        if result["status"] in ("accepted", "reused"):
            for name, rule in policy.items():
                self.memory.setdefault(rule["key"], dict(shot=shot.name, sha256=result["sha256"],
                                                          layout=result["world"][name]["layout"]))
