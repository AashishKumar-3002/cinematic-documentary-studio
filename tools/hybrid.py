"""Local per-shot rendering followed by reviewed assembly and cinema finishing."""
import http.client
import os
from pathlib import Path
import subprocess
import sys

from tools import cine_edit, hybrid_art, hybrid_routes, shot_engines, story_direct, story_plan
from tools import local_cut, video_batch, video_checks, video_reference, video_semantics
from tools.director import check
from tools import production
from tools.video_characters import digest


def flags(parser):
    production.flags(parser)
    parser.add_argument("--face-framing",choices=("preserve","closer"),default="preserve",
                        help="Opt into up to 2x closer framing on independent opening art")
    parser.add_argument("--art",action="append",default=[],metavar="N=FILE",
                        help="Supply an opening image on any new shot")
    parser.add_argument("--scene",action="append",default=[],metavar="N=FILE",
                        help="Trusted Blender or Bloodshot source. Choose direct render or motion guidance")
    parser.add_argument("--guide",action="append",default=[],metavar="N=FILE",
                        help="Require interior image guidance from a native scene or exact 24 fps video")
    parser.add_argument("--overlay",action="append",default=[],metavar="N=FILE",
                        help="Composite a transparent PNG or alpha video over a selected beat")
    parser.add_argument("--guide-strength",type=float,default=.35)
    parser.add_argument("--image-model",type=Path,default=os.getenv("STUDIO_IMAGE_MODEL"),
                        help="Local SD/SDXL Diffusers directory for shots needing opening art")
    parser.add_argument("--art-variants",type=int,choices=range(1,5),default=1)
    parser.add_argument("--checks",action="append",default=[],metavar="N=FILE",
                        help="Region and pose checks for one shot")
    parser.add_argument("--vision",choices=("auto","advisory","required","off"),default="auto")
    parser.add_argument("--plan-only",action="store_true",help="Inspect routes without rendering")
    parser.add_argument("--look",choices=["auto",*cine_edit.LOOKS],default="auto")
    parser.add_argument("--scale",type=int,choices=(1,2),default=1)
    parser.add_argument("--restore",action="store_true")
    parser.add_argument("--bloom",type=float,default=0)
    parser.add_argument("--exposure",type=float,default=0)


def vision_mode(mode):
    if mode=="off":
        return None
    if mode=="auto":
        return "required" if video_semantics.resolve("advisory")["models"] else None
    video_semantics.resolve(mode)
    return mode


def draw_art(root,rows,args):
    jobs = []
    for row in rows:
        if row["art"]=="diffusion":
            jobs.append(dict(id=row["id"],prompt=row["art_prompt"],seed=row["art_seed"]))
    if not jobs:
        return
    folder = root/"art"
    folder.mkdir()
    job = folder/"job.json"
    video_batch.write(job,dict(model=str(args.image_model.expanduser().resolve()),
                               variants=args.art_variants,shots=jobs))
    # Exit the still worker before starting video inference on shared RAM.
    subprocess.run([sys.executable,"-Es","-m","tools.hybrid_art",str(job)],
                   cwd=story_plan.ROOT,check=True)


def materialize(root,plan,rows,paths,inventory,args):
    for i,(s,row) in enumerate(zip(plan["shots"],rows,strict=True),1):
        if i in paths:
            movie = hybrid_routes.plate(paths[i],row,root,inventory)
            if row.get("guide"):
                s["guidance"] = dict(video=movie.name,every=8,strength=args.guide_strength)
                if row["art"]=="guide-start":
                    path = root/(s["id"]+"-opening.png")
                    video_reference.frame(movie,0).save(path)
                    s["image"] = path.name
                    s.pop("keyframe",None)
            else:
                s.pop("keyframe",None)
                s["clip"] = movie.name
    draw_art(root,rows,args)
    for s,row in zip(plan["shots"],rows,strict=True):
        if row["art"]=="diffusion":
            folder = root/"art"/s["id"]
            row["art_receipt"] = video_batch.read(folder/"art.json")
            path = folder/"reference.png"
            check(digest(path)==row["art_receipt"]["sha256"],"Key art changed during staging")
            s.pop("keyframe")
            s["image"] = path.relative_to(root).as_posix()
        if s.get("image"):
            row["reference_sha256"] = digest(root/s["image"])
    if args.quality == "production":
        from tools import production_motion, face_sources
        face_sources.prepare(args,root,plan,rows)
        for shot, row, beat in zip(plan["shots"], rows, args.beats, strict=True):
            production_motion.guide(root,shot,beat,row,args)
            if row.get("gait"):
                print(row["id"], "walk guidance", row["gait"], flush=True)
        for row in rows:
            if row["id"] in args.walk_bounds:
                check(row.get("gait")=="kinematic","Walk bounds need a side tracking walk with opening art and no guide")
    path = root/"plan.json"
    video_batch.write(path,plan)
    video_batch.parse(path,root)


