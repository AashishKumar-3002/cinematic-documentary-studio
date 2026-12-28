"""Blender-only worker. Bake solved poses onto a rigid segmented skeleton."""

import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector

source, output = sys.argv[sys.argv.index("--") + 1 :]
data = json.loads(Path(source).read_text(encoding="utf8"))
frames = data["frames"]
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = round(data["fps"])
scene.render.fps_base = scene.render.fps / data["fps"]
scene.frame_end = len(frames)
scene.render.engine = "CYCLES"
scene.cycles.samples = 3
scene.cycles.use_denoising = False
scene.render.resolution_x, scene.render.resolution_y = data["size"]
scene.render.resolution_percentage = 100
scene.world = bpy.data.worlds.new("Stage")
scene.world.color = (0.10, 0.13, 0.22)


def point(xy, depth=0):
    return Vector(((xy[0] - 480) / 100, depth, (455 - xy[1]) / 100))


def piece(label, loc, dimensions, color, parent=None, bone=None):
    bpy.ops.mesh.primitive_cube_add(location=loc)
    obj = bpy.context.object
    obj.name = label
    obj.dimensions = dimensions
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    bevel = obj.modifiers.new("Round", "BEVEL")
    bevel.width = min(dimensions) * 0.34
    bevel.segments = 3
    mat = bpy.data.materials.get(color) or bpy.data.materials.new(color)
    mat.diffuse_color = (*[(int(color[i : i + 2], 16) / 255) ** 2.2 for i in (1, 3, 5)], 1)
    obj.data.materials.append(mat)
    if parent:
        matrix = obj.matrix_world.copy()
        obj.parent = parent
        obj.parent_type = "BONE"
        obj.parent_bone = bone
        obj.matrix_world = matrix
    return obj


dark = "#233456"
for name, pose in frames[0]["actors"].items():
    s = pose["scale"]
    skin = data["cast"][name]
    shell = skin.get("shell", "#ff9552")
    bones = [("body", "hip", "shoulder", 0, None), ("head", "shoulder", "head", 0, "body")]
    for side, depth, elbow, wrist in (("near", -0.22, "elbow", "hand"), ("far", 0.22, "rear", "back")):
        bones.extend(
            [
                (elbow, "shoulder", elbow, depth, "body"),
                (wrist, elbow, wrist, depth, elbow),
                (side + "Knee", side + "Hip", side + "Knee", depth, "body"),
                (side + "Foot", side + "Knee", side + "Foot", depth, side + "Knee"),
            ]
        )
    skeleton = bpy.data.armatures.new(name)
    rig = bpy.data.objects.new(name, skeleton)
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for key, a, b, z, parent in bones:
        bone = skeleton.edit_bones.new(key)
        bone.head, bone.tail = (point(pose["joints"][i], z) for i in (a, b))
        if parent:
            bone.parent = skeleton.edit_bones[parent]
            bone.inherit_scale = "NONE"
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()
    for key, a, b, z, parent in bones:
        bone = skeleton.bones[key]
        w = (0.52 if key == "body" else 0.18) * s
        obj = piece(
            key,
            (bone.head_local + bone.tail_local) / 2,
            (w, bone.length, w),
            shell if key in ("body", "hand", "back") or key.endswith("Foot") else dark,
            rig,
            key,
        )
        mat = bone.matrix_local.copy()
        mat.translation = (bone.head_local + bone.tail_local) / 2
        obj.matrix_world = mat
        if key in ("hand", "back"):
            piece("Grip", bone.tail_local, (0.29 * s,) * 3, shell, rig, key)
    h = point(pose["joints"]["head"])
    piece("Helmet", h, (1.34 * s, 0.72 * s, 1.02 * s), shell, rig, "head")
    piece(
        "Visor",
        h + Vector((0.14 * s * pose["face"], -0.35 * s, 0)),
        (0.96 * s, 0.13 * s, 0.58 * s),
        dark,
        rig,
        "head",
    )
    for sign in (-1, 1):
        piece(
            "Lens",
            h + Vector(((0.14 * pose["face"] + sign * 0.18) * s, -0.43 * s, 0)),
            (0.08 * s, 0.05 * s, 0.19 * s),
            "#fff3ae",
            rig,
            "head",
        )
    boots = {
        key: piece(key, (0, 0, 0), (0.52 * s, 0.32 * s, 0.27 * s), shell) for key in ("nearFoot", "farFoot")
    }
    for i, frame in enumerate(frames):
        joints = frame["actors"][name]["joints"]
        for key, boot in boots.items():
            boot.location = point(joints[key], -0.22 if key == "nearFoot" else 0.22)
            boot.location.x += 0.07 * s * pose["face"]
            boot.location.z -= 0.05 * s
            boot.keyframe_insert(data_path="location", frame=i + 1)
        for key, a, b, z, parent in bones:
            start, end = point(joints[a], z), point(joints[b], z)
            pb = rig.pose.bones[key]
            delta = (pb.bone.tail_local - pb.bone.head_local).rotation_difference(end - start)
            mat = delta.to_matrix().to_4x4() @ pb.bone.matrix_local
            mat.translation = start
            pb.matrix = mat
            pb.scale = (1, (end - start).length / pb.bone.length, 1)
            for prop in ("location", "rotation_quaternion", "scale"):
                pb.keyframe_insert(data_path=prop, frame=i + 1)
            bpy.context.view_layer.update()

    # Validate the evaluated rig, not just its input keyframes.
    for i, frame in enumerate(frames):
        scene.frame_set(i + 1)
        positions = frame["actors"][name]["joints"]
        for key, a, b, z, parent in bones:
            pb = rig.pose.bones[key]
            if (pb.head - point(positions[a], z)).length > 0.002 or (
                pb.tail - point(positions[b], z)
            ).length > 0.002:
                raise ValueError(f"Rig drift on {name}/{key} at frame {i}")

for name in frames[0]["props"]:
    prop = piece(name, (0, 0, 0), (0.57, 0.38, 0.71), "#ffcf54")
    for i, frame in enumerate(frames):
        prop.location = point(frame["props"][name], -0.22)
        prop.keyframe_insert(data_path="location", frame=i + 1)

piece("Floor", (0, 0, -0.08), (24, 16, 0.15), "#334575")
bpy.ops.object.camera_add(location=(0, -12, 1.85), rotation=(1.5707963, 0, 0))
scene.camera = bpy.context.object
scene.camera.data.type = "ORTHO"
scene.camera.data.ortho_scale = 9.6
bpy.ops.object.light_add(type="AREA", location=(-2, -4, 6), rotation=(0.65, 0, 0))
bpy.context.object.data.energy = 750
bpy.context.object.data.shape = "DISK"
bpy.context.object.data.size = 5
scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=output)
