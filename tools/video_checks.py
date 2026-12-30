"""Review policy for a single take. Coordinates refer to the uncropped reference."""
from tools.video_characters import box, identifier


def fraction(value):
    if type(value) not in (int, float) or not 0 <= value <= 1:
        raise ValueError("Use a fraction from 0 to 1")
    return value


def validate(checks, count=None):
    if not isinstance(checks, dict) or set(checks) - {"regions", "pose", "faces"}:
        raise ValueError("Invalid shot checks")
    if "faces" in checks:
        from tools import face_sources
        face_sources.validate(checks["faces"])
    regions = checks.get("regions", {})
    if not isinstance(regions, dict) or len(regions) > 16:
        raise ValueError("Use up to 16 named regions")
    for name, spec in regions.items():
        identifier(name)
        if not isinstance(spec, dict) or set(spec) - {"box", "travel"}:
            raise ValueError(f"Invalid region {name}")
        box(spec.get("box"))
        if "travel" in spec:
            fraction(spec["travel"])
    pairs = checks.get("pose", [])
    if not isinstance(pairs, list):
        raise ValueError("Use an array of relative pose constraints")
    seen = set()
    for pair in pairs:
        if not isinstance(pair, dict) or set(pair) - {"coupled", "path"} != {"part", "anchor", "limit"}:
            raise ValueError("Pose needs part, anchor and limit")
        if type(pair.get("coupled", False)) is not bool:
            raise ValueError("coupled must be a boolean")
        a, b = identifier(pair["part"]), identifier(pair["anchor"])
        if a not in regions or b not in regions or a == b or frozenset((a, b)) in seen:
            raise ValueError("Use a unique pair of distinct named regions")
        fraction(pair["limit"])
        if "path" in pair:
            from tools.character_motion import validate_keys
            keys = pair["path"]
            validate_keys(keys, count if count is not None else 2**31, 2, "pose path")
            if (len(keys) < 2 or keys[0] != [0,0,0] or (count is not None and keys[-1][0] != count-1)
                    or any(abs(v) > 2 for k in keys for v in k[1:])):
                raise ValueError("Cover the entire shot from [0,0,0] with relative pose displacements")
        seen.add(frozenset((a, b)))
    return checks


class Tracks:
    """Follow the original patches independently. Keep only aggregate evidence."""
    def __init__(self, checks, initial, flag, fps=24):
        self.flag = flag
        self.hold_frames = max(4, round(float(fps) / 3))
        self.opening = {}
        self.runs = {}
        self.pairs = checks.get("pose", [])
        self.pose = {}
        self.patches = {}
        self.report = {}
        for name, spec in checks.get("regions", {}).items():
            left, top, right, bottom = spec["box"]
            x, y = round(96*left), round(54*top)
            template = initial[y:round(54*bottom), x:round(96*right)]
            self.patches[name] = (template, x, y, x, y, spec.get("travel"))
            self.report[name] = dict(box=spec["box"], max_travel=0., max_error=0.)

    def sustained(self, event, failed, i):
        self.runs[event] = self.runs.get(event, 0) + 1 if failed else 0
        if self.runs[event] >= 3:
            self.flag(event, i)

    def check_coupled(self, pair, row, rgb, i):
        # Sample fixed screen positions in decoded frames. A reference PNG can
        # differ from frame zero after encoding, even for a perfectly static patch.
        import numpy as np
        part, anchor = pair["part"], pair["anchor"]
        changes = []
        for name in (part, anchor):
            patch, x, y, *_ = self.patches[name]
            h, w = patch.shape[:2]
            current = rgb[y:y+h, x:x+w]
            if name not in self.opening:
                self.opening[name] = current.astype(np.float32)
            changes.append(float(np.abs(current - self.opening[name]).mean()))
        # Opt-in for freely moving limbs. Exclude planted hands, intentional
        # holds of the whole figure, short transients and codec noise.
        event = "stuck_region:" + part + ":" + anchor
        stuck = changes[0] <= 1.0 and changes[1] >= 8.0
        self.runs[event] = self.runs.get(event, 0) + 1 if stuck else 0
        row["longest_stuck_run"] = max(row.get("longest_stuck_run", 0), self.runs[event])
        if self.runs[event] >= self.hold_frames:
            self.flag(event, i)

    def update(self, rgb, i, track):
        for name, (patch, x0, y0, x, y, limit) in self.patches.items():
            error, x, y = track(patch, rgb, x, y, 3)
            self.patches[name] = patch, x0, y0, x, y, limit
            travel = max(abs(x-x0)/96, abs(y-y0)/54)
            row = self.report[name]
            row["max_travel"] = max(row["max_travel"], round(travel, 4))
            row["max_error"] = max(row["max_error"], round(error, 2))
            self.sustained("region_travel:" + name, limit is not None and travel > limit, i)
            self.sustained("region_drift:" + name, error > 42, i)

        # Subtract the anchor's translation. A pan or whole-body shift should
        # not look like a limb moving independently of the body.
        for pair in self.pairs:
            part, anchor = pair["part"], pair["anchor"]
            key = part + ":" + anchor
            _, x0, y0, x, y, _ = self.patches[part]
            _, u0, v0, u, v, _ = self.patches[anchor]
            dx, dy = ((x-x0) - (u-u0))/96, ((y-y0) - (v-v0))/54
            change = max(abs(dx), abs(dy))
            row = self.pose.setdefault(key, dict(limit=pair["limit"], max_change=0., peak_frame=0))
            if round(change, 4) > row["max_change"]:
                row.update(max_change=round(change, 4), peak_frame=i)
            if "path" in pair:
                from tools.character_motion import sample
                tx, ty = sample(pair["path"], i)
                error = max(abs(tx-dx), abs(ty-dy))
                if round(error, 4) > row.get("max_path_error", -1):
                    row.update(max_path_error=round(error, 4), path_peak_frame=i,
                               expected=[round(tx,4), round(ty,4)], measured=[round(dx,4), round(dy,4)])
                self.sustained("pose_path:" + key, error > pair["limit"], i)
            else:
                self.sustained("pose_change:" + key, change > pair["limit"], i)
            if pair.get("coupled"):
                self.check_coupled(pair, row, rgb, i)


