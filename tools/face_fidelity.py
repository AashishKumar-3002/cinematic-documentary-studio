"""Shot-local native crop tracking, conservative restoration and encoded evidence.

The opening patch is immutable. No face swap, recognition database or generated skin.
"""

import numpy as np
from PIL import Image, ImageOps

from tools import face_sources, video_reference

LANCZOS = Image.Resampling.LANCZOS


def mapped(rect, source, target):
    return tuple(round(x * target[i % 2] / source[i % 2]) for i, x in enumerate(rect))


def plane(image):
    return np.asarray(image.convert("L"))


def event(events, key, frame):
    row = events.setdefault(key, {"first_frame": frame, "count": 0})
    row["count"] += 1


def canonical(image):
    # Bound metric work even for very large portrait crops.
    return plane(image.resize((64, 64), LANCZOS)).astype(np.float32)


def agreement(a, b):
    a, b = a - a.mean(), b - b.mean()
    return float(np.mean(a * b) / max(1.0, float(a.std() * b.std())))


def feature_loss(original, live):
    """Local contrast loss, insensitive to uniform exposure offsets. Not landmarks."""
    import cv2

    losses = []
    for a, b in [
        # A sharp eye must not conceal detail loss on the other side.
        (original[12:34, 9:32], live[12:34, 9:32]),
        (original[12:34, 32:55], live[12:34, 32:55]),
        (original[36:54, 14:50], live[36:54, 14:50]),
    ]:

        def energy(x):
            return float(np.abs(x - cv2.GaussianBlur(x, (0, 0), 2)).mean())

        before = energy(a)
        losses.append(1 - energy(b) / before if before >= 2 else 0.0)
    return max(0.0, *losses)


