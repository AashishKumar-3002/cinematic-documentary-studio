"""World-space camera paths and perspective projection. Coordinates are Y-up."""
import math
import numpy as np

MOVES = ("locked","push-in","pull-back","track","orbit","crane","handheld","pan-left","pan-right")


def path(move, u, radius=1.0):
    if move not in MOVES or not 0 <= u <= 1 or radius <= 0:
        raise ValueError("Invalid camera path")
    ease = u*u*(3-2*u)
    x = y = z = yaw = 0.
    if move == "orbit":
        yaw = (ease-.5)*.7
        x,z = math.sin(yaw),1-math.cos(yaw)
    elif move == "crane":
        y,z = .35*ease,.18*ease
    elif move == "track":
        x = .3*(u-.5)
    elif move in ("push-in","pull-back"):
        z = .24*(ease if move=="push-in" else 1-ease)
    elif move.startswith("pan-"):
        yaw = (.5-ease)*(.45 if move=="pan-right" else -.45)
    elif move == "handheld":
        x,y = .007*math.sin(13*u)+.001*math.sin(41*u),.006*math.sin(17*u)
    return x*radius,y*radius,z*radius,yaw


def project(points, eye, target, lens, size):
    """Project an array of vertices. Nonpositive depth is behind the camera."""
    front = np.subtract(target,eye,dtype=float)
    side = np.cross([0,1,0],front)
    if np.linalg.norm(side) < 1e-8 or not 1 <= lens <= 999:
        raise ValueError("Invalid projection")
    front /= np.linalg.norm(front)
    side /= np.linalg.norm(side)
    view = (np.asarray(points)-eye) @ np.array([side,np.cross(side,front),front]).T
    pixels = size[0]*lens/36
    view[...,:2] *= pixels/np.maximum(view[...,2:],1.e-5)
    view[...,:2] += np.array(size)/2
    return view
