"""Offline opening-frame localization and projection. No subject-specific coordinates."""

import os
import tempfile
from pathlib import Path
from urllib.request import urlopen

import numpy as np

from tools import fidelity_models, video_reference
from tools.director import check


def flags(parser):
    parser.add_argument(
        "--faces",
        choices=("auto", "required", "off"),
        default="auto",
        help="Check visible opening faces. Required fails closed on missing or undersampled faces.",
    )
    parser.add_argument(
        "--face-box",
        action="append",
        default=[],
        metavar="N=L,T,R,B",
        help="Normalized face bounds on uncropped opening art or frame one. Repeat for more faces.",
    )
    parser.add_argument(
        "--face-min-px",
        type=int,
        default=40,
        help="Minimum shorter face axis at source resolution",
    )


def validate(policy):
    check(
        isinstance(policy, dict) and set(policy) == {"boxes", "minimum", "required"},
        "Invalid face policy",
    )
    check(
        type(policy["minimum"]) is int
        and 12 <= policy["minimum"] <= 512
        and type(policy["required"]) is bool,
        "Invalid minimum face size or requirement",
    )
    boxes = policy["boxes"]
    check(
        isinstance(boxes, list) and 1 <= len(boxes) <= 8,
        "Supply one to eight faces per shot",
    )
    for row in boxes:
        check(
            isinstance(row, list)
            and len(row) == 4
            and all(type(v) in (float, int) and 0 <= v <= 1 for v in row)
            and row[2] > row[0]
            and row[3] > row[1],
            "Use normalized face bounds L,T,R,B",
        )


def configure(args, count):
    args.face_boxes = {}
    args.face_methods = {}
    check(
        12 <= args.face_min_px <= 512, "Choose a minimum face size between 12 and 512"
    )
    for value in args.face_box:
        n, sep, values = value.partition("=")
        check(
            args.faces != "off" and sep and n.isdecimal() and 1 <= int(n) <= count,
            "Use --face-box N=L,T,R,B for an existing shot with face review enabled",
        )
        rows = args.face_boxes.setdefault(int(n), [])
        rows.append([float(x) for x in values.split(",")])
        validate({"boxes": rows, "minimum": args.face_min_px, "required": True})


def anime_detector(install=False):
    spec = fidelity_models.LOCK["anime_detector"]
    path = fidelity_models.destination("anime").with_name(spec["file"])
    check(not path.is_symlink(), "Linked face detector")
    if not path.exists():
        if not install:
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(spec["url"], timeout=30) as reply:
            check(reply.geturl().startswith("https://"), "Unsafe detector redirect")
            data = reply.read(spec["bytes"] + 1)
        check(fidelity_models.verified(data, spec), "Invalid anime detector download")
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(data)
        try:
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    check(
        path.is_file()
        and path.stat().st_size == spec["bytes"]
        and fidelity_models.verified(path.read_bytes(), spec),
        "Invalid cached anime detector",
    )
    return path


def detect(image, style):
    import cv2 as cv

    # Bound work on large key art. Use the original aspect ratio for every detector.
    small = image.convert("L")
    small.thumbnail((1280, 1280))
    gray = cv.equalizeHist(np.asarray(small))
    h, w = gray.shape
    paths = []
    if fidelity_models.family(style) == "anime":
        anime = anime_detector()
        if anime:
            paths.append((anime, False))
    if hasattr(cv, "data") and hasattr(cv.data, "haarcascades"):
        root = Path(cv.data.haarcascades)
        paths.extend(
            [
                (root / "haarcascade_frontalface_alt2.xml", False),
                (root / "haarcascade_profileface.xml", True),
            ]
        )
    if not any(path.is_file() for path, _ in paths):
        raise ImportError("No local detector data")
    candidates = []
    for path, profile in paths:
        if not path.is_file():
            continue
        detector = cv.CascadeClassifier(str(path))
        check(not detector.empty(), "Cannot open face detector")
        for mirror in [False, True] if profile else [False]:
            src = cv.flip(gray, 1) if mirror else gray
            for x, y, a, b in detector.detectMultiScale(src, 1.08, 6, minSize=(22, 22)):
                if mirror:
                    x = w - x - a
                candidates.append(
                    (
                        int(a * b),
                        [int(x) / w, int(y) / h, int(x + a) / w, int(y + b) / h],
                    )
                )
    found = []
    for _, rect in sorted(candidates, reverse=True):
        l, t, r, b = rect
        if any(
            max(0, min(r, x2) - max(l, x1)) * max(0, min(b, y2) - max(t, y1))
            > 0.35 * (r - l) * (b - t)
            for x1, y1, x2, y2 in found
        ):
            continue
        found.append(rect)
    return found[:8]