def score(review):
    """Rank eligible takes by visible deviations. A score cannot override a veto."""
    if not review["passed"]:
        return None
    errors = [review.get("max_subject_error") or 0]
    errors.extend(r["max_error"] for r in review.get("regions", {}).values())
    errors.extend(r["max_error"] for r in review.get("world", {}).values())
    errors.extend(review.get("continuity", {}).get("max_error", {}).values())
    anchors = [review[k]["mean_rgb_error"] for k in ("conditioning", "end_conditioning")
               if k in review]
    pose = max((row.get("max_path_error", row["max_change"]) for row in review.get("pose", {}).values()), default=0)
    penalties = dict(
        reference=min(25., max(anchors, default=0)*.65),
        appearance=min(25., max(errors)*.5),
        palette=min(15., review.get("max_colour_error", 0)/3),
        pose=min(15., pose*100),
        vision={"revise": 20., "uncertain": 5.}.get(review.get("vision", {}).get("verdict"), 0.))
    faces = review.get("face_review",{}).get("faces",[])
    if faces:
        penalties["face"] = max(10*item["lost"]/max(1,item["lost"]+item["tracked"]) for item in faces)
    return dict(total=round(100 - sum(penalties.values()), 3),
                penalties={key: round(value, 3) for key, value in penalties.items()})


def continuity_policy(spec, checks):
    if not isinstance(spec, dict) or set(spec) - {"group", "regions", "max_error"}:
        raise ValueError("Invalid continuity settings")
    group = identifier(spec.get("group"))
    regions = spec.get("regions")
    if (not isinstance(regions, list) or not regions or
            any(identifier(name) not in checks.get("regions", {}) for name in regions)
            or len(set(regions)) != len(regions)):
        raise ValueError("Continuity requires distinct tracked regions in this shot")
    limit = spec.get("max_error", 32)
    if type(limit) not in (int, float) or not 0 <= limit <= 255:
        raise ValueError("Use a continuity max_error between 0 and 255")
    return dict(group=group, regions=sorted(regions), max_error=limit)


class Appearance:
    """Compare aligned colour layouts against one fixed approved take per group."""
    def __init__(self, policy):
        self.policy = policy
        self.anchor = policy["anchor"]
        self.sums = {}
        self.count = 0
        self.errors = {}

    def update(self, rgb, tracks, i):
        import numpy as np
        from PIL import Image
        self.count += 1
        for name in self.policy["regions"]:
            patch, _, _, x, y, _ = tracks.patches[name]
            h, w = patch.shape[:2]
            image = Image.fromarray(rgb[y:y+h, x:x+w].astype(np.uint8))
            layout = np.asarray(image.resize((4, 4), Image.Resampling.BOX), dtype=np.float32)
            self.sums[name] = self.sums.get(name, 0) + layout
            if self.anchor:
                error = float(np.abs(layout - self.anchor["signature"][name]).mean())
                self.errors[name] = max(self.errors.get(name, 0), round(error, 2))
                tracks.sustained("continuity_drift:" + name, error > self.policy["max_error"], i)

    def report(self):
        return dict(group=self.policy["group"], anchor=self.anchor and self.anchor["shot"],
                    max_error=self.errors, limit=self.policy["max_error"],
                    signature={name: (total/self.count).round(1).tolist()
                               for name, total in self.sums.items()})


def rejection_rank(review):
    """Lower is better for human triage only. Never yields a passing score."""
    events = review["events"]
    if review["passed"] or not events:
        raise ValueError("Expected a rejected take")
    severe = {"low_motion", "frozen_run", "low_contrast", "first_frame_mismatch",
              "end_frame_mismatch", "vision_revise", "vision_uncertain", "anchor_mode_mismatch"}
    frames = max(1, review.get("frames", 1))
    affected = sum(row.get("count", 1) for row in events.values())
    pose = max((p.get("max_path_error", p["max_change"]) for p in review.get("pose", {}).values()), default=0)
    return [len(severe.intersection(events)), len(events), round(affected/frames, 4), pose,
            review.get("max_colour_error", 0)]
