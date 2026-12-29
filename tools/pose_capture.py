"""Local single-performer tracking and front-facing cutout preparation."""

import math
import json
from tools.director import check


def detector(model, video=False):
    check(model and model.is_file(), "Provide a local MediaPipe Pose Landmarker .task model.")
    try:
        import mediapipe as mp
    except ImportError as exc:
        raise ValueError("Install mediapipe in the active environment for pose tracking.") from exc
    v = mp.tasks.vision
    return v.PoseLandmarker.create_from_options(
        v.PoseLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
            running_mode=v.RunningMode.VIDEO if video else v.RunningMode.IMAGE,
            output_segmentation_masks=not video,
        )
    )


def fit(points, origin, ratio):
    def midpoint(a, b):
        return [(x + y) / 2 for x, y in zip(points[a], points[b])]

    def delta(a, b):
        return [(x - y) * ratio for x, y in zip(a, b)]

    def limit(v, low, high):
        length = math.hypot(*v)
        if length < 0.001:
            return [0, low]
        return [x * min(high, max(low, length)) / length for x in v]

    hip = midpoint(23, 24)
    chest = midpoint(11, 12)
    root = delta(hip, origin)
    root[1] -= 110
    shoulder = limit(delta(chest, hip), 80, 90)
    result = {"pelvis": root, "chest": [a + b for a, b in zip(root, shoulder)]}
    head = limit(delta(points[0], chest), 61, 80)
    result["head"] = [head[0], head[1] + 75]
    for i, label in enumerate(("near", "far")):
        arm = limit(delta(points[15 + i], chest), 6, 162)
        result["hand" if not i else "back"] = arm
        offset = 14 if not i else -14
        ankle = delta(points[27 + i], hip)
        leg = limit([ankle[0] - offset, ankle[1]], 8, 130)
        result[label + "Foot"] = [root[0] + offset + leg[0], root[1] + leg[1]]
    return result


def track(source, model, fps, actor, *, world=False):
    with detector(model, True) as landmarker:
        try:
            import cv2
        except ImportError as exc:
            raise ValueError("Install opencv-python for video tracking.") from exc
        import mediapipe as mp

        cap = cv2.VideoCapture(str(source.resolve()))
        keys = {}
        previous = None
        count = 0
        try:
            hz = cap.get(cv2.CAP_PROP_FPS)
            check(cap.isOpened() and hz > 0 and hz < 1000, "Use a local constant-rate recording.")
            while True:
                ok, bgr = cap.read()
                if not ok:
                    break
                image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
                result = landmarker.detect_for_video(image, round(1000 * count / hz))
                check(result.pose_landmarks, f"No pose at source frame {count}.")
                pose = result.pose_landmarks[0]
                check(
                    all((pose[i].visibility or 0) > 0.35 for i in (0, 11, 12, 15, 16, 23, 24, 27, 28)),
                    f"Occluded body at source frame {count}. Keep wrists and ankles visible.",
                )
                points = [[j.x * image.width, j.y * image.height] for j in pose]
                if previous is None:
                    origin = [(a + b) / 2 for a, b in zip(points[23], points[24])]
                    ratio = 84 / max(
                        1, math.dist(origin, [(a + b) / 2 for a, b in zip(points[11], points[12])])
                    )
                if previous:
                    points = [[0.7 * x + 0.3 * y for x, y in zip(a, b)] for a, b in zip(points, previous)]
                previous = points
                t = round(count * float(fps) / hz)
                if world:
                    from tools.body_space import capture
                    keys.setdefault("worldPose", {})[t] = [t, *capture(result, count)]
                for k, v in fit(points, origin, ratio).items():
                    keys.setdefault(k, {})[t] = [t, *[round(x, 3) for x in v]]
                count += 1
        finally:
            cap.release()
    check(count > 0, "No video decoded.")
    end = max(0, round(count * float(fps) / hz) - 1)
    for channel in keys.values():
        last = channel[max(channel)]
        for t in list(channel):
            if t > end:
                del channel[t]
        channel[end] = [end, *last[1:]]
    return {"actors": {actor: {"origin": [480, 436], **{k: list(v.values()) for k, v in keys.items()}}}}