class Track:
    """Search a small native window against the opening face. Never chase a replacement after loss."""

    def __init__(self, original, size, rect, label, report, minimum, style):
        self.label, self.size, self.style = label, size, style
        self.rect = tuple(rect)
        l, t, r, b = rect
        self.length = min(r - l, b - t)
        self.opening_crop = ImageOps.fit(original, size, LANCZOS).crop(rect)
        self.template = plane(self.opening_crop)
        # Extract only the original crop. Never allocate a supersampled full canvas.
        k = min(original.width / size[0], original.height / size[1])
        dx, dy = (original.width - size[0] * k) / 2, (original.height - size[1] * k) / 2
        self.art = (
            original.crop((l * k + dx, t * k + dy, r * k + dx, b * k + dy))
            if k >= 1.4
            else None
        )
        self.opening = canonical(Image.fromarray(self.template))
        self.record = {
            "label": label,
            "opening": rect,
            "pixels": self.length,
            "minimum": minimum,
            "tracked": 0,
            "lost": 0,
            "peak_loss": 0.0,
            "worst_frame": 0,
            "restored": 0,
            "high_resolution_art": self.art is not None,
        }
        report.append(self.record)
        self.runs = {}
        self.previous = None
        self.gaps = 0

    def locate(self, gray):
        import cv2

        l, t, r, b = self.rect
        w, h = self.size
        pad = max(6, min(64, round(0.35 * max(r - l, b - t))))
        x, y = max(0, l - pad), max(0, t - pad)
        window = gray[y : min(h, b + pad), x : min(w, r + pad)]
        best = (-1.0, self.rect)
        if self.template.std() < 4 or self.gaps >= 4:
            return best
        for scale in (1.0, 0.93, 1.07, 0.84, 1.17):
            a, d = [round(n * scale) for n in self.template.shape[::-1]]
            if a > window.shape[1] or d > window.shape[0]:
                continue
            kernel = cv2.resize(self.template, (a, d), interpolation=cv2.INTER_LINEAR)
            _, value, _, (u, v) = cv2.minMaxLoc(
                cv2.matchTemplate(window, kernel, cv2.TM_CCOEFF_NORMED)
            )
            if value > best[0]:
                best = value, (x + u, y + v, x + u + a, y + v + d)
        return best

    def observe(self, gray, image, frame, events):
        confidence, rect = self.locate(gray)
        if confidence < 0.54:
            self.gaps += 1
            self.record["lost"] += 1
            self.previous = None
            self.runs.clear()
            if self.gaps >= 3:
                event(events, "face_untracked:" + self.label, frame)
            return None
        self.gaps = 0
        self.rect = rect
        self.record["tracked"] += 1
        crop = image.crop(rect)
        current = canonical(crop)
        loss = feature_loss(self.opening, current)
        # Allow short blinks. Do not use one bad frame to approve/reject an identity.
        for reason, bad, limit in (
            ("face_feature_loss", loss > 0.58, 5),
            ("face_drift", confidence < 0.67, 4),
        ):
            self.runs[reason] = self.runs.get(reason, 0) + 1 if bad else 0
            if self.runs[reason] >= limit:
                event(events, reason + ":" + self.label, frame)
        if loss > self.record["peak_loss"]:
            self.record.update(peak_loss=round(loss, 4), worst_frame=frame)
        return confidence, loss, crop

    def regional(self, source, result, engine, ordinal):
        """Neural SR on the current frame only. Use context, then feather inside the ROI."""
        from PIL import ImageDraw, ImageFilter

        from tools.fidelity_review import protect

        l, t, r, b = self.rect
        halo = engine.halo
        roi = (
            max(0, l - halo),
            max(0, t - halo),
            min(source.width, r + halo),
            min(source.height, b + halo),
        )
        # Tiling in the network bounds GPU memory, even when faces fill the frame.
        patch = engine(source.crop(roi)).crop(
            tuple((v - roi[i % 2]) * 4 for i, v in enumerate(self.rect))
        )
        dest = mapped(self.rect, self.size, result.size)
        base = result.crop(dest)
        strength = 0.78 if self.style == "anime" else 0.62
        # Protect the toe and shoulder of the luma range before evaluating each proposal.
        # PIL blend truncation alone can turn many near-black hair pixels into clipped black.
        rgb = np.asarray(base, dtype=np.float32)
        luma = plane(base).astype(np.float32)
        rolloff = np.clip(np.minimum(luma, 255 - luma) / 22, 0, 1)
        delta = (np.asarray(patch.resize(base.size, LANCZOS)) - rgb) * rolloff[
            :, :, None
        ]
        for factor in (strength, strength / 2, strength / 4):
            proposal = Image.fromarray(np.rint(rgb + factor * delta).astype(np.uint8))
            safe = protect(base, proposal, {}, ordinal)
            if safe is not base:
                if factor != strength or safe is not proposal:
                    self.record["reduced"] = self.record.get("reduced", 0) + 1
                break
        else:
            self.record.setdefault("first_revert", ordinal)
            self.record["reverted"] = self.record.get("reverted", 0) + 1
            return
        mask = Image.new("L", base.size)
        ImageDraw.Draw(mask).ellipse((0, 0, base.width - 1, base.height - 1), 255)
        mask = mask.filter(ImageFilter.GaussianBlur(max(1, min(base.size) * 0.07)))
        result.paste(safe, dest, mask)
        self.record["neural_frames"] = self.record.get("neural_frames", 0) + 1

    def restore(self, observation, result):
        """Only transfer a bounded luminance residual where the live signal agrees."""
        import cv2

        confidence, loss, crop = observation
        l, t, r, b = mapped(self.rect, self.size, result.size)
        if (
            self.art is None
            or confidence < 0.76
            or loss > 0.55
            or r - l < 16
            or b - t < 16
        ):
            self.previous = None
            return
        # Limit scratch memory, independent of delivery canvas and accelerator.
        k = min(1.0, 384 / max(r - l, b - t))
        dims = (round((r - l) * k), round((b - t) * k))
        live = plane(crop.resize(dims, LANCZOS)).astype(np.float32)
        original = result.crop((l, t, r, b))
        output = plane(original.resize(dims, LANCZOS)).astype(np.float32)

        def band(a):
            return a - cv2.GaussianBlur(a, (0, 0), 1.4)

        detail = band(output)
        ref = plane(self.art.resize(dims, LANCZOS)).astype(np.float32)
        # Estimate expected low-resolution appearance using the same sampling as the input.
        low = plane(self.art.resize(crop.size, LANCZOS).resize(dims, LANCZOS)).astype(
            np.float32
        )
        diff = live - low
        disagreement = cv2.dilate(
            np.abs(diff - np.median(diff)), np.ones((3, 3), np.uint8)
        )
        mask = np.clip(1 - disagreement / 18, 0, 1) ** 2
        residual = (
            mask
            * np.clip(band(ref) - detail, -16, 16)
            * (0.6 if self.style == "anime" else 0.38)
        )
        # Smooth only the *correction*, in tracked coordinates. Do not copy features through motion.
        if self.previous is not None:
            old, prior = self.previous
            diff = np.abs(live - cv2.resize(old, dims))
            trust = mask * np.clip(1 - diff / 10, 0, 1)
            residual += 0.25 * trust * (cv2.resize(prior, dims) - residual)
        self.previous = live, residual
        yy, xx = np.ogrid[-1 : 1 : complex(dims[1]), -1 : 1 : complex(dims[0])]
        residual *= np.clip((1 - xx**2 - yy**2) * 4, 0, 1)
        if np.max(np.abs(residual)) < 1:
            return
        correction = cv2.resize(residual, (r - l, b - t))
        rgb = np.asarray(original).astype(np.float32) + correction[:, :, None]
        proposed = Image.fromarray(np.clip(np.rint(rgb), 0, 255).astype(np.uint8))

        # Reject corrections that increase downsample error on this face.
        def error(tile):
            return np.abs(
                plane(tile.resize(crop.size, LANCZOS)).astype(np.float32) - plane(crop)
            ).mean()

        if error(proposed) <= error(original) + 0.35:
            result.paste(proposed, (l, t))
            self.record["restored"] += 1


