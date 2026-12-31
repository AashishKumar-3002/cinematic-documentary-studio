"""One-command story planning, local rehearsal and reviewed sequence rendering."""
import argparse
import http.client
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from tools import local_cut, story_board, story_plan, video_assembly, video_batch, video_direction
from tools import video_reference, video_scene, video_world
from tools.director import check
from tools.video_registry import linked


def arguments(argv, *, hybrid=False, job=False):
    p = argparse.ArgumentParser(prog="video.py hybrid" if hybrid else "video.py direct",description=__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--prompt", help="Short story or action")
    source.add_argument("--file", type=Path, help="UTF-8 story, one beat per line or a paragraph")
    p.add_argument("--out",type=Path,required=True,help="New folder for plan, storyboard and takes")
    p.add_argument("--studio",help="Recipe ID from studio.py bible")
    p.add_argument("--style",choices=sorted(video_direction.styles()))
    if not hybrid:
        p.add_argument("--cinema", action="store_true",help="Add photographic guidance to the board and prompts")
    p.add_argument("--audio",type=Path,help="Audio direction JSON" + (" or auto / source" if hybrid else ""))
    p.add_argument("--world",type=Path,help="Local cast, locations, props and feature references")
    p.add_argument("--context",default="",help="Shared cast, geography or design details")
    p.add_argument("--transition",choices=("auto","cuts","follow"),default="auto")
    p.add_argument("--frames",type=int,help="8k+1 source frames per generated shot")
    p.add_argument("--seed",type=int,default=42)
    p.add_argument("--planner-model",help="Opt into an installed Ollama model by tag or use auto")
    p.add_argument("--image",type=Path,help="Opening image for shot one")
    p.add_argument("--clip",action="append",default=[],metavar="N=FILE",help="Use footage for beat N, starting at 1")
    if not hybrid:
        mode = p.add_mutually_exclusive_group()
        mode.add_argument("--animatic",action="store_true",help="Render a robot blocking rehearsal")
        mode.add_argument("--render",action="store_true",help="Render approved material via local sequence pins")
    p.add_argument("--bits",type=int,choices=(4,8,16))
    p.add_argument("--wait",type=int,default=0)
    p.add_argument("--max-renders",type=int,default=1,help="New takes per generated shot")
    if hybrid:
        from tools.hybrid import flags
        flags(p)
    else:
        p.add_argument("--vision",choices=("advisory","required"))
    if job:
        from tools.video_job import options
        options(p)
    args = p.parse_args(argv)
    if hybrid:
        args.animatic = False
        args.cinema = True
        args.render = True
    if args.animatic and (args.clip or args.image):
        p.error("Use --render for supplied footage or references")
    if args.max_renders < 1 or args.wait < 0:
        p.error("Use positive --max-renders and nonnegative --wait")
    if args.vision and not args.render:
        p.error("--vision requires --render")
    return args


def stage_inputs(board, folder, args):
    if args.image:
        video_reference.still(args.image).save(folder/"opening.png")
        board["shots"][0]["image"] = "opening.png"
    if getattr(args,"art",None):
        from tools.hybrid_routes import numbered
        for n,path in numbered(args.art,len(board["shots"])).items():
            row = board["shots"][n-1]
            check(not row["follow"] and "image" not in row,"Supply one image per cut, never a continuation")
            row["image"] = row["id"]+"-art.png"
            video_reference.still(path).save(folder/row["image"])
    for pair in args.clip:
        n,sep,filename = pair.partition("=")
        check(sep and n.isdecimal() and 1 <= int(n) <= len(board["shots"]), "Use --clip N=FILE for an existing beat")
        row = board["shots"][int(n)-1]
        check("clip" not in row and "image" not in row, "Choose only one asset per beat")
        path = Path(filename).resolve()
        check(path.is_file() and path.suffix.lower() in (".mp4",".mov",".mkv"), "Expected local footage")
        target = folder / (row["id"]+path.suffix.lower())
        shutil.copyfile(path, target)
        frames = int(local_cut.run("ffprobe","-count_frames","-select_streams","v:0",
                     "-show_entries","stream=nb_read_frames","-of","csv=p=0",target).strip())
        video_scene.inspect_clip(target,frames)
        row.update(clip=target.name,frames=frames)
    story_plan.timing(board)


def prepare(args, *, compiled=None):
    out = args.out.absolute()
    check(not out.exists() and not linked(out), "Use a new folder. Resume with video.py sequence on the saved plan.")
    board = compiled
    if board is None:
        text = args.file.read_text(encoding="utf-8-sig") if args.file else args.prompt
        board = story_plan.compile_story(text, studio=args.studio,style=args.style,context=args.context,
                                     transition=args.transition,frames=args.frames,seed=args.seed,
                                     model=args.planner_model)
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp)/"direction"
        folder.mkdir()
        stage_inputs(board,folder,args)
        if args.world:
            spec = video_batch.read(args.world)
            timeline, _ = video_world.resolve(spec, [row["id"] for row in board["shots"]])
            for row in board["shots"]:
                row["world"] = timeline[row["id"]]
                if row["world"]["visible"]:
                    row["previous"] = ""
                if "match_from" in row["world"]:
                    check(not args.animatic, "Use a generated shot to match a previous cut")
                    check(not row["follow"], "Use a cut for match_from, or pass --transition cuts")
        narrating = getattr(args,"narrate",False) and not args.plan_only
        if narrating:
            from tools import video_score
            args.auto_sound = False
            args.audio = folder/"narration.json"
            video_batch.write(args.audio,video_score.narration(board,args.lines,args.voice_name))
        elif getattr(args,"auto_sound",False):
            from tools import production_sound
            sound_spec = production_sound.direction(board)
            video_batch.write(folder/"auto-audio.json", sound_spec)
            if sound_spec["tracks"] and not args.plan_only:
                args.audio = folder/"auto-audio.json"
        if args.audio:
            from tools import video_score
            video_score.prepare(args.audio, folder/"audio", board, fixed=args.frames is not None,
                                auto_effects=narrating)
        if args.cinema:
            from tools import cine_direction
            cine_direction.direct(board)
        plan = story_plan.sequence(board)
        if args.audio:
            video_score.direct_motion(board, plan)
        if getattr(args, "quality", None) == "production":
            from tools import production_motion
            production_motion.direct(board, plan)
        if args.world:
            plan["world"] = spec
            for shot in plan["shots"]:
                if "match_from" in timeline[shot["id"]]:
                    shot.pop("keyframe", None)
        for shot in plan["shots"]:
            if "clip" not in shot:
                shot["retries"] = args.max_renders-1
        video_batch.write(folder/"plan.json",plan)
        video_batch.parse(folder/"plan.json",folder)
        video_batch.write(folder/"storyboard.json",board)
        html = story_board.sheet(board,folder,"Shot plan")
        (folder/"storyboard.html").write_text(html,encoding="utf8")
        check(not out.exists() and not linked(out),"Destination appeared during planning")
        folder.rename(out)
    if getattr(args,"auto_sound",False) and args.audio:
        args.audio = out/"auto-audio.json"
    if getattr(args,"narrate",False) and args.audio:
        args.audio = out/"narration.json"
    return out,board,plan