def project(boxes, original, size):
    """Map through the worker's ImageOps.fit. Never silently truncate an off-frame face."""
    w, h = original
    W, H = size
    k = max(W / w, H / h)
    result = []
    for l, t, r, b in boxes:
        x, y = (W - w * k) / 2, (H - h * k) / 2
        rect = [
            round(x + l * w * k),
            round(y + t * h * k),
            round(x + r * w * k),
            round(y + b * h * k),
        ]
        left, top, right, bottom = rect
        result.append(
            {
                "rect": rect,
                "pixels": min(right - left, bottom - top),
                "clipped": left < 0 or top < 0 or right > W or bottom > H,
            }
        )
    return result


def inspect_size(policy, original, size):
    projected = project(policy["boxes"], original, size)
    if policy["required"]:
        for row in projected:
            check(
                not row["clipped"],
                "Face would be cut by the model crop. Recompose the reference.",
            )
            check(
                row["pixels"] >= policy["minimum"],
                f"Face projects to {row['pixels']} px at {size}. Need {policy['minimum']} px. "
                "Use closer framing, a larger verified size or review in auto mode.",
            )
    return projected


def policy_for(args, index, image):
    manual = args.face_boxes.get(index)
    if args.faces == "off":
        return None, "off"
    try:
        from importlib.util import find_spec

        if find_spec("cv2") is None:
            raise ImportError("OpenCV unavailable")
        boxes = manual or detect(image, args.style)
    except ImportError:
        if args.faces == "required" or manual:
            raise ValueError(
                "Install OpenCV headless in the video environment for face checks"
            ) from None
        return None, "detector_unavailable"
    if not boxes:
        return None, "no_opening_detection"
    return {
        "boxes": boxes,
        "minimum": args.face_min_px,
        "required": args.faces == "required",
    }, (
        getattr(args, "face_methods", {}).get(index, "manual")
        if manual
        else "automatic"
    )


def closer(image, rect):
    """Optional in-camera close-up. Keep the original aspect and never fabricate borders."""
    w, h = image.size
    l, t, r, b = rect
    zoom = min(2.0, 0.18 * min(w, h) / min((r - l) * w, (b - t) * h))
    if zoom <= 1:
        return image, rect
    a, d = round(w / zoom), round(h / zoom)
    x = min(w - a, max(0, round((l + r) * w / 2 - a / 2)))
    y = min(h - d, max(0, round((t + b) * h / 2 - d * 0.4)))
    return image.crop((x, y, x + a, y + d)), [
        (l * w - x) / a,
        (t * h - y) / d,
        (r * w - x) / a,
        (b * h - y) / d,
    ]


def prepare(args, root, plan, rows):
    """Save checks with each shot so selection, retries and finishing use the same boxes."""
    from tools.video_characters import digest

    for i, (shot, row) in enumerate(zip(plan["shots"], rows, strict=True), 1):
        if args.faces == "off":
            continue
        path = shot.get("image")
        if not path:
            if (
                i in args.face_boxes
                or args.faces == "required"
                or args.face_framing == "closer"
            ):
                check(
                    shot.get("clip"),
                    "A required face needs opening art or supplied footage",
                )
                image = video_reference.frame(root / shot["clip"])
            else:
                continue
        else:
            image = video_reference.still(root / path)
        policy, method = policy_for(args, i, image)
        row["face_detection"] = method
        if not policy:
            check(
                args.faces != "required" and args.face_framing != "closer",
                f"Shot {i} needs --face-box {i}=L,T,R,B. No opening face found.",
            )
            continue
        if args.face_framing == "closer":
            check(
                path
                and len(policy["boxes"]) == 1
                and not any(
                    k in shot
                    for k in (
                        "guidance",
                        "end",
                        "region",
                        "motion_regions",
                        "checks",
                        "track_walk",
                    )
                )
                and not plan.get("world")
                and not args.overlay
                and not args.walk_bounds,
                "Closer framing requires a single face and independent art without spatial controls",
            )
            cropped, rect = closer(image, policy["boxes"][0])
            if cropped is not image:
                row["uncropped_sha256"] = digest(root / path)
                new = root / (row["id"] + "-close.png")
                cropped.save(new)
                shot["image"] = new.name
                row["reference_sha256"] = digest(new)
                policy["boxes"] = [rect]
        validate(policy)
        check(
            "faces" not in shot.get("checks", {}),
            "Provide face bounds once via --face-box",
        )
        shot.setdefault("checks", {})["faces"] = policy
        args.face_boxes[i] = policy["boxes"]
        if not hasattr(args, "face_methods"):
            args.face_methods = {}
        args.face_methods[i] = method
        row["face_policy"] = policy