class Review:
    def __init__(self, image, size, policy, data, *, style="", start=0):
        self.start, self.size = start, size
        self.tracks = []
        self.data = data
        self.events = data["events"] = {}
        data["faces"] = []

        for i, row in enumerate(
            face_sources.project(policy["boxes"], image.size, size), 1
        ):
            if row["clipped"] or row["pixels"] < 10:
                event(
                    self.events,
                    "face_out_of_frame" if row["clipped"] else "face_unresolved",
                    start,
                )
                continue
            if row["pixels"] < policy["minimum"]:
                data.setdefault("warnings", []).append(
                    f"Face {i} only {row['pixels']} native px"
                )
            self.tracks.append(
                Track(
                    image,
                    size,
                    row["rect"],
                    str(i),
                    data["faces"],
                    policy["minimum"],
                    style,
                )
            )

    def exclude_static_texture(self, texture):
        """Reserve face detail for tracked alignment, including during tracking loss."""
        for track in self.tracks:
            # The global high-pass layer uses 128 as a zero correction.
            texture.paste(128, mapped(track.record["opening"], self.size, texture.size))

    def process(self, source, i, result=None, session=None):
        gray = plane(source)
        positions = []
        observations = [
            track.observe(gray, source, i + self.start, self.events)
            for track in self.tracks
        ]
        for track, reading in zip(self.tracks, observations):
            if reading is None:
                positions.append(None)
                continue
            l, t, r, b = track.rect
            if any(
                other is not track
                and obs is not None
                and max(l, other.rect[0]) < min(r, other.rect[2])
                and max(t, other.rect[1]) < min(b, other.rect[3])
                for other, obs in zip(self.tracks, observations)
            ):
                event(self.events, "face_overlap", self.start + i)
                track.previous = None
                positions.append(None)
                continue
            if result is not None:
                if session is not None and reading[0] >= 0.7 and reading[1] < 0.55:
                    track.regional(source, result, session, i + self.start)
                track.restore(reading, result)
            positions.append(track.rect)
        return positions

    def finish(self):
        for track in self.tracks:
            if self.data.get("regional") and not track.record.get("neural_frames"):
                event(self.events, "face_no_safe_repair:" + track.label, self.start)
            if not track.record["tracked"]:
                event(self.events, "face_unverified:" + track.label, self.start)


def audit_take(video, reference, size, frames, policy, result):
    from tools.cine_composite import reader

    data = result["face_review"] = {}
    with reader(video, size, frames) as read:
        for i in range(frames):
            source = read().convert("RGB")
            if i == 0:
                image = video_reference.still(reference) if reference else source
                check = Review(image, size, policy, data)
            check.process(source, i)
    check.finish()
    result["events"].update(data["events"])


