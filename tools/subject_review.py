"""Optional local actor cues. Track labels refer to image regions, never real identities."""

import math
from collections import Counter


def angle(a, b, c):
    u = math.atan2(a[1] - b[1], a[0] - b[0])
    v = math.atan2(c[1] - b[1], c[0] - b[0])
    return abs(math.degrees(math.remainder(u - v, 2 * math.pi)))


def skeleton(points, previous, flag, style, locked):
    # Ignore occluded joints. Only compare consecutive visible observations.
    limit = 95 if style == "anime" else 65
    for side in (0, 1):
        for chain in ((11, 13, 15), (23, 25, 27), (13, 11, 23), (11, 23, 25)):
            ids = [i + side for i in chain]
            if all(i in points and i in previous for i in ids):
                change = abs(angle(*(points[i] for i in ids)) - angle(*(previous[i] for i in ids)))
                flag(f"joint angle jump {ids[1]}", change, limit)
        toe = 31 + side
        if locked and all(i in points and i in previous for i in (toe, 11, 23)):
            height = math.dist(points[11], points[23])
            x, y = points[toe]
            px, py = previous[toe]
            if height > 15 and abs(y - py) < 0.02 * height and y > points[23][1]:
                flag(f"possible foot slide {toe}", abs(x - px) / height, 0.13)


def hand_geometry(points, flag):
    if len(points) != 21:
        return
    span = math.dist(points[5], points[17])
    if span < 10:
        return
    for digit, base in enumerate((1, 5, 9, 13, 17)):
        lengths = [math.dist(points[i], points[i + 1]) for i in range(base, base + 3)]
        flag(f"projected finger stretch {digit}", max(lengths) / span, 1.15)


def signature(rgb, box, cv, np):
    """Brightness-normalized texture plus chroma, no biometric lookup."""
    h, w = rgb.shape[:2]
    x, y, bw, bh = box
    roi = rgb[
        max(0, int(y * h)) : min(h, int((y + bh) * h)), max(0, int(x * w)) : min(w, int((x + bw) * w))
    ]
    if min(roi.shape[:2]) < 6:
        return None
    lab = cv.cvtColor(cv.resize(roi, (12, 12)), cv.COLOR_RGB2LAB).astype(np.float32)
    light = lab[:, :, 0]
    lab[:, :, 0] = (light - light.mean()) / max(12, float(light.std())) * 18
    return lab


def distance(a, b):
    return float(abs(a - b).mean())


def detections(result):
    for item in result.detections or []:
        box = item.location_data.relative_bounding_box
        left, right, nose = item.location_data.relative_keypoints[:3]
        yield (box.xmin, box.ymin, box.width, box.height), (nose.x - (left.x + right.x) / 2) / max(
            0.01, box.width
        )


class Subjects:
    def __init__(self, stack, style, locked, cv, np):
        try:
            from mediapipe import solutions
        except ImportError as exc:
            raise ValueError(
                "For --subjects install mediapipe==0.10.21 with bundled Solutions models."
            ) from exc
        self.face = stack.enter_context(solutions.face_detection.FaceDetection(model_selection=0))
        self.pose = stack.enter_context(
            solutions.pose.Pose(static_image_mode=True, model_complexity=1, enable_segmentation=True)
        )
        self.hands = stack.enter_context(solutions.hands.Hands(static_image_mode=True, max_num_hands=4))
        self.style, self.locked, self.cv, self.np = style, locked, cv, np
        self.gallery = []
        self.appearance = {}
        self.reset()

    def reset(self):
        self.coverage = Counter()
        self.tracks = {}
        self.previous = {}
        self.people = []

    def inspect(self, rgb, frame, flag, reference=None):
        h, w = rgb.shape[:2]
        entries = list(detections(self.face.process(rgb)))
        self.coverage["frames"] += 1
        self.coverage["face_frames"] += bool(entries)
        self.coverage["multiple_faces"] += len(entries) > 1
        taken = set()
        if reference is not None:
            refs = list(detections(self.face.process(reference)))
        for box, yaw in entries:
            x, y, bw, bh = box
            feat = signature(rgb, box, self.cv, self.np)
            if feat is None:
                continue
            center = (x + bw / 2, y + bh / 2)
            # Within shots prioritize location. Across cuts require a close appearance match.
            costs = []
            for j, key in enumerate(self.gallery):
                if j in taken:
                    continue
                d = distance(key, feat)
                last = self.tracks.get(j)
                if last and frame - last[0] <= 3:
                    shift = math.dist(last[1], center)
                    if shift < max(0.10, bw * 0.75):
                        costs.append((shift * 60 + d * 0.25, j))
                elif d < 8:
                    costs.append((d + 10, j))
            if costs:
                _, j = min(costs)
            else:
                j = len(self.gallery)
                if j >= 32:
                    self.coverage["overflow"] += 1
                    continue
                self.gallery.append(feat)
            taken.add(j)
            self.tracks[j] = (frame, center)
            flag(
                f"face texture or colour shift {j}",
                distance(feat, self.gallery[j]),
                16 if self.style == "anime" else 13,
            )
            for label, region in (
                ("hair", (x, y - 0.3 * bh, bw, 0.45 * bh)),
                ("wardrobe", (x, y + bh * 1.25, bw, bh * 0.7)),
            ):
                if region[1] >= 0 and region[1] + region[3] <= 1:
                    patch = signature(rgb, region, self.cv, self.np)
                    if patch is not None:
                        anchor = self.appearance.setdefault((j, label), patch)
                        flag(f"{label} region change {j}", distance(anchor, patch), 22)
            if reference is not None:
                if refs:
                    nearest = min(refs, key=lambda pair: math.dist(pair[0][:2], box[:2]))[0]
                    other = signature(reference, nearest, self.cv, self.np)
                    if other is not None:
                        flag("aligned face mismatch", distance(feat, other), 14)
                else:
                    self.coverage["unmatched_reference"] += 1
            flag("face at frame boundary", max(-x, -y, x + bw - 1, y + bh - 1) + 0.015, 0)
            if abs(yaw) > 0.08:
                room = 1 - x - bw if yaw > 0 else x
                flag("limited look room", 0.10 - room, 0)
            self.people.append(
                dict(
                    frame=frame,
                    track=j,
                    box=[round(n, 4) for n in box],
                    headroom=round(y, 3),
                    horizontal_offset=round(center[0] - 0.5, 3),
                    framing="close" if bh > 0.35 else "medium" if bh > 0.14 else "wide",
                )
            )
        body = self.pose.process(rgb)
        points = {}
        if body.pose_landmarks and len(entries) <= 1:
            points = {
                i: (p.x * w, p.y * h)
                for i, p in enumerate(body.pose_landmarks.landmark)
                if p.visibility >= 0.7 and 0 <= p.x <= 1 and 0 <= p.y <= 1
            }
            self.coverage["body_frames"] += bool(points)
            mask = body.segmentation_mask
            if mask is not None:
                inside, outside = mask > 0.8, mask < 0.2
                if inside.sum() > 100 and outside.sum() > 100:
                    gap = abs(rgb[inside].mean(axis=0) - rgb[outside].mean(axis=0)).mean()
                    self.coverage["low_colour_separation_frames"] += int(gap < 10)
        skeleton(points, self.previous, flag, self.style, self.locked)
        self.previous = points
        hands = self.hands.process(rgb).multi_hand_landmarks or []
        self.coverage["hand_frames"] += bool(hands)
        for hand in hands:
            hand_geometry([(p.x * w, p.y * h) for p in hand.landmark], flag)
