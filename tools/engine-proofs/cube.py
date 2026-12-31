"""Run inside Blender to write a small moving scene to the smoke-test directory."""
from pathlib import Path
import bpy

scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 1
scene.cycles.use_denoising = False
scene.render.resolution_x = 320
scene.render.resolution_y = 180
scene.render.resolution_percentage = 100
cube = bpy.data.objects["Cube"]
for frame, x in [(1, -2), (12, 2)]:
    cube.location.x = x
    cube.keyframe_insert(data_path="location", frame=frame)
bpy.ops.wm.save_as_mainfile(filepath=str(Path.cwd() / "cube.blend"))