def render(args, root, board, plan):
    if args.animatic:
        from tools import story_animatic
        rehearsal = root/"blocking"
        rehearsal.mkdir()
        rehearsal_plan = story_animatic.render(board,rehearsal)
        if "world" in plan:
            rehearsal_plan["world"] = plan["world"]
        plan = rehearsal_plan
        path = rehearsal/"plan.json"
        video_batch.write(path,plan)
    else:
        path = root/"plan.json"
    footage = all("clip" in shot for shot in plan["shots"])
    sync_steps = (getattr(args,"quality",None)=="production" and args.auto_sound
                  and args.audio and args.pose_model and any(
                      t["effect"]=="footstep" for t in video_batch.read(root/"auto-audio.json")["tracks"]))
    if footage:
        status = video_batch.run(path,root/"takes",None,root,vision=args.vision)
    else:
        # The existing sequence CLI owns the private runtime, pin resolution,
        # resource checks, retries, review-only recovery and final publication.
        cmd = [sys.executable, str(story_plan.ROOT/"video.py"), "sequence", str(path),
               "--out",str(root/"takes"),
               "--max-renders",str(args.max_renders),"--wait",str(args.wait)]
        if getattr(args, "job_limits", False):
            cmd.append("--persist-limit")
        if getattr(args, "quality", None) == "production" and args.native != "pinned":
            cmd.append("--production-size")
            if args.native == "benchmark":
                cmd.append("--calibrate-size")
        if getattr(args,"quality",None)=="production":
            cmd.append("--lossless-edit")
        if not sync_steps:
            cmd.extend(["--assemble",str(root/"edit")])
            if args.audio:
                cmd.extend(["--audio",str(root/"audio")])
        if args.bits:
            cmd.extend(["--bits",str(args.bits)])
        if args.vision:
            cmd.extend(["--vision",args.vision])
        status = subprocess.call(cmd)
    if status:
        print("No master exported. Saved plan:",path,file=sys.stderr)
        return status
    if sync_steps and getattr(args,"job_limits",False):
        # A sync pass must never mutate a resumable job's frozen score.
        from tools import production_sound
        with TemporaryDirectory(dir=root/"takes") as tmp:
            mix = Path(tmp)/"audio"
            shutil.copytree(root/"audio",mix)
            production_sound.sync_steps(root,args.pose_model,folder=mix)
            video_batch.write(root/"takes"/"contacts.json",video_batch.read(mix/"contacts.json"))
            video_assembly.assemble(root/"takes",root/"edit",audio=mix,lossless=True)
    elif footage or sync_steps:
        if sync_steps:
            from tools import production_sound
            production_sound.sync_steps(root,args.pose_model)
        video_assembly.assemble(root/"takes", root/"edit", audio=root/"audio" if args.audio else None,
                                lossless=getattr(args,"quality",None)=="production")
    report = video_batch.read(root/"takes"/"sequence.json")
    title = "Blocking rehearsal" if args.animatic else "Selected takes"
    html = story_board.sheet(board,root,title,review=report)
    (root/"contact-sheet.html").write_text(html,encoding="utf8")
    return 0


def main(argv):
    args = arguments(argv)
    try:
        root,board,plan = prepare(args)
        drafts = sum("keyframe" in s for s in plan["shots"])
        generated = sum("clip" not in s for s in plan["shots"])
        print(root/"storyboard.html",flush=True)
        print(f"{len(board['shots'])} shots, {board['frames']} frames, {board['frames']/24:.2f}s at 24 fps")
        if args.audio:
            print("Prepared voices and sound", root/"audio"/"score.json", flush=True)
            if args.render:
                print("Dubbing only. Check lip alignment on generated or supplied footage.", flush=True)
        if args.world:
            count = sum(len(row["world"]["tracks"]) for row in board["shots"])
            if count:
                print(f"World review covers {count} feature regions across the sequence.", flush=True)
            else:
                print("World descriptions only. No visual features configured.", flush=True)
        if not args.animatic:
            print(f"Render budget, excluding benchmarks: {drafts} drafts and up to "
                  f"{generated*args.max_renders} generated takes.",flush=True)
        if args.render or args.animatic:
            return render(args,root,board,plan)
        return 0
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError,http.client.HTTPException) as exc:
        print("Direction stopped:",exc,file=sys.stderr)
        return 1
