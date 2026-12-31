"""Optional planar controls. World-space contacts are solved after character motion."""
import math

from tools.director import check
from tools.character_motion import sample, validate_keys, joint


def interval(item, count):
    a, b = item.get("from", 0), item.get("to", count-1)
    check(type(a) is int and type(b) is int and 0 <= a <= b < count, "Invalid contact interval.")
    return a, b


def chain(base, old, scale, face, wind, fps, hair):
    """Damped inertial chain, with length projection and a back-facing wind."""
    length, links = (9, 7) if hair else (14, 9)
    length *= scale
    anchor = [base[0] - (22 if hair else 0)*face*scale, base[1] - (12 if hair else 0)*scale]
    if old is None:
        pts = [[anchor[0]-face*i*length*.8, anchor[1]+i*length*.6] for i in range(links+1)]
        old = pts, pts
    points, prior = old
    steps = max(1, math.ceil(96 / fps))
    dt = 1 / (fps * steps)
    start = points[0]
    for step in range(steps):
        tip = [x + (y-x)*(step+1)/steps for x,y in zip(start, anchor)]
        new = [tip]
        angle = 0.
        for i in range(1, links+1):
            acc = (-face*(360 + wind*(800 if hair else 1200)), 540)
            raw = [a + (a-b)*math.exp(-14*dt) + g*scale*dt*dt
                   for a,b,g in zip(points[i], prior[i], acc)]
            delta = [x-y for x,y in zip(raw, new[-1])]
            # Bound curvature in the actor's local frame. A tight turn of
            # the root must not fold the free end back through the neck.
            desired = math.atan2(delta[1], -face*delta[0])
            bend = .95 if i == 1 else .24
            angle += max(-bend, min(bend, desired-angle))
            angle = max(-1.25,min(1.42,angle))
            new.append([new[-1][0]-face*length*math.cos(angle),
                        new[-1][1]+length*math.sin(angle)])
        prior, points = points, new
    return points, prior


def animate(actor, poses, fps):
    count = len(poses)
    wind = actor.get("wind")
    if wind is not None:
        validate_keys(wind, count, 1, "wind")
        check(all(abs(k[1]) <= 4 for k in wind), "Use wind between -4 and 4.")
    fingers = actor.get("fingers", {})
    check(isinstance(fingers, dict) and fingers.keys() <= {"hand", "back"}, "Use hand or back fingers.")
    for key, keys in fingers.items():
        validate_keys(keys, count, 5, key+" fingers")
        check(all(0 <= v <= 1 for row in keys for v in row[1:]), "Finger curls run from zero to one.")
    plants = actor.get("plants", [])
    check(isinstance(plants, list), "Use a list of plants.")
    used = set()
    for spec in plants:
        check(isinstance(spec, dict) and set(spec) <= {"foot","from","to","blend"}
              and spec.get("foot") in ("near","far"), "Select a near or far foot.")
        a, b = interval(spec, count)
        side, blend = spec["foot"], spec.get("blend", 4)
        check(type(blend) is int and blend >= 0, "Invalid foot blend.")
        target = poses[a]["joints"][side+"Foot"][:]
        for t in range(max(0,a-max(1,blend)+1), min(count,b+blend) if blend else b+1):
            check((side,t) not in used, f"Overlapping plants at frame {t}.")
            used.add((side,t))
            p = poses[t]
            j, s = p["joints"], p["scale"]
            k = 1 - max(a-t,t-b,0)/max(1,blend)
            k = k*k*(3-2*k)
            v = j[side+"Foot"]
            v[:] = [x+(y-x)*k for x,y in zip(v,target)]
            j[side+"Knee"] = joint(j[side+"Hip"], v, 66*s, 65*s, -p["face"])
    chains = {}
    for t, p in enumerate(poses):
        if fingers:
            p["fingers"] = {key:sample(keys,t) for key,keys in fingers.items()}
        if wind is not None:
            for kind, node in (("hair","head"),("scarf","shoulder")):
                chains[kind] = chain(p["joints"][node], chains.get(kind), p["scale"], p["face"],
                                     sample(wind,t)[0], fps, kind == "hair")
                p[kind] = chains[kind][0]


def point(frame, ref):
    check(isinstance(ref, list) and len(ref)==2 and all(isinstance(x,str) for x in ref),
          "Use [actor, joint] or [props, name].")
    actor, key = ref
    nodes = frame["props"] if actor == "props" else frame["actors"].get(actor,{}).get("joints",{})
    check(key in nodes, f"Unknown contact target {ref}.")
    return nodes[key]


def constraints(scene, frames):
    """Pairwise collision clearance and contact windows in stage pixels."""
    rules = scene.get("contacts", [])
    check(isinstance(rules,list), "Use a contacts array.")
    for spec in rules:
        check(isinstance(spec,dict) and set(spec) <= {"a","b","min","max","from","to"}
              and ("min" in spec or "max" in spec), "Set contact min or max distance.")
        start, end = interval(spec, len(frames))
        for key in ("min","max"):
            if key in spec:
                v = spec[key]
                check(type(v) in (int,float) and math.isfinite(v) and v >= 0, "Invalid contact distance.")
        lo, hi = spec.get("min",0), spec.get("max",math.inf)
        check(lo <= hi and spec.get("a") != spec.get("b"), "Invalid contact pair or range.")
        for t in range(start,end+1):
            d = math.dist(point(frames[t],spec.get("a")), point(frames[t],spec.get("b")))
            check(lo-1e-6 <= d <= hi+1e-6,
                  f"Contact {spec['a']} to {spec['b']} at frame {t}: {d:.2f}px outside {lo}..{hi}.")