def record_takes(root,rows):
    index = root/"takes"/"sequence.json"
    if not index.is_file():
        return
    results = video_batch.read(index)["shots"]
    for row in rows:
        selected = results.get(row["id"],{})
        row["status"] = selected.get("status","pending")
        if "video" not in selected:
            continue
        path = Path(selected["video"])
        cache = local_cut.inside((root/"takes").resolve(),Path(*path.parts[:2]).as_posix())
        inputs = video_batch.read(cache/"inputs.json")
        row.update(pins=inputs["pins"],selected_sha256=selected["sha256"],seed=selected["seed"],
                   score=selected.get("score"),reference_sha256=inputs["reference"])
        review = video_batch.read(cache/"selected.json")["review"]
        row["vision"] = review.get("vision")


def produce(args,root,board,plan,report,*,stage_only=False):
    from tools.runtime import ltx_ready
    inventory = shot_engines.registry(story_plan.ROOT)
    size = len(plan["shots"])
    args.beats = board["shots"]
    from tools.fidelity_detail import boxes
    boxes(args.detail_box,size)
    from tools import face_sources
    face_sources.configure(args,size)
    check(args.quality=="production" or not (args.face_box or args.faces=="required" or args.face_framing=="closer"),
          "Use production quality for face controls")
    check(args.face_framing!="closer" or args.faces!="off","Closer framing needs face detection")
    if args.auto_sound:
        report["planned_tracks"] = video_batch.read(root/"auto-audio.json")["tracks"]
        print("Auto sound:", len(report["planned_tracks"]), "planned cues plus available source sound", flush=True)
    args.walk_bounds = {}
    for entry in args.walk_box:
        from tools.video_characters import box
        n, _, coords = entry.partition("=")
        check(args.quality=="production" and n.isdecimal() and 1<=int(n)<=size, "Use --walk-box N=L,T,R,B in production")
        name = args.beats[int(n)-1]["id"]
        check(name not in args.walk_bounds, "Duplicate walk bounds")
        args.walk_bounds[name] = box([float(v) for v in coords.split(",")])
    scenes = hybrid_routes.numbered(args.scene,size)
    guides = hybrid_routes.numbered(args.guide,size)
    overlays = hybrid_routes.numbered(args.overlay,size)
    overlay_hashes = {}
    for n,path in overlays.items():
        check(path.suffix.lower() in (".png",".mov",".webm",".mkv"),"Use PNG or alpha video for an overlay")
        overlay_hashes[n] = digest(path)
    report["overlays"] = overlay_hashes
    for n,path in hybrid_routes.numbered(args.checks,size).items():
        s = plan["shots"][n-1]
        s["checks"] = video_checks.validate(video_batch.read(path),s["frames"])
    # Use the validated world state for matched cuts and key art, including continuity notes.
    video_batch.write(root/"plan.json",plan)
    prepared = video_batch.parse(root/"plan.json",root)
    matched = {s.name for s in prepared.values() if "match_from" in s.source}
    hw = inventory["hardware"]
    ranked = hybrid_routes.recommendations(ltx_ready.ROOT,hw,args.bits or 0)
    report.update(hardware=hw,candidates=ranked)
    rows = report["shots"] = hybrid_routes.decide(plan,scenes,guides,board["style"],inventory,
                                                 ranked,args.image_model,matched=matched)
    for row in rows:
        if row["art"]=="diffusion":
            shot = prepared[row["id"]]
            row.update(art_prompt=shot.source["keyframe"],art_seed=shot.seed)
    if args.look=="auto":
        args.look = "moon" if all(r["light"]=="night" for r in board["shots"]) else "neutral"
    if any(r["art"]=="diffusion" for r in rows):
        report["art_pipeline"] = hybrid_art.describe(args.image_model.expanduser())
    for shot,row in zip(plan["shots"],rows,strict=True):
        if shot.get("image"):
            row["reference_sha256"] = digest(root/shot["image"])
        print(row["id"],row["art"] or "source","+",row.get("guide","no guide"),"->",
              row["motion"],"—",row["reason"],flush=True)
    report.update(look=args.look,scale=args.scale,restore=args.restore,vision_requested=args.vision,
                  guide_strength=args.guide_strength,bits=args.bits,art_variants=args.art_variants)
    for row,beat in zip(rows,args.beats,strict=True):
        if row["id"] in args.walk_bounds:
            import re
            from tools.production_motion import contacts
            check(row["art"] in ("reference","diffusion") and not row.get("guide") and
                  beat["camera"]=="track" and contacts(beat) and beat["frames"]>=17 and
                  re.search(r"\b(left|right)\b",beat["action"],re.I),
                  "Walk bounds require a side tracking walk with opening art and no other guide")
    if args.plan_only:
        report.update(status="planned")
        return 0
    if args.quality=="production":
        from tools import fidelity
        fidelity.resolve(args,board["style"])
    args.vision = vision_mode(args.vision)
    report["vision_policy"] = args.vision or "technical_only"
    if not args.vision:
        print("Technical checks only. Semantic review requires a local vision model.",flush=True)
    if any(row["motion"]=="image-to-video" for row in rows):
        check(ltx_ready.PYTHON.is_file(),"Run video.py setup for the local video runtime")
        check(video_available(ltx_ready.ROOT),"No local video bundles. Check video.py models and video.py catalog")
        if any(row.get("guide") for row in rows):
            check(any(c["present"] and not c["setup"] and c["adapter"] in ("ltx","mlx-native")
                      for c in ranked["image-to-video"]),
                  "No compatible installed video model for interior guidance. Check video.py catalog --role image-to-video")
    report["status"] = "preparing"
    video_batch.write(root/"hybrid.json",report)
    materialize(root,plan,rows,{**scenes,**guides},inventory,args)
    report["status"] = "rendering"
    video_batch.write(root/"hybrid.json",report)
    if stage_only:
        return 0
    status = story_direct.render(args,root,board,plan)
    record_render(args,root,report)
    if status:
        report["status"] = "needs_review" if status==2 else "interrupted"
        return status
    return finish(args,root,plan,report,overlays)


