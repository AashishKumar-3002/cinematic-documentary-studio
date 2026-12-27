"""Build and render a small Blender setup check for the hidden reflection."""

import os
from pathlib import Path

import bpy
from mathutils import Vector


def material(name, color, *, metal=0, roughness=0.65):
    surface = bpy.data.materials.new(name)
    surface.diffuse_color = (*color, 1)
    surface.use_nodes = True
    shader = surface.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Roughness"].default_value = roughness
    return surface


def block(name, center, size, surface, bevel=0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=center)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(surface)
    if bevel:
        modifier = obj.modifiers.new("Rounded corners", "BEVEL")
        modifier.width = bevel
        modifier.segments = 3
        obj.modifiers.new("Face normals", "WEIGHTED_NORMAL")
    return obj


def area_light(name, position, target, color, power, size):
    data = bpy.data.lights.new(name, type="AREA")
    data.color = color
    data.energy = power
    data.shape = "DISK"
    data.size = size
    lamp = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(lamp)
    lamp.location = position
    lamp.rotation_euler = (Vector(target) - lamp.location).to_track_quat("-Z", "Y").to_euler()
    lamp.visible_glossy = False


def build(output):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 16
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 640, 360
    scene.render.resolution_percentage = 100
    scene.render.fps = 24
    scene.frame_end = 480
    scene.render.image_settings.file_format = "PNG"

    wall = material("Painted navy panel", (0.035, 0.07, 0.105))
    trim = material("Dark rubber window seal", (0.022, 0.028, 0.037))
    fabric = material("Petrol blue fabric", (0.045, 0.18, 0.22))
    glass = material("Reflection test pane", (0.50, 0.68, 0.8), metal=1, roughness=0.01)
    silhouette = material("Figure proxy", (0.14, 0.22, 0.30))

    block("Bus side", (0, 0.18, 1.65), (8, 0.24, 3.35), wall)
    block("Window seal", (0, 0.005, 2.18), (3.35, 0.23, 1.75), trim, 0.09)
    block("Side window", (0, -0.132, 2.18), (3.16, 0.08, 1.56), glass, 0.045)
    block("Floor", (0, -2.7, 0), (8, 6, 0.15), trim)
    block("Seat cushion", (0.9, -0.86, 0.56), (0.94, 0.86, 0.18), fabric, 0.08)
    block("Seat back", (1.29, -0.86, 0.99), (0.18, 0.86, 0.88), fabric, 0.08)
    block("Seat post", (0.9, -0.86, 0.3), (0.19, 0.22, 0.45), trim)

    figure = block("Figure body proxy", (-0.6, -2.2, 1.34), (0.66, 0.28, 1.06), silhouette, 0.11)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.24, location=(-0.6, -2.2, 2.1))
    head = bpy.context.object
    head.name = "Figure head proxy"
    head.data.materials.append(silhouette)
    for poly in head.data.polygons:
        poly.use_smooth = True
    for obj in (figure, head):
        obj.visible_camera = False
        obj.visible_shadow = False
        obj.hide_render = True
        obj.keyframe_insert(data_path="hide_render", frame=1)
        obj.hide_render = False
        obj.keyframe_insert(data_path="hide_render", frame=289)

    area_light("Overhead practical", (1.55, -2, 3.1), (0.7, -0.6, 0.8), (1, 0.61, 0.37), 120, 1.8)
    area_light("Night fill", (-2, -2.5, 2.6), (0.5, 0, 1.4), (0.37, 0.65, 1), 140, 2.6)
    area_light("Reflection edge", (-1.3, -1.0, 2.75), (-0.6, -2.2, 1.7), (0.43, 0.75, 1), 95, 0.8)

    bpy.ops.object.camera_add(location=(1.65, -5.1, 1.88))
    camera = bpy.context.object
    camera.name = "Window proof camera"
    camera.rotation_euler = (Vector((0.13, -0.1, 1.65)) - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera.data.lens = 43
    scene.camera = camera

    scene.frame_set(1)
    scene.render.filepath = "//frames/"
    bpy.ops.wm.save_as_mainfile(filepath=str(output / "window-proof.blend"))
    for frame, name in ((1, "before"), (289, "reveal")):
        scene.frame_set(frame)
        scene.render.filepath = str(output / f"{name}.png")
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    output = Path(os.environ["EMPTY_SEAT_OUTPUT"]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    build(output)
