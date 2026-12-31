"""A cel-style mechanical cast with a fixed camera and articulated limbs."""

import math
import random
from tools.performance import SHAPES

INK = "#101a32"


def stage(size):
    from PIL import Image, ImageDraw

    image = Image.new("RGB", size)
    d = ImageDraw.Draw(image)
    u = size[0] / 960

    def rect(x, y, r, b, color):
        d.rectangle(tuple(round(v * u) for v in (x, y, r, b)), fill=color)

    palette = [(19, 25, 59), (60, 57, 110), (181, 97, 128), (255, 168, 112)]
    for i in range(size[1]):
        p = min(2.999, 3 * i / size[1] * 1.33)
        a, b = palette[int(p) : int(p) + 2]
        d.line((0, i, size[0], i), fill=tuple(round(x + (y - x) * (p % 1)) for x, y in zip(a, b)))
    rng = random.Random(421)
    for _ in range(146):
        x, y = rng.randrange(960), rng.randrange(210)
        rect(x, y, x + 1, y + 1, rng.choice(["#ffcfaa", "#b8b1e8", "#67608d"]))
    d.ellipse(tuple(v * u for v in (698, 46, 827, 175)), fill="#ffe1ac")
    for _ in range(35):
        x, y = rng.randrange(960), rng.randrange(110, 315)
        rect(x, y, x + rng.randrange(20, 180), y + rng.randrange(1, 5), "#b67b99")
    for layer, color in enumerate(("#8d5a84", "#4e446e", "#292d54")):
        x = 0
        while x < 960:
            top = rng.randrange(246, 357) + layer * 40
            w = rng.randrange(22, 71)
            rect(x, top, x + w, 462, color)
            rect(x + 6, top - 8, x + w - 10, top, color)
            if rng.random() < 0.5:
                rect(x + 11, top - 36, x + 12, top, color)
                rect(x + 10, top - 37, x + 13, top - 35, "#ffb09c")
            for j in range(x + 5, x + w - 6, 9):
                for k in range(top + 6, 423, 12):
                    if rng.random() < 0.22:
                        rect(j, k, j + 4, k + 4, rng.choice(("#f9bb8f", "#ac829a")))
            x += w
    for y in [363, 409]:
        rect(0, y, 960, y + 6, INK)
        rect(0, y, 960, y + 1, "#d49386")
    for x in range(10, 960, 94):
        rect(x, 361, x + 6, 424, INK)
    rect(0, 422, 960, 540, "#293451")
    rect(0, 422, 960, 425, "#f4bb93")
    for y in [435, 453, 482, 531]:
        rect(0, y, 960, y + 2, INK)
        rect(0, y + 2, 960, y + 3, "#506180")
    for x in range(-20, 1000, 108):
        d.line((x * u, 422 * u, (x + (x - 480) * 0.46) * u, 540 * u), fill=INK, width=max(1, round(u)))
    return image


def artwork(folder, take):
    from PIL import Image

    from tools.local_cut import inside

    def load(path):
        with Image.open(inside(folder, path)) as image:
            return image.convert("RGBA")

    result = {
        name: {part: load(path) for part, path in parts.items()}
        for name, parts in take.get("skins", {}).items()
    }
    return result, {k: load(v) for k, v in take.get("objects", {}).items()}


