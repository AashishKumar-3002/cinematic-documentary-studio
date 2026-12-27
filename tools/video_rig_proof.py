"""Blender background fixture. Run with tools/video_local.py proof."""
import math
import os
from pathlib import Path
import bpy
from mathutils import Vector

out = Path(os.environ["RUSHES_PROOF_DIR"])
out.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 4
scene.cycles.device = "CPU"
scene.render.resolution_x, scene.render.resolution_y = 384, 256
scene.render.resolution_percentage = 100
scene.render.fps = 12
scene.frame_end = 24
scene.world = bpy.data.worlds.new("Studio")
scene.world.use_nodes = True
world = scene.world.node_tree
hdr = Path(os.environ["RUSHES_HDR"])
if hdr.is_file():
    light = world.nodes.new("ShaderNodeTexEnvironment")
    light.image = bpy.data.images.load(str(hdr))
    world.links.new(light.outputs["Color"], world.nodes["Background"].inputs["Color"])
world.nodes["Background"].inputs["Strength"].default_value = 0.4
rig_data = bpy.data.armatures.new("Two-link armature")
rig = bpy.data.objects.new("Desk lamp", rig_data)
scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
rig.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
base = rig_data.edit_bones.new("stem")
base.head, base.tail = (0,0,0.2),(0,0,1.1)
joint = rig_data.edit_bones.new("head")
joint.head, joint.tail, joint.parent = base.tail,(0.65,0,1.55),base
joint.use_connect = True
bpy.ops.object.mode_set(mode="OBJECT")


def body(name, location, scale, color, bone=None):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, location=location)
    obj=bpy.context.object
    obj.name=name
    obj.scale=scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    material=bpy.data.materials.new(name)
    material.diffuse_color=(*color,1)
    obj.data.materials.append(material)
    for face in obj.data.polygons:
        face.use_smooth=True
    if bone:
        group=obj.vertex_groups.new(name=bone)
        group.add(list(range(len(obj.data.vertices))),1.0,"REPLACE")
        mod=obj.modifiers.new("Armature","ARMATURE")
        mod.object=rig
        obj.parent=rig
    return obj


body("Foot",(0,0,.14),(.44,.44,.14),(.15,.19,.22))
body("Stem",(0,0,.68),(.075,.075,.52),(.24,.29,.31),"stem")
body("Pivot",(0,0,1.1),(.13,.13,.13),(.8,.28,.05),"stem")
arm=body("Boom",(.325,0,1.325),(.07,.07,.41),(.24,.29,.31),"head")
arm.rotation_euler.y=math.atan2(.65,.45)
body("Shade",(.67,0,1.55),(.32,.29,.18),(.8,.28,.05),"head")
body("Reflector",(.67,0,1.46),(.29,.25,.08),(.93,.78,.54),"head")
bone=rig.pose.bones["head"]
bone.rotation_mode="XYZ"
for frame,angle in [(1,0),(9,.48),(17,-.18),(24,0)]:
    bone.rotation_euler.z=angle
    bone.keyframe_insert(data_path="rotation_euler",frame=frame)
scene.frame_set(1)
bpy.ops.export_scene.gltf(filepath=str(out/"desk-lamp.glb"),export_animations=True)
bpy.ops.mesh.primitive_plane_add(size=200)
floor=bpy.context.object
m=bpy.data.materials.new("Slate")
m.diffuse_color=(.13,.16,.18,1)
floor.data.materials.append(m)
bpy.ops.object.camera_add(location=(2.8,-4.6,2.25))
camera=bpy.context.object
camera.rotation_euler=(Vector((.23,0,.83))-camera.location).to_track_quat("-Z","Y").to_euler()
camera.data.lens=68
scene.camera=camera
bpy.ops.object.light_add(type="AREA",location=(-2,-3,4))
key=bpy.context.object
key.data.energy=450
key.data.shape="DISK"
key.data.size=3
key.rotation_euler=(-key.location).to_track_quat("-Z","Y").to_euler()
scene.render.image_settings.file_format="PNG"
scene.render.filepath=str(out/"frames"/"shot-")
bpy.ops.wm.save_as_mainfile(filepath=str(out/"desk-lamp.blend"))
bpy.ops.render.render(animation=True)
