"""Build a reusable two-sided 2D skin from a single visible, isolated subject."""

import hashlib
import json
import math
from tools.director import check, read
from tools.pose_capture import detector

JOINTS = {"nose": 0, "eyeL": 2, "eyeR": 5, "lipL": 9, "lipR": 10}
for i, side in enumerate(("near", "far")):
    for key, index in zip(
        ("Shoulder", "Elbow", "Wrist", "Hand", "Hip", "Knee", "Ankle", "Foot"),
        (11, 13, 15, 19, 23, 25, 27, 31),
    ):
        JOINTS[side + key] = index + i


def semantic(image, model, out):
    import numpy as np
    import mediapipe as mp
    from PIL import Image

    vision = mp.tasks.vision
    options = vision.ImageSegmenterOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
        output_category_mask=True,
        output_confidence_masks=False,
    )
    with vision.ImageSegmenter.create_from_options(options) as engine:
        result = engine.segment(
            mp.Image(image_format=mp.ImageFormat.SRGB, data=np.asarray(image.convert("RGB")))
        )
        labels = result.category_mask.numpy_view().reshape(image.height, image.width).copy()
    check(labels.max() <= 5, "Use the six-class selfie segmentation model.")
    for i, name in enumerate(("hair", "skin", "face", "clothing", "accessories"), 1):
        layer = image.copy()
        layer.putalpha(
            Image.fromarray(np.where(labels == i, np.asarray(image.getchannel("A")), 0).astype("uint8"))
        )
        layer.save(out / (name + ".png"))
    return labels