def draw(frame, cast, background, size, skins=None, objects=None):
    from PIL import ImageDraw

    img = background.copy()
    d = ImageDraw.Draw(img)
    u = img.width / 960

    def xy(x, y):
        return round(x * u), round(y * u)

    def pen(w):
        return max(1, round(w * u))

    def oval(x, y, w, h, c, outline=None, b=2):
        d.ellipse((xy(x - w, y - h), xy(x + w, y + h)), fill=c, outline=outline, width=pen(b))

    def box(x, y, w, h, r, c, outline=None, b=2):
        d.rounded_rectangle(
            (xy(x - w / 2, y - h / 2), xy(x + w / 2, y + h / 2)),
            pen(r),
            fill=c,
            outline=outline,
            width=pen(b),
        )

    def line(a, b, w, c):
        d.line((xy(*a), xy(*b)), fill=c, width=pen(w))

    def limb(a, b, w, c):
        for width, color in ((w + 5, INK), (w, c)):
            line(a, b, width, color)
            for x, y in (a, b):
                oval(x, y, width / 2, width / 2, color)

    def tile(source, center, height, angle=0, face=1):
        from PIL import Image

        height = max(1, round(height * u))
        width = max(1, round(height * source.width / source.height))
        sprite = source.resize((width, height), Image.Resampling.LANCZOS)
        if face == -1:
            sprite = sprite.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if angle:
            sprite = sprite.rotate(angle, Image.Resampling.BICUBIC, expand=True)
        x, y = xy(*center)
        img.paste(sprite, (x - sprite.width // 2, y - sprite.height // 2), sprite)

    def segment(source, a, b, f):
        tile(
            source,
            ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2),
            1.08 * math.dist(a, b),
            math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])),
            f,
        )

    def digits(pose, key, color):
        curls = pose.get("fingers", {}).get(key)
        if curls is None:
            return
        x, y = pose["joints"][key]
        for i, (k, length) in enumerate(zip(curls, (16, 24, 26, 23, 18))):
            start = (x+10*f*s, y+(i-2)*6*s)
            for bend, ratio in ((.65,.47), (1.75,.31), (2.6,.22)):
                theta = (i-2)*.13 + bend*k
                end = (start[0]+math.cos(theta)*length*ratio*s*f,
                       start[1]+math.sin(theta)*length*ratio*s)
                limb(start, end, 5*s, color)
                start = end

    hands = []
    custom_hands = []
    for name, p in frame["actors"].items():
        j, s, f = p["joints"], p["scale"], p["face"]
        if skins and name in skins:
            sprites = skins[name]

            def part(key, far):
                return sprites.get("far_" + key, sprites[key]) if far else sprites[key]

            for side in ("far", "near"):
                segment(part("thigh", side == "far"), j[side + "Hip"], j[side + "Knee"], f)
                segment(part("shin", side == "far"), j[side + "Knee"], j[side + "Foot"], f)
                tile(part("foot", side == "far"), j[side + "Foot"], 35 * s, face=f)
            for elbow, wrist in (("rear", "back"), ("elbow", "hand")):
                if wrist == "hand":
                    segment(sprites["torso"], j["shoulder"], j["hip"], f)
                    head = "closed" if p["blink"] < 0.5 else "talk" if p["mouth"] > 0.3 else "head"
                    if p["blink"] >= 0.5 and "viseme" in p and "mouth_" + p["viseme"] in sprites:
                        head = "mouth_" + p["viseme"]
                    tile(sprites.get(head, sprites["head"]), j["head"], 146 * s, face=f)
                segment(part("arm", wrist == "back"), j["shoulder"], j[elbow], f)
                segment(part("forearm", wrist == "back"), j[elbow], j[wrist], f)
                custom_hands.append((part("hand", wrist == "back"), j[wrist], s, f))
            continue
        skin = cast[name]
        primary, shade, light = (
            skin.get(k, v) for k, v in (("shell", "#e88945"), ("shade", "#853f41"), ("light", "#ffedac"))
        )
        for key, color, width in (("scarf", shade, 16), ("hair", INK, 12)):
            points = p.get(key, [])
            for idx, (a, b) in enumerate(zip(points, points[1:])):
                limb(a, b, (width-idx)*s, color)
        x, y = j["hip"]
        oval(x, j["nearFoot"][1] + 14 * s, 84 * s, 10 * s, INK)
        for side in ("far", "near"):
            a, b, c = (j[side + k] for k in ("Hip", "Knee", "Foot"))
            limb(a, b, 20 * s, "#354361")
            limb(b, c, 24 * s, shade if side == "far" else primary)
            oval(*b, 11 * s, 11 * s, "#5d6980", INK, 3)
            oval(*b, 4 * s, 4 * s, INK)
            box(
                c[0] + 5 * f * s,
                c[1] + 5 * s,
                53 * s,
                28 * s,
                10 * s,
                shade if side == "far" else primary,
                INK,
                3,
            )
            box(c[0] + 5 * f * s, c[1] + 15 * s, 54 * s, 8 * s, 3 * s, INK)
        sh = j["shoulder"]
        limb(sh, j["rear"], 21 * s, shade)
        limb(j["rear"], j["back"], 22 * s, "#3d5069")
        digits(p, "back", shade)
        oval(*j["back"], 15 * s, 15 * s, shade, INK, 3)
        limb(j["hip"], sh, 64 * s, shade)
        limb([x, y - 7 * s], sh, 51 * s, primary)
        box(x, y - 9 * s, 74 * s, 19 * s, 6 * s, INK)
        box(x + 10 * f * s, y - 9 * s, 20 * s, 9 * s, 3 * s, light)
        hx, hy = j["head"]
        limb(sh, (hx, hy), 31 * s, "#394258")
        aerial = (hx - 38 * f * s + p["lag"], hy - 80 * s)
        line((hx - 29 * f * s, hy - 37 * s), aerial, 5 * s, INK)
        oval(*aerial, 8 * s, 8 * s, light, INK, 3)
        box(hx, hy, 145 * s, 109 * s, 40 * s, shade, INK, 4)
        box(hx, hy - 5 * s, 139 * s, 92 * s, 35 * s, primary)
        box(hx - 8 * f * s, hy - 41 * s, 70 * s, 5 * s, 2 * s, light)
        vx = hx + 16 * f * s
        box(vx, hy + 3 * s, 109 * s, 69 * s, 25 * s, INK)
        box(vx, hy - 7 * s, 98 * s, 37 * s, 17 * s, "#202d46")
        for side in (-1, 1):
            ex = vx + (side * 19 + p["eyes"][0] * f) * s
            ey = hy + (p["eyes"][1] - 1) * s
            box(ex, ey, 9 * s, max(2, 24 * p["blink"]) * s, 4 * s, light)
            if p["brow"]:
                line(
                    (ex - 8 * s, ey - 18 * s), (ex + 8 * s, ey - 18 * s + side * p["brow"] * s), 3 * s, light
                )
        mx, my = vx + 3 * f * s, hy + 21 * s
        mw, mh = SHAPES.get(p.get("viseme"), (17, 2 + 10 * p["mouth"]))
        if mh <= 2 and p.get("curve"):
            for side in (-1, 1):
                line((mx, my), (mx + side * 10 * s, my - p["curve"] * s), 3 * s, light)
        else:
            box(mx, my, mw * s, mh * s, min(mw, mh) * 0.45 * s, light)
            if p.get("viseme") in ("G", "H"):
                box(mx, my + 2 * s, mw * 0.64 * s, 2 * s, s, shade)
        oval(hx - 57 * f * s, hy + 3 * s, 17 * s, 24 * s, shade, INK, 3)
        oval(hx - 57 * f * s, hy + 3 * s, 10 * s, 15 * s, primary, INK)
        # Flexible neck wrap trails the head on the change of direction.
        tip = (sh[0] - 68 * f * s + p["lag"], sh[1] + 42 * s)
        if "scarf" not in p:
            line(sh, tip, 14 * s, shade)
        box(*sh, 100 * s, 23 * s, 9 * s, shade, INK, 3)
        limb(sh, j["elbow"], 26 * s, "#364962")
        oval(*sh, 21 * s, 21 * s, primary, INK, 3)
        oval(*sh, 11 * s, 11 * s, shade, INK)
        limb(j["elbow"], j["hand"], 25 * s, primary)
        oval(*j["elbow"], 12 * s, 12 * s, shade, INK, 3)
        oval(*j["elbow"], 5 * s, 5 * s, light)
        hands.append((j["hand"], s, primary, shade, p["curl"], f, p))
    for key, (x, y) in frame["props"].items():
        if objects and key in objects:
            tile(objects[key], (x, y), 86)
            continue
        box(x, y, 64, 76, 14, "#85cdcf", INK, 4)
        box(x, y, 53, 60, 11, "#ffe695")
        oval(x, y, 17, 22, "#fffcdc")
        for sign in (-1, 1):
            box(x, y + sign * 35, 70, 16, 6, "#38435a", INK, 3)
            box(x, y + sign * 35, 32, 4, 2, "#f4c870")
        box(x - 20, y - 4, 4, 35, 2, "#fffedc")
    for (x, y), s, c, b, curl, f, p in hands:
        if "hand" in p.get("fingers", {}):
            digits(p, "hand", c)
        elif curl < 1:
            for i, length in enumerate((17, 22, 19, 13)):
                start = (x + 9 * s * f, y + (i - 1.5) * 7 * s)
                end = (start[0] + length * f * s * (1 - curl), start[1] + curl * 7 * s)
                limb(start, end, 5 * s, c)
        box(x, y, 31 * s, 33 * s, 11 * s, b, INK, 3)
        for delta in (-7, 3):
            box(x, y + delta * s, 25 * s, 9 * s, 4 * s, c, INK, 1)
    for sprite, center, s, f in custom_hands:
        tile(sprite, center, 34 * s, face=f)
    return img.resize(size, 3) if img.size != tuple(size) else img


def render_sequence(frames, cast, temp, size, folder, take):
    from PIL import Image

    w, h = size
    scale = min(w / 960, h / 540)
    inner = (max(1, round(960 * scale)), max(1, round(540 * scale)))
    from tools.local_cut import inside

    dims = (max(960, inner[0]), max(540, inner[1]))
    skins, objects = artwork(folder, take)
    if take.get("background"):
        from PIL import ImageOps

        with Image.open(inside(folder, take["background"])) as plate:
            bg = ImageOps.fit(plate.convert("RGB"), dims)
    else:
        bg = stage(dims)
    for i, frame in enumerate(frames):
        picture = draw(frame, cast, bg, inner, skins, objects)
        if inner != (w, h):
            canvas = Image.new("RGB", (w, h))
            canvas.paste(picture, ((w - inner[0]) // 2, (h - inner[1]) // 2))
            picture = canvas
        picture.save(temp / f"{i:08}.png", compress_level=1)
