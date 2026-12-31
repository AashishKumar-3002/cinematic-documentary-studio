"""Depth-aware retargeting of single-performer pose tracks to the Studio humanoid."""
import math

from tools.character_motion import sample, validate_keys
from tools.director import check

# World pose landmarks are hip-relative. Convert (right, down, away) to
# Blender (right, away, up). Scene translation is handled separately.
LANDMARKS = (7, 8, 11, 12, 13, 14, 15, 16, 19, 20, 23, 24, 25, 26, 27, 28, 31, 32)


def capture(result, index):
    check(result.pose_world_landmarks, f"No world pose at frame {index}.")
    points = result.pose_world_landmarks[0]
    check(len(points) == 33, "Expected 33 world landmarks.")
    values = []
    for k in LANDMARKS:
        p = points[k]
        check((result.pose_landmarks[0][k].visibility or 0) >= .35,
              f"World landmark {k} occluded at frame {index}.")
        values.extend(round(v, 6) for v in (p.x, p.z, -p.y))
    return values


def directions(keys, count, fps):
    """Match bone directions, leaving bone lengths and skin weights on the destination rig."""
    validate_keys(keys, count, 3 * len(LANDMARKS), "worldPose")
    check(keys[0][0] == 0 and keys[-1][0] == count-1, "World pose must cover the shot.")

    def midpoint(a, b):
        return [(x+y)*.5 for x,y in zip(a,b)]

    def unit(a, b):
        length = math.dist(a, b)
        check(length > 1e-5, f"Degenerate bone in world pose at frame {t}.")
        return [(y-x)/length for x,y in zip(a,b)]

    output = []
    alpha = 1 - math.exp(-32 / float(fps))
    for t in range(count):
        values = sample(keys, t)
        p = {k: values[i*3:i*3+3] for i,k in enumerate(LANDMARKS)}
        hip = midpoint(p[23], p[24])
        shoulder = midpoint(p[11], p[12])
        neck = unit(shoulder, midpoint(p[7], p[8]))
        # Use the two hips to determine pelvis yaw independently of chest motion.
        lateral = unit(p[24], p[23])
        check(math.hypot(*lateral[:2]) > .1, f"Ambiguous pelvis at frame {t}.")
        row = dict(spine=unit(hip, shoulder), neck=neck, head=neck, pelvis=lateral)
        for i, suffix in enumerate((".L", ".R")):
            row["clavicle"+suffix] = unit(shoulder, p[11+i])
            for bone, a, b in (("arm",11,13), ("forearm",13,15), ("hand",15,19),
                               ("thigh",23,25), ("shin",25,27), ("foot",27,31)):
                row[bone+suffix] = unit(p[a+i], p[b+i])
        if output:
            for name, axis in row.items():
                prev = output[-1][name]
                row[name] = unit([0,0,0], [x + (y-x)*alpha for x,y in zip(prev,axis)])
        output.append(row)
    return output