def record_render(args,root,report):
    record_takes(root,report["shots"])
    if args.auto_sound:
        timing = root/("takes" if getattr(args,"job_limits",False) else "audio")/"contacts.json"
        planned = {}
        for track in report["planned_tracks"]:
            if track["effect"]=="footstep":
                cue = planned.setdefault(track["shot"],dict(method="planned",frames=[]))
                cue["frames"].append(track["at"])
        report["footstep_timing"] = video_batch.read(timing) if timing.exists() else planned


def finish(args,root,plan,report,overlays):
    overlay_hashes = {int(n):sha for n,sha in report["overlays"].items()}
    args.edit,args.out = root/"edit", root/"finish"
    args.references = {n:local_cut.inside(root,shot["image"]) for n,shot in enumerate(plan["shots"],1)
                       if shot.get("image") and n not in overlays}
    check(all(digest(overlays[n])==sha for n,sha in overlay_hashes.items()),"Overlay changed since planning")
    status = cine_edit.export(args,overlays=overlays)
    record_finish(root,report)
    return status


def record_finish(root,report):
    final = video_batch.read(root/"finish"/"cinema.json")
    report.update(status=final["status"],output="finish/master.mp4",sha256=final["sha256"],
                  creative_review="pending",events=final["events"],source_size=final["source_size"],
                  output_size=final["size"],scaling=final["scaling"],sound=final.get("sound"),
                  cadence=final.get("cadence"),performance=final.get("performance"),
                  fidelity=final.get("fidelity"))
    print("Delivery",final["source_size"],"->",final["size"],final["scaling"],flush=True)
    if final["events"]:
        print("Inspect",", ".join(final["events"]),flush=True)


def video_available(root):
    from tools.video_registry import catalog
    return bool(catalog(root))


def main(argv):
    args = story_direct.arguments(argv,hybrid=True)
    report = dict(format="studio-hybrid-v1",status="planning")
    root = None
    try:
        production.configure(args)
        report.update(quality=args.quality, audio="auto" if args.auto_sound else "directed" if args.audio else "source")
        check(not args.plan_only or not args.audio,"Omit --audio when planning without synthesis")
        check(0<args.guide_strength<=1,"Guide strength must be above 0 and at most 1")
        check(-3<=args.exposure<=3 and 0<=args.bloom<=1,"Invalid exposure or bloom")
        check(args.image_model or args.art_variants==1,"Multiple art variants require --image-model")
        root,board,plan = story_direct.prepare(args)
        return produce(args,root,board,plan,report)
    except (RuntimeError,ImportError,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError,http.client.HTTPException) as exc:
        report.update(status="failed",error=str(exc))
        print("Hybrid production stopped.",exc,file=sys.stderr)
        return 1
    finally:
        if root is not None:
            video_batch.write(root/"hybrid.json",report)
            print(root/"hybrid.json",flush=True)
