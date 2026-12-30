"""Stream shot-local restoration. Keep source colour and fall back explicitly."""
from contextlib import closing, nullcontext
from importlib.util import find_spec

from PIL import Image
from tools import fidelity_models as models, production_scale, fidelity_review
from tools.director import check
from tools.fidelity_detail import Stabilize, Reference, Regions, boxes, blend

LANCZOS = Image.Resampling.LANCZOS


def flags(parser):
    from tools import face_sources
    face_sources.flags(parser)
    parser.add_argument("--install",action="store_true",help="Allow installation of the pinned style checkpoint")
    parser.add_argument("--enhance-device",choices=("auto","cpu","cuda","mps"),default="auto")
    parser.add_argument("--compare",action="store_true",help="Save a synchronized split-screen comparison")
    parser.add_argument("--detail-box",action="append",default=[],metavar="N=L,T,R,B",
                        help="Track a face or hand in the first frame of shot N")


def resolve(args,style):
    args.enhancer = None
    args.style = style
    portable = args.upscaler in ("auto","neural","regional")
    check(args.upscaler!="regional" or args.faces!="off","Regional enhancement needs face tracking")
    if args.install:
        check(portable, "Use --install with auto, neural or regional")
        if args.faces!="off" and models.family(style)=="anime":
            from tools.face_sources import anime_detector
            anime_detector(True)
    if portable:
        data = models.weights(style,args.install)
        if data and find_spec("torch"):
            args.enhancer = data
        elif args.install or args.upscaler in ("neural","regional"):
            check(data,"Missing restoration weights. Use --install once.")
            raise ValueError("Use the studio PyTorch environment for neural enhancement")
    if args.upscaler=="auto" and args.enhancer is None and not args.sr:
        print("DEGRADED: AI restoration unavailable. Using Lanczos. Install with video.py enhance "
              f"--style {models.family(style)} --install",flush=True)


def fit(size, target):
    factor = min(d/s for s,d in zip(size,target))
    return tuple(max(2,min(d,2*round(s*factor/2))) for s,d in zip(size,target))


def engine(args, report):
    if args.enhancer is not None:
        session = models.Restorer(args.style,args.enhancer,args.enhance_device)
        report.update(engine=session.info,scaling=session.info["model"].removesuffix(".pth"))
        if args.upscaler=="regional":
            report["scaling"] = "lanczos + regional " + report["scaling"]
        return session
    if args.sr:
        report.update(scaling="realesrgan-x4plus",engine=dict(device="ncnn"))
    else:
        report.update(scaling="lanczos",degraded=args.upscaler=="auto",
                      reason="AI restoration unavailable" if args.upscaler=="auto" else "Requested resize only")


def stream(images, rows, size, target, args, stage, report):
    session = engine(args,report)
    content = fit(size,target)
    report.update(content_size=content,shots=[])
    selected = session is not None or bool(args.sr)
    strength = .86 if models.family(args.style)=="anime" else .7
    from tools import pose_capture
    regions = boxes(args.detail_box,len(rows))
    context = pose_capture.detector(args.pose_model) if selected and args.pose_model else nullcontext()
    with closing(images), context as detector:
        for index,row in enumerate(rows,1):
            entry = dict(id=row["id"],frames=row["end"]-row["start"])
            report["shots"].append(entry)
            stabilize = Stabilize()
            local = Regions(regions.get(index,[]),detector,entry)
            path = getattr(args,"references",{}).get(index)
            aligned = tuple(row.get("size",size)) == tuple(size)
            reference = Reference(path,size,content,entry) if (
                path and selected and aligned and args.upscaler!="regional") else None
            from tools import face_fidelity
            face = None
            for ordinal in range(entry["frames"]):
                if selected and (ordinal%12==0 or ordinal+1==entry["frames"]):
                    print("Restoring",entry["id"],ordinal+1,"/",entry["frames"],flush=True)
                frame = next(images)
                if ordinal==0:
                    face = face_fidelity.begin(args,index,frame,path,row,entry)
                    if face and reference:
                        face.exclude_static_texture(reference.texture)
                base = frame.resize(content,LANCZOS)
                result = base
                if args.upscaler=="regional":
                    if face:
                        result = base.copy()
                    else:
                        entry["face_review"]["events"]["face_unverified"] = dict(first_frame=row["start"],count=1)
                elif selected:
                    if session:
                        restored = session(frame)
                    else:
                        def one():
                            yield frame
                        with closing(production_scale.upscale(one(),size,stage,args.sr)) as source:
                            restored = next(source)
                    result = blend(base,restored.resize(content,LANCZOS),strength)
                    if reference:
                        result = reference.apply(frame,result)
                    result = local.apply(frame,result)
                    result = fidelity_review.protect(base,stabilize.apply(frame,base,result),entry,ordinal)
                    if result is base:
                        stabilize = Stabilize()
                if face:
                    positions = face.process(frame,ordinal,result if result is not base else None,
                                             session if args.upscaler=="regional" else None)
                    face.data["positions"].append(positions)
                canvas = Image.new("RGB",target)
                canvas.paste(result,tuple((a-b)//2 for a,b in zip(target,content)))
                yield canvas
            if face:
                face.finish()
