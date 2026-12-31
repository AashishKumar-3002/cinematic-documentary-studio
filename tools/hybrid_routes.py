"""Choose a source, renderer and conditioning method separately for every beat."""
from pathlib import Path
import shutil
import tempfile

from tools import local_cut, shot_engines, video_catalog, video_registry, video_scene
from tools.director import check
from tools.video_characters import digest


def numbered(values, count):
    result = {}
    for pair in values:
        number, sep, name = pair.partition("=")
        check(sep and number.isdecimal() and 1<=int(number)<=count and name.strip(),
              "Specify N=FILE with an existing beat number starting at 1")
        index = int(number)
        check(index not in result, f"Duplicate input for beat {index}")
        path = Path(name).expanduser().resolve()
        check(path.is_file(), f"Missing input {path}")
        result[index] = path
    return result


def capacity(hw):
    # Ranking uses physical capacity. The execution probe handles live pressure.
    apple = hw["os"]=="Darwin" and hw["arch"]=="arm64"
    vram = max((g.get("total_mb",0) for g in hw["gpu"]),default=0)
    return dict(device="mps" if apple else "cuda" if vram else "cpu",os=hw["os"],
                arch=hw["arch"],ram_mib=hw["ram_mb"] or 0,vram_mib=vram)


def recommendations(root,hw,bits):
    system = capacity(hw)
    data = video_catalog.load()
    installed = video_registry.catalog(root)
    return {role:[dict(model=r["model"],bits=r["bits"],adapter=r["adapter"],
                       present=r["model"] in installed,setup=r.get("runtime_setup"))
                  for r in video_catalog.rank(data,system,role,bits)]
            for role in ("cinematic","image-to-video")}


def native(path, inventory):
    ext = path.suffix.lower()
    check(ext in (".blend",".blood"),"Use a trusted .blend scene or .blood film")
    take = dict(route="blender" if ext==".blend" else "bloodshot",src=path.name)
    if ext==".blood":
        take["film"] = path.parent.name if path.stem=="main" else path.stem
    issue = shot_engines.blocked(take,inventory)
    check(not issue,issue)
    return take


def decide(plan,scenes,guides,style,inventory,ranked,image_model,*,matched=()):
    routes = []
    can_guide = any(c["present"] and not c["setup"] and c["adapter"] in ("ltx","mlx-native")
                    for c in ranked["image-to-video"])
    for i,s in enumerate(plan["shots"],1):
        check(not (i in scenes and i in guides),f"Choose a scene or a guide for beat {i}")
        scene = scenes.get(i) or guides.get(i)
        row = dict(id=s["id"],frames=s["frames"],motion="image-to-video",art=None)
        if "clip" in s:
            check(not scene,f"Supplied footage conflicts with scene or guide on beat {i}")
            row.update(motion="clip",reason="Use supplied footage without generation")
        else:
            if scene:
                is_movie = scene.suffix.lower() in (".mov",".mp4",".mkv")
                if is_movie:
                    check(i in guides,"Use --guide or --clip for video")
                    video_scene.inspect_clip(scene,s["frames"])
                    take = dict(route="video",src=scene.name)
                else:
                    take = native(scene,inventory)
                row.update(source=take,source_sha256=digest(scene))
                art_requested = bool(s.get("image") or image_model and s.get("keyframe"))
                use_guide = (i in guides or art_requested or s["id"] in matched or
                             style in ("anime","illustration") and can_guide and s["frames"]>=17)
                if use_guide:
                    check(s["frames"]>=17,"Use at least 17 frames for interior motion guides")
                    row.update(guide=take["route"],reason="Condition animation on interior motion frames")
                else:
                    row.update(motion=take["route"],reason="Keep native geometry, lighting and motion")
            if row["motion"]=="image-to-video":
                if "continue_from" in s or "match_from" in s or s["id"] in matched:
                    row["art"] = "handoff"
                elif "image" in s:
                    row["art"] = "reference"
                elif image_model:
                    row["art"] = "diffusion"
                elif scene:
                    row["art"] = "guide-start"
                else:
                    row["art"] = "cinematic"
                reasons = {"reference":"Animate the supplied opening frame",
                    "handoff":"Reuse the last accepted frame", "diffusion":"Draw local key art before animation",
                    "cinematic":"Rank frames from a local cinematic draft",
                    "guide-start":"Use the guide opening"}
                row.setdefault("reason",reasons[row["art"]])
        routes.append(row)
    return routes


def plate(path, row, root, inventory):
    take = row["source"]
    check(digest(path)==row["source_sha256"],"Source changed before rendering")
    if take["route"]=="video":
        target = root/(row["id"]+"-guide"+path.suffix.lower())
        shutil.copyfile(path,target)
        check(digest(target)==row["source_sha256"],"Guide changed while copying")
    else:
        runtime = inventory["routes"][take["route"]]["runtime"]
        target = root/(row["id"]+"-native.mp4")
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            movie = shot_engines.external(take,path.parent,Path(tmp),runtime,row["frames"],24,
                                           local_cut.run,inventory["tools"],(1280,720))
            video_scene.inspect_clip(movie,row["frames"])
            check(digest(path)==row["source_sha256"],"Source changed while rendering")
            movie.rename(target)
    row["plate_sha256"] = digest(target)
    return target
