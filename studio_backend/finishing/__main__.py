"""Owner CLI and isolated managed worker for the Finishing Director."""
import argparse
import json
import os
from pathlib import Path
import sys
import subprocess

from . import catalog, director, providers
from .options import FinishingOptions
from studio_backend.resources import ExecutionPolicy


def outcome(report,out):
    result=dict(status=report["status"],report=str(out/"finish.json"),
                video=str(out/"master.mp4") if (out/"master.mp4").is_file() else None,
                reason=report.get("reason"))
    if report["status"]=="failed" and report.get("attempts"):
        result["last_attempt"]=report["attempts"][-1]
    print(json.dumps(result,indent=2))
    return 1 if report["status"]=="failed" else 0


def main(argv=None):
    os.environ["HF_HUB_OFFLINE"]="1"
    os.environ["TRANSFORMERS_OFFLINE"]="1"
    argv=list(sys.argv[1:] if argv is None else argv)
    if argv[:1]==["_frames"]:
        providers.frames_worker(argv[1:])
        return 0
    if argv[:1]==["_job"]:
        path=Path(argv[1])
        data=json.loads((path/"finishing-job.json").read_text())
        opt=FinishingOptions.model_validate(data["options"])
        out=path/"engine-report"
        return outcome(director.finish(path/data["source"],out,opt,source_timeline=data.get("source_timeline")),out)
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action",required=True)
    cat=sub.add_parser("catalog")
    cat.add_argument("--style",default="general",choices=["general","cinematic","documentary","anime","illustration","commercial"])
    setup=sub.add_parser("setup",help="Owner-only provision one reviewed provider and optionally qualify it")
    mode=setup.add_mutually_exclusive_group(required=True)
    mode.add_argument("--auto",action="store_true")
    mode.add_argument("--provider")
    setup.add_argument("--task",choices=["restore","interpolate"],default="restore")
    setup.add_argument("--style",default="general",choices=["general","cinematic","documentary","anime","illustration","commercial"])
    setup.add_argument("--resource-mode",choices=["auto","low","balanced","quality"],default="auto")
    setup.add_argument("--dry-run",action="store_true")
    setup.add_argument("--reviewed-licenses",action="store_true")
    setup.add_argument("--runtime-path",type=Path,help="Owner-installed native executable")
    setup.add_argument("--model-path",type=Path,help="Owner-installed native model directory")
    setup.add_argument("--video",type=Path)
    setup.add_argument("--out",type=Path)
    setup.add_argument("--resolution",choices=["source","720p","1080p","4k"],default="1080p")
    setup.add_argument("--fps",type=int)
    setup.add_argument("--window-frames",type=int,default=8)
    setup.add_argument("--overlap",type=int,default=2)
    for action in ("plan","render","benchmark"):
        s=sub.add_parser(action)
        s.add_argument("video",type=Path)
        s.add_argument("--out",type=Path,required=True)
        s.add_argument("--resolution",choices=["source","720p","1080p","4k"],default="1080p")
        s.add_argument("--fps",type=int)
        s.add_argument("--style",default="general",choices=["general","cinematic","documentary","anime","illustration","commercial"])
        s.add_argument("--cadence",choices=["auto","preserve","smooth"],default="auto")
        s.add_argument("--upscaler",default="auto")
        s.add_argument("--interpolator",default="auto")
        s.add_argument("--resource-mode",choices=["auto","low","balanced","quality"],default="auto")
        s.add_argument("--strict",action="store_true")
        s.add_argument("--window-frames",type=int,default=24)
        s.add_argument("--overlap",type=int,default=4)
        s.add_argument("--cut",type=int,action="append",default=[])
        s.add_argument("--no-detect-cuts",action="store_true")
        s.add_argument("--faces",choices=["auto","off","required"],default="auto")
        s.add_argument("--compare",action="store_true")
        s.add_argument("--crf",type=int,default=16)
        if action=="benchmark":
            s.add_argument("--pin",action="store_true")
    args=p.parse_args(argv)
    if args.action=="setup":
        from . import setup as provisioning
        try:
            report=provisioning.execute(args)
        except (ValueError,OSError,RuntimeError,subprocess.SubprocessError) as exc:
            report=dict(status="failed",reason=str(exc))
        print(json.dumps(report,indent=2))
        return 0 if report["status"] in ("planned","installed","needs_review") else 1
    if args.action=="catalog":
        from .setup import recipes
        provisionable={r["id"] for r in recipes()}
        print(json.dumps(dict(hardware=catalog.machine(),models=[dict(catalog.public(r),
            provisioning="reviewed-recipe" if r["id"] in provisionable else "owner-local" if r["runtime"]!="ffmpeg" else "built-in")
            for r in catalog.discover(args.style).values()]),indent=2))
        return 0
    if args.action=="benchmark" and args.upscaler=="auto" and args.interpolator=="auto":
        p.error("Benchmark one or both explicit providers; pin only a verified representative scope")
    def policy(name):
        return ExecutionPolicy(resource_mode=args.resource_mode,provider=None if name=="auto" else name,
                               mode="auto" if name=="auto" else "strict" if (args.strict or args.action=="benchmark") else "prefer")
    options=FinishingOptions(resolution=args.resolution,fps=args.fps,style=args.style,cadence=args.cadence,
                             upscaler=policy(args.upscaler),interpolator=policy(args.interpolator),
                             window_frames=args.window_frames,overlap=args.overlap,cuts=args.cut,
                             detect_cuts=not args.no_detect_cuts,faces=args.faces,compare=args.compare,crf=args.crf)
    report=director.finish(args.video,args.out,options,plan_only=args.action=="plan")
    if args.action=="benchmark" and args.pin and report["status"]!="failed":
        try:
            print(json.dumps(dict(technical_pins=director.qualify(report,options))))
        except ValueError as exc:
            print(f"Pin refused: {exc}",file=sys.stderr)
            return 1
    return outcome(report,args.out)


if __name__=="__main__":
    raise SystemExit(main())