def prepare(args, out):
    try:
        import numpy as np
        from PIL import Image, ImageDraw, ImageOps, ImageFilter
    except ImportError as exc:
        raise ValueError("Install Pillow and numpy for character preparation.") from exc
    with Image.open(args.source) as raw:
        im = ImageOps.exif_transpose(raw).convert("RGBA")
    im.thumbnail((1536, 1536))
    w, h = im.size
    warnings = []
    points = {}
    alpha = np.asarray(im.getchannel("A"))
    if args.model:
        with detector(args.model) as engine:
            import mediapipe as mp

            r = engine.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.asarray(im.convert("RGB"))))
            check(r.pose_landmarks, "No body found. Provide normalized --joints instead.")
            for name, i in JOINTS.items():
                pt = r.pose_landmarks[0][i]
                if (pt.visibility or 0) < 0.5:
                    warnings.append("Check " + name)
                points[name] = [max(0, min(1, pt.x)), max(0, min(1, pt.y))]
            if alpha.min() == 255 and not args.classes:
                alpha = np.clip(r.segmentation_masks[0].numpy_view().reshape(h, w) * 255, 0, 255).astype(
                    "uint8"
                )
                alpha = np.where(alpha < 60, 0, alpha).astype("uint8")
    if args.joints:
        edits = read(args.joints)
        check(isinstance(edits, dict) and edits.keys() <= JOINTS.keys(), "Unknown joint.")
        points.update(edits)
    required = JOINTS.keys() - {"eyeL", "eyeR", "lipL", "lipR"}
    check(
        required <= points.keys(),
        "Supply pose model or complete joint map: " + ", ".join(sorted(required - points.keys())),
    )
    for k, v in points.items():
        check(
            isinstance(v, list) and len(v) == 2 and all(type(t) in (int, float) and 0 <= t <= 1 for t in v),
            "Bad normalized joint " + k,
        )
    if args.classes:
        try:
            labels = semantic(im, args.classes, out)
        except ImportError as exc:
            raise ValueError("Install mediapipe for class masks.") from exc
        alpha = np.where(labels == 0, 0, alpha).astype("uint8")
    check(alpha.min() < 255 and alpha.max() > 0, "Supply a transparent image or a foreground model.")
    if args.repair:
        try:
            import cv2
        except ImportError as exc:
            raise ValueError("Install OpenCV for local repair.") from exc
        with Image.open(args.repair) as raw:
            mask = ImageOps.exif_transpose(raw).convert("L")
        check(mask.size == im.size, "Paint a mask on the prepared foreground at its original size.")
        holes = np.asarray(mask) > 127
        check(0 < holes.sum() <= 0.1 * np.count_nonzero(alpha), "Limit repair to 10% of the foreground.")
        rgb = cv2.inpaint(np.asarray(im.convert("RGB")), holes.astype("uint8"), 3, cv2.INPAINT_TELEA)
        im = Image.fromarray(rgb)
        alpha = np.where(holes, 255, alpha).astype("uint8")
        warnings.append("Inspect inpainted pixels. Colors are extrapolated from neighbors.")
    im.putalpha(Image.fromarray(alpha))
    im.save(out / "foreground.png")

    def save(name, data):
        (out / name).write_text(json.dumps(data, indent=2), encoding="utf8")

    save("joints.json", points)
    p = {k: (x * w, y * h) for k, (x, y) in points.items()}

    def mid(k):
        return tuple((a + b) / 2 for a, b in zip(p["near" + k], p["far" + k]))

    segments = {"head": (p["nose"], p["nose"]), "torso": (mid("Shoulder"), mid("Hip"))}
    for side, prefix in (("near", ""), ("far", "far_")):
        for name, a, b in (
            ("arm", "Shoulder", "Elbow"),
            ("forearm", "Elbow", "Wrist"),
            ("hand", "Hand", "Hand"),
            ("thigh", "Hip", "Knee"),
            ("shin", "Knee", "Ankle"),
            ("foot", "Foot", "Foot"),
        ):
            segments[prefix + name] = (p[side + a], p[side + b])
    overlay = im.copy()
    grid = ImageDraw.Draw(overlay)
    y, x = np.ogrid[:h, :w]
    best = np.full((h, w), np.inf)
    parts = np.zeros((h, w), dtype=np.uint8)
    for i, (name, (a, b)) in enumerate(segments.items()):
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        if name.split("_")[-1] in ("arm", "forearm", "thigh", "shin", "torso"):
            check(length >= 2, "Collapsed bone " + name)
        t = np.clip(((x - a[0]) * dx + (y - a[1]) * dy) / max(length**2, 1), 0, 1)
        score = (x - a[0] - t * dx) ** 2 + (y - a[1] - t * dy) ** 2
        parts[score < best] = i
        best = np.minimum(best, score)
        grid.line((a, b), fill="#11e2cb", width=3)
    for a, b in p.values():
        grid.ellipse((a - 3, b - 3, a + 3, b + 3), fill="#ff603e")
    overlay.save(out / "review.png")
    skin = {}
    counts = {}
    for i, (name, (a, b)) in enumerate(segments.items()):
        mask = parts == i
        counts[name] = int(np.count_nonzero(mask & (alpha > 64)))
        check(counts[name] >= 4, "Missing or hidden " + name + ". Correct joints or supply a clearer pose.")
        if counts[name] < 0.001 * np.count_nonzero(alpha):
            warnings.append("Small region " + name)
        # Extend the visible seam slightly into adjacent regions, never outside the subject.
        padded = Image.fromarray(mask).convert("L").filter(ImageFilter.MaxFilter(5))
        patch = im.copy()
        patch.putalpha(Image.fromarray(np.minimum(np.asarray(padded), alpha)))
        patch = patch.crop(patch.getbbox())
        if a != b:
            angle = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) - 90
            patch = patch.rotate(angle, Image.Resampling.BICUBIC, expand=True)
            patch = patch.crop(patch.getbbox())
        patch.save(out / (name + ".png"))
        skin[name] = name + ".png"
    save("skins.json", {args.actor: skin})
    save(
        "quality.json",
        dict(
            warnings=warnings, pixels=counts, identity=hashlib.sha256(im.tobytes()).hexdigest(), size=im.size
        ),
    )