def begin(args, index, source, path, row, entry):
    """Retain only the track coordinates needed for post-encode validation."""
    if getattr(args, "faces", "off") == "off":
        return None
    data = entry["face_review"] = {}
    original = video_reference.still(path) if path else source
    policy, method = face_sources.policy_for(args, index, original)
    data.update(
        start=row["start"],
        method=method,
        reference="art" if path else "first_frame",
        events={},
    )
    # Assembly may letterbox later shots. Project through their actual model crop, then
    # contain in the edit canvas. A resized edit never counts as improved native detail.
    native = tuple(row.get("size", source.size))
    if policy and native != source.size and not path:
        from tools.fidelity import fit

        extent = fit(native, source.size)
        if method == "automatic" and index not in args.face_boxes:
            # Detection already ran on the edited frame. Undo scaling for the native size check.
            for item in face_sources.project(policy["boxes"], source.size, source.size):
                pixels = round(
                    item["pixels"] * min(n / d for n, d in zip(native, extent))
                )
                if pixels < policy["minimum"]:
                    data.setdefault("warnings", []).append(
                        f"Only {pixels} pixels before assembly"
                    )
        else:
            # Manual and preflight boxes refer to the unpadded opening frame.
            x, y = ((d - e) // 2 for d, e in zip(source.size, extent))
            original = source.crop((x, y, x + extent[0], y + extent[1])).resize(
                native, LANCZOS
            )
    if policy and native != source.size and (path or index in args.face_boxes):
        from tools.fidelity import fit

        extent = fit(native, source.size)
        shift = tuple((d - e) // 2 for d, e in zip(source.size, extent))
        boxes = []
        for face in face_sources.project(policy["boxes"], original.size, native):
            if face["clipped"]:
                event(data["events"], "face_out_of_frame", row["start"])
                return None
            if face["pixels"] < policy["minimum"]:
                data.setdefault("warnings", []).append(
                    f"Only {face['pixels']} pixels before assembly"
                )
            boxes.append(
                [
                    (v / native[j % 2] * extent[j % 2] + shift[j % 2])
                    / source.size[j % 2]
                    for j, v in enumerate(face["rect"])
                ]
            )
        if path:
            canvas = Image.new("RGB", source.size)
            canvas.paste(
                ImageOps.fit(original, native, LANCZOS).resize(extent, LANCZOS), shift
            )
            original = canvas
        else:
            original = source
        policy = dict(policy, boxes=boxes)
    data["regional"] = getattr(args, "upscaler", "") == "regional"
    if not policy:
        if args.faces == "required" or method == "detector_unavailable":
            event(data["events"], "face_unverified", row["start"])
        return None
    review = Review(
        original, source.size, policy, data, style=args.style, start=row["start"]
    )
    data["positions"] = []
    data["_opening"] = [
        ImageOps.pad(
            track.art if track.art is not None else track.opening_crop,
            (180, 180),
            method=LANCZOS,
        )
        for track in review.tracks
    ]
    return review


class Encoded:
    """Check the encoded crop independently of global sharpness. Save one worst pair per track."""

    def __init__(self, entry, events, path, ordinal):
        self.entry, self.events, self.path, self.ordinal = entry, events, path, ordinal
        self.review = entry.get("face_review", {})
        self.positions = self.review.pop("positions", [])
        self.records = self.review.get("faces", [])
        self.opening = self.review.pop("_opening", [])
        self.runs = [0] * len(self.records)
        self.peaks = {}
        for reason, item in self.review.get("events", {}).items():
            events[reason + "_" + entry["id"]] = item
        for track in self.records:
            if track.get("reverted"):
                events["face_unsafe_detail:" + track["label"] + "_" + entry["id"]] = {
                    "first_frame": track["first_revert"],
                    "count": track["reverted"],
                }
        if self.review.get("warnings"):
            events["face_low_resolution_" + entry["id"]] = {
                "first_frame": self.positions_start(),
                "count": 1,
            }

    def positions_start(self):
        return self.review.get("start", 0)

    def check(self, i, source, after):
        if not self.positions:
            return
        for j, rect in enumerate(self.positions[i - self.positions_start()]):
            if rect is None:
                self.runs[j] = 0
                continue
            crop = source.crop(rect)
            encoded = after.crop(mapped(rect, source.size, after.size))
            a, b = canonical(crop), canonical(encoded.resize(crop.size, LANCZOS))
            loss = feature_loss(a, b)
            drift = 1 - agreement(a, b)
            risk = max(loss, drift)
            if risk > self.peaks.get(j, (-1,))[0]:
                record = self.records[j]
                record.update(encoded_peak=round(risk, 4), encoded_frame=i)
                self.peaks[j] = (
                    risk,
                    ImageOps.pad(crop, (180, 180), method=LANCZOS),
                    ImageOps.pad(encoded, (180, 180), method=LANCZOS),
                )
            self.runs[j] = self.runs[j] + 1 if loss > 0.45 or drift > 0.32 else 0
            if self.runs[j] >= 3:
                event(
                    self.events, f"face_encoded_change:{j + 1}_" + self.entry["id"], i
                )

    def save(self):
        for j, (_, a, b) in self.peaks.items():
            path = self.path.parent / f"face-{self.ordinal}-{j + 1}.png"
            tile = Image.new("RGB", (540, 180))
            tile.paste(self.opening[j] if self.opening else a)
            tile.paste(a, (180, 0))
            tile.paste(b, (360, 0))
            tile.save(path)
            self.records[j]["comparison"] = path.name
