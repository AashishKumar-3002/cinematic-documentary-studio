"""Blender worker for static, upright GLB humanoids facing -Y in a T-pose."""

import sys
import math
import bpy
from mathutils import Vector
from mathutils.geometry import intersect_point_line

source, target, *extra = sys.argv[sys.argv.index("--") + 1 :]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=source)
objects = list(bpy.context.scene.objects)
if any(o.type == "ARMATURE" for o in objects):
    raise ValueError("Input already contains a rig.")
meshes = [o for o in objects if o.type == "MESH" and len(o.data.vertices)]
if not meshes:
    raise ValueError("No mesh in GLB.")
bounds = [o.matrix_world @ Vector(p) for o in meshes for p in o.bound_box]
lo, hi = [Vector([fn(p[i] for p in bounds) for i in range(3)]) for fn in (min, max)]
width, depth, height = hi - lo
if not height or not 0.65 < width / height < 1.55 or depth > height * 0.55:
    raise ValueError("Use an isolated upright humanoid in a T-pose.")


def pos(x, z, y=0):
    return Vector(((lo.x + hi.x) / 2 + x * width, (lo.y + hi.y) / 2 + y * depth, lo.z + z * height))


skeleton = bpy.data.armatures.new("Biped")
rig = bpy.data.objects.new("Biped", skeleton)
bpy.context.scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
rig.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")


def bone(name, start, end, parent=None):
    b = skeleton.edit_bones.new(name)
    b.head, b.tail = start, end
    if parent:
        b.parent = skeleton.edit_bones[parent]


bone("pelvis", pos(0, 0.47), pos(0, 0.56))
bone("spine", pos(0, 0.56), pos(0, 0.79), "pelvis")
bone("neck", pos(0, 0.79), pos(0, 0.87), "spine")
bone("head", pos(0, 0.87), pos(0, 1), "neck")
for side, sign in ((".L", 1), (".R", -1)):

    def limb(x, z, y=0):
        return pos(x * sign, z, y)

    bone("clavicle" + side, pos(0, 0.79), limb(0.105, 0.79), "spine")
    bone("arm" + side, limb(0.105, 0.79), limb(0.265, 0.79), "clavicle" + side)
    bone("forearm" + side, limb(0.265, 0.79), limb(0.425, 0.79), "arm" + side)
    bone("hand" + side, limb(0.425, 0.79), limb(0.495, 0.79), "forearm" + side)
    bone("thigh" + side, limb(0.055, 0.5), limb(0.063, 0.28), "pelvis")
    bone("shin" + side, limb(0.063, 0.28), limb(0.065, 0.055), "thigh" + side)
    bone("foot" + side, limb(0.065, 0.055), limb(0.065, 0.025, -0.42), "shin" + side)
bpy.ops.object.mode_set(mode="OBJECT")
bones = [(b.name, b.head_local.copy(), b.tail_local.copy()) for b in skeleton.bones]


def distance(v, a, b):
    _, factor = intersect_point_line(v, a, b)
    return (v - a.lerp(b, max(0, min(1, factor)))).length_squared


for mesh in meshes:
    if mesh.data.users > 1:
        mesh.data = mesh.data.copy()
    groups = {name: mesh.vertex_groups.new(name=name) for name, _, _ in bones}
    for vertex in mesh.data.vertices:
        v = mesh.matrix_world @ vertex.co
        nearest = sorted((distance(v, a, b), name) for name, a, b in bones)[:4]
        weights = [math.exp(-(d - nearest[0][0]) / (0.0013 * height**2)) for d, _ in nearest]
        total = sum(weights)
        for (_, name), w in zip(nearest, weights):
            if w:
                groups[name].add([vertex.index], w / total, "REPLACE")
    modifier = mesh.modifiers.new("Biped", "ARMATURE")
    modifier.object = rig
    modifier.use_deform_preserve_volume = True

if extra:
    import json
    from pathlib import Path

    data = json.loads(Path(extra[0]).read_text(encoding="utf8"))
    scene = bpy.context.scene
    scene.frame_end = len(data["frames"])
    scene.render.fps = round(data["fps"])
    scene.render.fps_base = scene.render.fps / data["fps"]
    pairs = [("spine", "hip", "shoulder"), ("head", "shoulder", "head")]
    for suffix, side, elbow, wrist in ((".L", "near", "elbow", "hand"), (".R", "far", "rear", "back")):
        pairs.extend(
            [
                ("arm" + suffix, "shoulder", elbow),
                ("forearm" + suffix, elbow, wrist),
                ("thigh" + suffix, side + "Hip", side + "Knee"),
                ("shin" + suffix, side + "Knee", side + "Foot"),
            ]
        )
    x0, y0 = data["frames"][0]["hip"]
    for frame, j in enumerate(data["frames"], 1):
        root = rig.pose.bones["pelvis"]
        root.location = root.bone.matrix_local.to_3x3().inverted() @ (
            Vector((j["hip"][0] - x0, 0, y0 - j["hip"][1])) * (height / 340)
        )
        root.keyframe_insert(data_path="location", frame=frame)
        bpy.context.view_layer.update()
        axes = data["directions"][frame-1] if data.get("directions") else None
        if axes:
            from mathutils import Quaternion
            axis = axes["pelvis"]
            yaw = Quaternion((0,0,1), math.atan2(axis[1],axis[0]))
            basis = root.bone.matrix_local.to_quaternion()
            q = basis.inverted() @ yaw @ basis
            if q.dot(root.rotation_quaternion) < 0:
                q.negate()
            root.rotation_quaternion = q
            root.keyframe_insert(data_path="rotation_quaternion", frame=frame)
            bpy.context.view_layer.update()
            # Parent-first order is required to compute the new local axes.
            active = [(name, None, None) for name in axes if name != "pelvis"]
            active.sort(key=lambda row: len(rig.pose.bones[row[0]].parent_recursive))
        else:
            active = pairs
        for key, a, b in active:
            pb = rig.pose.bones[key]
            direction = Vector(axes[key]) if axes else Vector((j[b][0] - j[a][0], 0, j[a][1] - j[b][1]))
            rest = pb.bone.matrix_local
            if pb.parent:
                rest = pb.parent.matrix @ pb.parent.bone.matrix_local.inverted() @ rest
            local = rest.to_3x3().inverted() @ direction
            rotation = Vector((0, 1, 0)).rotation_difference(local)
            if pb.rotation_quaternion.dot(rotation) < 0:
                rotation.negate()
            pb.rotation_quaternion = rotation
            pb.keyframe_insert(data_path="rotation_quaternion", frame=frame)
            bpy.context.view_layer.update()
        if axes:
            for key, _, _ in active:
                pb = rig.pose.bones[key]
                if (pb.tail-pb.head).normalized().dot(Vector(axes[key])) < .999:
                    raise ValueError(f"Retargeting drift at {key}, frame {frame}")
    scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=target)