def split(source, model, folder, actor):
    """Assign visible pixels to a normalized skeleton. Output the right half for mirrored limbs."""
    try:
        import numpy as np
    except ImportError as exc:
        raise ValueError("Install numpy to split artwork.") from exc
    from PIL import Image

    im = Image.open(source).convert("RGBA")
    im.thumbnail((2048, 2048))
    w, h = im.size
    if model:
        with detector(model) as landmarker:
            import mediapipe as mp

            result = landmarker.detect(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=np.asarray(im.convert("RGB")))
            )
            check(result.pose_landmarks, "No pose. Use an isolated front-facing T-pose.")
            points = [(j.x * w, j.y * h) for j in result.pose_landmarks[0]]

            def mid(a, b):
                return tuple((x + y) / 2 for x, y in zip(points[a], points[b]))

            head, neck, hip = points[0], mid(11, 12), mid(23, 24)
            arm, elbow, wrist, hand, leg, knee, ankle, foot = [
                points[i] for i in (11, 13, 15, 19, 23, 25, 27, 31)
            ]
            if im.getextrema()[3][0] == 255:
                im.putalpha(
                    Image.fromarray(
                        (result.segmentation_masks[0].numpy_view().reshape(h, w) > 0.5).astype("uint8") * 255
                    )
                )
    else:
        check(im.getextrema()[3][0] == 0 and im.getbbox(), "Template mode needs a transparent T-pose.")
        im = im.crop(im.getbbox())
        w, h = im.size
        head, neck, hip = (0.5 * w, 0.10 * h), (0.5 * w, 0.245 * h), (0.5 * w, 0.55 * h)
        arm, elbow, wrist, hand = (
            (0.60 * w, 0.25 * h),
            (0.76 * w, 0.25 * h),
            (0.92 * w, 0.25 * h),
            (0.99 * w, 0.25 * h),
        )
        leg, knee, ankle, foot = (
            (0.565 * w, 0.55 * h),
            (0.58 * w, 0.75 * h),
            (0.60 * w, 0.93 * h),
            (0.61 * w, 0.99 * h),
        )
    parts = {
        "head": (head, head),
        "torso": (neck, hip),
        "arm": (arm, elbow),
        "forearm": (elbow, wrist),
        "hand": (hand, hand),
        "thigh": (leg, knee),
        "shin": (knee, ankle),
        "foot": (foot, foot),
    }
    y, x = np.ogrid[:h, :w]
    best = np.full((h, w), np.inf)
    labels = np.zeros((h, w), dtype=np.uint8)
    for i, (a, b) in enumerate(parts.values()):
        dx, dy = b[0] - a[0], b[1] - a[1]
        u = np.clip(((x - a[0]) * dx + (y - a[1]) * dy) / max(1, dx * dx + dy * dy), 0, 1)
        score = (x - a[0] - u * dx) ** 2 + (y - a[1] - u * dy) ** 2
        labels[score < best] = i
        best = np.minimum(best, score)
    alpha = np.asarray(im.getchannel("A"))
    manifest = {}
    for i, (name, (a, b)) in enumerate(parts.items()):
        mask = labels == i
        if name not in ("head", "torso"):
            mask &= x >= hip[0]
        elif name == "torso":
            mask &= x >= neck[0] - (arm[0] - neck[0]) * 1.1
        patch = im.copy()
        patch.putalpha(Image.fromarray(np.where(mask, alpha, 0).astype("uint8")))
        box = patch.getbbox()
        check(box is not None, f"Could not isolate {name}. Use a clearer T-pose.")
        patch = patch.crop(box)
        if name in ("arm", "forearm", "thigh", "shin"):
            angle = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) - 90
            patch = patch.rotate(angle, Image.Resampling.BICUBIC, expand=True)
            patch = patch.crop(patch.getbbox())
        patch.save(folder / (name + ".png"))
        manifest[name] = name + ".png"
    (folder / "skins.json").write_text(json.dumps({actor: manifest}, indent=2), encoding="utf8")


def face_track(source, model, fps, actor):
    """Map local face blendshapes to existing puppet channels."""
    try:
        import cv2
        import mediapipe as mp
    except ImportError as exc:
        raise ValueError("Install mediapipe and OpenCV for facial tracking.") from exc
    check(model.is_file(), "Supply a local Face Landmarker .task file.")
    v = mp.tasks.vision
    opts = v.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
        running_mode=v.RunningMode.VIDEO,
        output_face_blendshapes=True,
    )
    tracks = {k: {} for k in ("mouth", "lid", "brow", "curve", "eyes")}
    count = 0
    with v.FaceLandmarker.create_from_options(opts) as engine:
        video = cv2.VideoCapture(str(source.resolve()))
        try:
            hz = video.get(cv2.CAP_PROP_FPS)
            check(0 < hz < 1000, "Use a constant-rate video.")
            while True:
                ok, frame = video.read()
                if not ok:
                    break
                result = engine.detect_for_video(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)),
                    round(1000 * count / hz),
                )
                check(result.face_blendshapes, f"Face lost at frame {count}.")
                values = {x.category_name: x.score for x in result.face_blendshapes[0]}

                def pair(key):
                    return (values[key + "Left"] + values[key + "Right"]) / 2

                channels = dict(
                    mouth=[min(1, values["jawOpen"] * 2)],
                    lid=[1 - pair("eyeBlink")],
                    brow=[8 * (values["browInnerUp"] - pair("browDown"))],
                    curve=[6 * (pair("mouthSmile") - pair("mouthFrown"))],
                    eyes=[
                        6 * (values["eyeLookOutRight"] - values["eyeLookOutLeft"]),
                        6 * (pair("eyeLookDown") - pair("eyeLookUp")),
                    ],
                )
                t = round(count * float(fps) / hz)
                for key, vals in channels.items():
                    tracks[key][t] = [t, *[round(val, 4) for val in vals]]
                count += 1
        finally:
            video.release()
    check(count, "No face frames decoded.")
    end = max(0, round(count * float(fps) / hz) - 1)
    for channel in tracks.values():
        last = channel[max(channel)]
        channel.pop(end + 1, None)
        channel[end] = [end, *last[1:]]
    return {"actors": {actor: {"origin": [480, 436], **{k: list(v.values()) for k, v in tracks.items()}}}}
