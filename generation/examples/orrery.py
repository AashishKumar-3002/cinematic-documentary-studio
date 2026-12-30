"""Build an original miniature brass orrery using Blender 4.x in background mode."""
from math import cos, pi, sin
from pathlib import Path
import sys
import bpy
from mathutils import Vector

dest = Path(sys.argv[sys.argv.index("--")+1]).absolute()
if dest.exists() or dest.suffix!=".blend":
    raise ValueError("Choose a new .blend output")
dest.parent.mkdir(parents=True,exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 24
scene.cycles.max_bounces = 3
scene.cycles.sample_clamp_indirect = 0.85
scene.cycles.sample_clamp_direct = 4.0
scene.cycles.blur_glossy = 1.0
scene.cycles.use_denoising = False
scene.render.resolution_percentage = 100
scene.render.resolution_x,scene.render.resolution_y = 800,500
scene.render.fps = 24
scene.frame_end = 49
scene.world = bpy.data.worlds.new("Night")
scene.world.color = (.009,.016,.034)


def material(name,color,metal,roughness):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    shader = m.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color,1)
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Roughness"].default_value = roughness
    return m


gold = material("Turned brass",(.85,.43,.105),.92,.24)
bright = material("Champagne",(.99,.72,.31),.83,.19)
ink = material("Midnight enamel",(.005,.034,.044),.58,.28)
stone = material("Slate",(.015,.029,.05),.16,.36)
jade = material("Ocean",(.013,.205,.19),.54,.21)
amber = material("Solar glass",(1,.31,.018),.4,.21)
sun = amber.node_tree.nodes.get("Principled BSDF")
sun.inputs["Emission Color"].default_value=(1,.33,.043,1)
sun.inputs["Emission Strength"].default_value=2.5


def finish(m,parent=None):
    obj = bpy.context.object
    obj.parent = parent
    obj.data.materials.append(m)
    for f in obj.data.polygons:
        f.use_smooth = True
    return obj


def ring(r,w,m,z=0,parent=None):
    bpy.ops.mesh.primitive_torus_add(major_radius=r,minor_radius=w,major_segments=128,
                                   minor_segments=12,location=(0,0,z))
    return finish(m,parent)


def bead(p,r,m,parent=None):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=40,ring_count=24,radius=r,location=p)
    return finish(m,parent)


def base(r,h,z,m):
    bpy.ops.mesh.primitive_cylinder_add(vertices=128,radius=r,depth=h,location=(0,0,z))
    obj = finish(m)
    bevel = obj.modifiers.new("Polished edge","BEVEL")
    bevel.width,bevel.segments=.012,3
    return obj


def aim(obj,at):
    obj.rotation_euler=(Vector(at)-obj.location).to_track_quat("-Z","Y").to_euler()


def light(pos,target,power,w,h,color):
    bpy.ops.object.light_add(type="AREA",location=pos)
    obj = bpy.context.object
    obj.data.shape = "RECTANGLE"
    obj.data.energy,obj.data.size,obj.data.size_y,obj.data.color=power,w,h,color
    aim(obj,target)


base(200,.1,-.07,stone)
for r,h,z,m in [(1.23,.16,.08,ink),(1.24,.035,.14,gold),(1.14,.06,.19,ink),
                (.8,.055,.22,gold),(.75,.045,.26,ink),(.31,.15,.32,gold),(.24,.15,.43,ink),
                (.175,.1,.53,bright),(.074,1.6,1.33,gold)]:
    base(r,h,z,m)
for r in (.35,.51,.64,.88,1.12):
    ring(r,.009,bright,.285 if r<.7 else .225)
for i in range(48):
    a = pi*i/24
    bead((cos(a),sin(a),.226),.027 if i%4==0 else .014,bright)
for i in range(7):
    ring(.16-i*.013,.014,gold,.57+i*.04)
for i in range(4):
    ring(3.6+i*.33,.009,gold,.002)
center = (0,0,2.16)
bead(center,.36,amber)
for i in range(5):
    h = (i-2)*.116
    ring((.36**2-h**2)**.5,.006,gold,2.16+h)
for i,(r,angle,speed) in enumerate([(1.48,1.57,0),(1.32,1.07,.5),(1.14,.47,-1.3),
                                     (.94,-.32,1.8),(.73,-.85,-2.4)]):
    bpy.ops.object.empty_add(type="PLAIN_AXES",location=center)
    pivot = bpy.context.object
    pivot.rotation_euler.x = angle
    ring(r,.039 if not i else .023,gold,0,pivot)
    ring(r-.067,.008,bright,0,pivot)
    for j in range(12):
        a = j*pi/6
        bead((r*cos(a),r*sin(a),0),.032,bright,pivot)
    if i:
        bpy.ops.object.empty_add(type="PLAIN_AXES")
        orbit = bpy.context.object
        orbit.parent = pivot
        bead((r,0,0),.12 if i!=2 else .225,jade if i==2 else bright,orbit)
        if i==2:
            halo = ring(.28,.012,bright,0,orbit)
            halo.location.x=r
            halo.rotation_euler.y=.48
        for frame,step in [(1,0),(49,1)]:
            orbit.rotation_euler.z = [.0,2.9,.44,4.8,2.2][i]+speed*step
            orbit.keyframe_insert(data_path="rotation_euler",frame=frame)
            pivot.rotation_euler.z=step*speed*.43
            pivot.keyframe_insert(data_path="rotation_euler",frame=frame)
bead((0,0,3.65),.095,bright)
light((-3,-3,6),center,470,4,1.3,(1,.8,.51))
light((3,2.5,4.5),center,660,2,4,(.35,.7,1))
light((-3,4,3),center,310,.6,3,(1,.46,.14))
light((2,-4,1.8),center,140,.45,2.8,(1,.88,.7))
bpy.ops.object.camera_add()
cam = scene.camera = bpy.context.object
cam.data.lens = 55
cam.data.dof.use_dof = True
cam.data.dof.aperture_fstop = .75
for frame in range(1,50):
    u = (frame-1)/48
    a = -.52+.88*u
    r = 11.2-1.0*u
    cam.location=(r*sin(a),-r*cos(a),5.55-1.7*u)
    aim(cam,(0,0,1.76+.06*u))
    cam.data.dof.focus_distance=(Vector(center)-cam.location).length
    cam.keyframe_insert(data_path="location",frame=frame)
    cam.keyframe_insert(data_path="rotation_euler",frame=frame)
    cam.data.keyframe_insert(data_path="dof.focus_distance",frame=frame)
scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=str(dest))
