"""Choose, execute, verify and record a local finishing plan. No model downloads."""
from bisect import bisect_right
from fractions import Fraction
import json
import math
import shutil
from pathlib import Path
import subprocess
import tempfile
import time
import itertools
from contextlib import contextmanager

import numpy as np
from PIL import Image
from .options import FinishingOptions
from . import catalog,media,providers,timeline


class StageFailure(ValueError):
    def __init__(self,stage,exc):
        super().__init__(str(exc))
        self.stage=stage


@contextmanager
def stage_guard(stage):
    try:
        yield
    except (ValueError,OSError,subprocess.SubprocessError,RuntimeError,KeyError,IndexError) as exc:
        raise StageFailure(stage,exc) from exc


def error_summary(exc,limit=4096):
    # Keep the exception's final line, not only the start of its traceback.
    reason=str(exc).strip() or type(exc).__name__
    if len(reason)<=limit:
        return reason
    return reason[:160]+"\n... [earlier detail omitted] ...\n"+reason[-(limit-195):]


def diagnostic_path(out,attempt_no,lo,hi):
    return out/"diagnostics"/f"attempt-{attempt_no:02d}"/f"window-{lo:08d}-{hi:08d}"


@contextmanager
def diagnostic_window(stage,out,attempt,attempt_no,start,end,lo,hi):
    """Retain failure evidence before removing temporary window media."""
    with tempfile.TemporaryDirectory(dir=stage,prefix="window-") as temp:
        folder=Path(temp)
        print(f"Finishing frames {start}:{end} (context {lo}:{hi})",flush=True)
        try:
            yield folder
        except (ValueError,OSError,subprocess.SubprocessError,RuntimeError,KeyError,IndexError) as exc:
            attempt["window"]=dict(core_start=start,core_end=end,context_start=lo,context_end=hi)
            logs=sorted(folder.glob("*.cli.log"))
            if logs:
                dest=diagnostic_path(out,attempt_no,lo,hi)
                retained=[]
                try:
                    dest.mkdir(parents=True,exist_ok=True)
                    for log in logs:
                        if log.is_file() and not log.is_symlink():
                            target=dest/log.name
                            shutil.copyfile(log,target)
                            retained.append(str(target.relative_to(out)))
                except OSError as diagnostic_error:
                    attempt["diagnostic_error"]=error_summary(diagnostic_error)
                if retained:
                    attempt["logs"]=retained
            raise


# These limits are deliberately unchanged: record which check trips, rather
# than making a rejected restoration pass merely because inference succeeded.
RESTORATION_LIMITS=dict(drift=18.,clipping=.06,jitter=20.)


def reject_restoration(out,attempt,attempt_no,lo,hi,n,paths,images,content,rate,
                       evidence,limits):
    """Keep a bounded, explicitly rejected comparison, never a deliverable."""
    violations={key:dict(value=float(evidence[key]),limit=float(limit))
                for key,limit in limits.items() if evidence[key]>limit}
    if not violations:
        return
    rejection=dict(frame=lo+n,metrics=evidence,violations=violations,artifacts={})
    attempt["quality_rejection"]=rejection
    attempt["status"]="rejected"
    dest=diagnostic_path(out,attempt_no,lo,hi)
    try:
        dest.mkdir(parents=True,exist_ok=True)
        for label,p in (("source",paths[n]),("restored",images[n])):
            target=dest/(label+"-frame.png")
            media.read(p).save(target)
            rejection["artifacts"][label+"_frame"]=str(target.relative_to(out))
        # Cap retained review video to the failed context window and a 1920x1080
        # or smaller comparison canvas; original-size evidence is in the PNGs.
        w,h=content
        scale=min(1.,960/w,1080/h)
        panel=(max(2,round(w*scale/2)*2),max(2,round(h*scale/2)*2))
        canvas=(2*panel[0],panel[1])
        target=dest/"rejected-comparison.mp4"
        with media.encoder(target,canvas,rate,18) as emit:
            for a,b in zip(paths,images):
                frame=Image.new("RGB",canvas)
                frame.paste(media.fit(media.read(a),panel,panel),(0,0))
                frame.paste(media.fit(media.read(b),panel,panel),(panel[0],0))
                emit(frame)
        rejection["artifacts"]["comparison"]=str(target.relative_to(out))
        rejection["comparison_layout"]="source left; rejected restoration right; silent"
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
        rejection["diagnostic_error"]=error_summary(exc)
    detail=", ".join(f"{key}={x['value']:.4f} > {x['limit']:.4f}"
                     for key,x in violations.items())
    raise ValueError(f"Unsafe restoration at frame {lo+n}: {detail}")


def save(path,data):
    path.write_text(json.dumps(data,indent=2,allow_nan=False),encoding="utf8")


def selection(rows,task,policy,style,scope,needed,default):
    if not needed:
        if policy.mode=="strict" and policy.provider!=default:
            raise ValueError(f"Requested {policy.provider} but {task} is unnecessary or conflicts with cadence")
        return [rows[default]],[],False
    eligible,skipped=[],[]
    for row in sorted(rows.values(),key=lambda r:(policy.resource_mode=="balanced" and not r["lightweight"],-r["rank"])):
        if row["task"]!=task:
            continue
        ok,reason=catalog.eligible(row,policy,scope,style)
        if ok:
            eligible.append(row["id"])
        else:
            skipped.append(dict(provider=row["id"],reason=reason))
    # See why an explicit unavailable provider failed rather than silently weakening strict mode.
    if policy.provider not in eligible and policy.provider is not None:
        if policy.mode=="strict":
            reason=next((r["reason"] for r in skipped if r["provider"]==policy.provider),"Not registered for task")
            raise ValueError(f"{policy.provider}: {reason}")
        order=eligible[:policy.max_attempts]
    else:
        order=policy.candidates(eligible,lightweight=[r["id"] for r in rows.values() if r["lightweight"]])
    if not order:
        raise ValueError(f"No eligible {task} provider")
    return [catalog.preferred_profile(rows[k],style,scope) for k in order],skipped,True


def plan(path,options,*,source_timeline=None):
    source=media.info(path)
    rate=Fraction(source["fps"])
    target=Fraction(options.fps) if options.fps else rate
    canvas,content=media.geometry(source["size"],options.resolution)
    ratio=target/rate
    if ratio>4:
        raise ValueError("Limit motion interpolation to at most 4x the source FPS")
    factor=1 if ratio<=1 else ratio.numerator if ratio.numerator<=8 else 4
    keep=options.cadence=="preserve" or (options.cadence=="auto" and options.style in ("anime","illustration"))
    # Explicit restoration can repair equal-size footage; automatic mode never
    # invents detail for already sufficient resolution without a quality signal.
    requested=options.upscaler.provider not in (None,"lanczos")
    restore=any(b>a for a,b in zip(source["size"],content)) or requested
    if not restore and options.upscaler.mode=="auto":
        from tools.subject_sharpness import inspect
        try:
            sharp=inspect(path)
            restore=sharp["verdict"]=="possible_moving_region_blur"
        except (ValueError,OSError,subprocess.SubprocessError):
            sharp={"verdict":"unavailable"}
    else:
        sharp={"verdict":"not_needed"}
    needed=target>rate and not keep
    scope=dict(source_size=source["size"],content_size=list(content),source_fps=str(rate),
               fps=str(target),window=options.window_frames,overlap=options.overlap)
    if needed:
        scope["cut_policy"]=media.CUT_POLICY
    rows=catalog.discover(options.style,hashes=True)
    spatial,s1,spatial_needed=selection(rows,"restore",options.upscaler,options.style,scope,restore,"lanczos")
    motion,s2,motion_needed=selection(rows,"interpolate",options.interpolator,options.style,scope,needed,"preserve")
    source_sha=catalog.digest(path)
    bound=(timeline.verify(source_timeline,source,source_sha) if source_timeline is not None
           else timeline.load(path,source,source_sha))
    cut_evidence=dict(timeline_bound=bound is not None)
    boundaries=media.cuts(path,source,options,known=bound["cuts"] if bound else (),evidence=cut_evidence)
    # Exact rational timing; no accidental slow motion. Round upwards to keep the full last frame.
    count=math.ceil(Fraction(source["frames"])*target/rate)
    description=dict(source=source,source_sha256=source_sha,canvas=list(canvas),content=list(content),
                     fps=str(target),frames=count,interpolation_grid=factor,exact_subframes=(ratio<=1 or ratio.numerator<=8),cuts=boundaries,cut_evidence=cut_evidence,
                     scope=scope,sharpness=sharp,spatial_needed=spatial_needed,motion_needed=motion_needed,
                     preserve_cadence=keep,upscalers=[catalog.public(x) for x in spatial],
                     interpolators=[catalog.public(x) for x in motion],skipped=s1+s2)
    return description,spatial,motion


def clock_slots(start,end,source_rate,target_rate):
    return range(math.ceil(Fraction(start)*target_rate/source_rate),
                 math.ceil(Fraction(end)*target_rate/source_rate))


def guard_motion(im,left,right):
    def small(image):
        return np.asarray(image.resize((96,54)),dtype=np.float32)
    a,b,c=map(small,(left,right,im))
    pair=float(np.abs(a-b).mean())
    delta=min(float(np.abs(a-c).mean()),float(np.abs(b-c).mean()))
    if delta>max(22.,1.35*pair+8):
        raise ValueError("Interpolated frame diverges from both input anchors")
    return pair>2.0,delta<.25


def render_attempt(path,out,description,options,spatial,motion,stage,attempt,attempt_no):
    src=description["source"]
    rate,target=Fraction(src["fps"]),Fraction(description["fps"])
    canvas,content=tuple(description["canvas"]),tuple(description["content"])
    factor=description["interpolation_grid"]
    video=stage/"picture.mp4"
    metrics=dict(samples=0,max_drift=0.,max_jitter=0.,max_clipping=0.,min_edge_ratio=None,max_edge_ratio=0.)
    events={}
    written=generated=held=moving_pairs=duplicates=0
    cut_holds=0
    boundaries=set(description["cuts"])
    prior=None
    max_window=0
    faces=dict(samples=0,detected=0,min_source_px=None,max_drift=0.,unavailable=False)
    with media.encoder(video,canvas,target,options.crf) as emit:
        for start,end,lo,hi,shot_end in media.windows(src["frames"],description["cuts"],options.window_frames,options.overlap):
            following=bisect_right(description["cuts"],lo)
            if following<len(description["cuts"]) and description["cuts"][following]<hi:
                raise ValueError("Finishing context crosses a hard cut")
            with diagnostic_window(stage,out,attempt,attempt_no,start,end,lo,hi) as folder:
                paths=media.extract(path,src,lo,hi,folder/"source")
                max_window=max(max_window,len(paths))
                # Conservative upper bound for RGB PNG scratch, including the dense
                # interpolation grid. This avoids a half-finished disk-full master.
                dense_factor=factor if motion["id"]!="preserve" else 0
                work_size=src["size"] if spatial["id"]=="lanczos" else content
                scratch=len(paths)*3*(math.prod(src["size"])+math.prod(work_size)*(2+dense_factor))
                if shutil.disk_usage(folder).free < scratch+256*(1<<20):
                    if dense_factor:
                        raise StageFailure("interpolate",ValueError("Insufficient scratch disk for motion window"))
                    if spatial["id"]!="lanczos":
                        raise StageFailure("restore",ValueError("Insufficient scratch disk for restoration window"))
                    raise ValueError("Insufficient scratch disk; choose smaller windows")
                with stage_guard("restore"):
                    images=providers.restore(spatial,paths,folder,content,rate,options.style)
                    if start==0 or start in description["cuts"]:
                        prior=None
                    if spatial["id"]!="lanczos":
                        for n in range(start-lo,end-lo):
                            evidence,prior=media.matched(media.read(paths[n]),media.read(images[n]),content,prior)
                            metrics["samples"]+=1
                            for a,b in (("max_drift","drift"),("max_jitter","jitter"),("max_clipping","clipping"),("max_edge_ratio","edge_ratio")):
                                metrics[a]=max(metrics[a],evidence[b])
                            old=metrics["min_edge_ratio"]
                            metrics["min_edge_ratio"]=evidence["edge_ratio"] if old is None else min(old,evidence["edge_ratio"])
                            reject_restoration(out,attempt,attempt_no,lo,hi,n,paths,images,content,rate,
                                               evidence,RESTORATION_LIMITS)
                            if evidence["drift"]>8 or evidence["jitter"]>10 or evidence["edge_ratio"]>3:
                                events["detail_review"]=events.get("detail_review",0)+1
                    if options.faces!="off" and not faces["unavailable"]:
                        for n in sorted({start-lo,(start+end-1)//2-lo,end-lo-1}):
                            try:
                                items=media.face_evidence(media.read(paths[n]),media.read(images[n]),options.style)
                            except (ImportError,OSError,ValueError,RuntimeError):
                                faces["unavailable"]=True
                                break
                            faces["samples"]+=1
                            for item in items:
                                faces["detected"]+=1
                                old=faces["min_source_px"]
                                faces["min_source_px"]=item["source_px"] if old is None else min(old,item["source_px"])
                                faces["max_drift"]=max(faces["max_drift"],item["drift"])
                                if item["source_px"]<40 or item["drift"]>10:
                                    events["face_review"]=events.get("face_review",0)+1
                                if item["drift"]>23:
                                    reject_restoration(out,attempt,attempt_no,lo,hi,n,paths,images,content,rate,
                                                       dict(face_drift=item["drift"],source_px=item["source_px"]),
                                                       dict(face_drift=23.))
                with stage_guard("interpolate"):
                    dense=providers.interpolate(motion,images,folder,factor,rate)
                for j in clock_slots(start,end,rate,target):
                    pos=Fraction(j)*rate/target-lo
                    index=int(pos)
                    frac=pos-index
                    if not 0<=index<len(images):
                        raise ValueError("Frame clock escaped its window")
                    if dense is not None and frac and lo+index+1<shot_end and index+1<len(images):
                        sub=round(frac*factor)
                        with stage_guard("interpolate"):
                            a,b=media.read(images[index]),media.read(images[index+1])
                            if sub in (0,factor):
                                im=a if sub==0 else b
                                held+=1
                            else:
                                im=media.read(dense[index*factor+sub])
                                if im.size!=a.size:
                                    raise ValueError("Interpolation changed frame dimensions")
                                changed,duplicate=guard_motion(im,a,b)
                                moving_pairs+=int(changed)
                                duplicates+=int(changed and duplicate)
                                generated+=1
                    else:
                        im=media.read(images[index])
                        held+=bool(frac)
                        cut_holds+=bool(frac and lo+index+1 in boundaries)
                    emit(media.fit(im,canvas,content))
                    written+=1
    # Every fractional delivery slot immediately preceding a hard cut must
    # be held on its own side, never synthesized with the next shot.
    # Exclude exact source anchors; map fractional slots using rational
    # timestamps even when the output rate is not an integer multiple.
    expected=sum(sum(bool(Fraction(j)*rate/target-(n-1))
                     for j in clock_slots(n-1,n,rate,target)) for n in boundaries)
    if cut_holds!=expected:
        raise ValueError("Hard cut delivery clock verification failed")
    if written!=description["frames"]:
        raise ValueError("Frame window output clock mismatch")
    master=stage/"master.mp4"
    audio=media.mux(video,path,master,src)
    result=media.verify(master,src,canvas,target,written,audio)
    if audio=="aac-transcode":
        events["audio_transcoded"]=1
    if moving_pairs>=3 and duplicates/moving_pairs>.5:
        events["interpolation_duplicate_review"]=duplicates
    metrics["moving_interpolated"]=moving_pairs
    metrics["duplicated_moving_interpolated"]=duplicates
    if description["spatial_needed"] and spatial["id"]=="lanczos":
        events["conventional_resize_only"]=1
    if description["motion_needed"] and motion["id"]=="preserve":
        events["motion_not_interpolated"]=1
    if spatial["id"]!="lanczos" or motion["id"]!="preserve":
        events["creative_artifact_review"]=1
    if options.faces=="required" and (faces["unavailable"] or not faces["detected"]):
        events["face_evidence_missing"]=1
    if options.compare:
        w,h=canvas
        panel=f"scale={w//2}:{h//2}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,pad={w//2}:{h//2}:(ow-iw)/2:(oh-ih)/2,setsar=1"
        # Silent comparison: viewing only, audio preserved on master.
        media.ff("-i",path,"-i",master,"-filter_complex",
                 f"[0:v]fps={target},{panel}[a];[1:v]{panel}[b];[a][b]hstack=shortest=1[v]",
                 "-map","[v]","-an","-c:v","libx264","-crf","18","-pix_fmt","yuv420p",stage/"compare.mp4")
    if catalog.digest(path)!=description["source_sha256"]:
        raise ValueError("Original changed during finishing")
    return dict(result=result,metrics=metrics,events=events,audio_mode=audio,generated_frames=generated,held_frames=held,cut_held_frames=cut_holds,faces=faces,max_window_frames=max_window)


def finish(path,out,options,*,plan_only=False,source_timeline=None):
    path=Path(path).resolve(strict=True)
    out=Path(out).absolute()
    out.mkdir(parents=True,exist_ok=False)
    report=dict(status="failed",attempts=[],creative_review="pending",options=options.model_dump())
    start=time.monotonic()
    try:
        description,spatial,motion=plan(path,options,source_timeline=source_timeline)
        report.update(description)
        if plan_only:
            report["status"]="planned"
            return report
        # Fail over whole clips, not alternating restoration engines across windows.
        # If a spatial provider fails, advance it; if an interpolator fails, advance it.
        # Bound total combinations rather than unbounded retries.
        blocked_spatial,blocked_motion=set(),set()
        queue=list(itertools.product(spatial,motion))
        while queue:
            a,b=queue.pop(0)
            if len(report["attempts"])>=8:
                break
            if a["id"] in blocked_spatial or b["id"] in blocked_motion:
                continue
            attempt=dict(upscaler=a["id"],interpolator=b["id"])
            if a.get("memory_profile"):
                attempt["restore_profile"]=a["memory_profile"]
            if b.get("memory_profile"):
                attempt["interpolate_profile"]=b["memory_profile"]
            report["attempts"].append(attempt)
            print("Finishing with",a["id"],a.get("memory_profile",""),"+",b["id"],b.get("memory_profile",""),flush=True)
            with tempfile.TemporaryDirectory(dir=out,prefix="attempt-") as temp:
                stage=Path(temp)
                try:
                    evidence=render_attempt(path,out,description,options,a,b,stage,attempt,len(report["attempts"]))
                except (ValueError,OSError,subprocess.SubprocessError,RuntimeError) as exc:
                    attempt["reason"]=error_summary(exc)
                    if isinstance(exc,StageFailure):
                        attempt["stage"]=exc.stage
                        failed,policy=(a,options.upscaler) if exc.stage=="restore" else (b,options.interpolator)
                        fallback=failed.get("oom_fallback")
                        oom=isinstance(exc.__cause__,providers.CLIExecutionError) and exc.__cause__.oom
                        explicit=policy.provider==failed["id"] and policy.mode in ("strict","prefer")
                        if oom and fallback and (explicit or catalog.qualified(fallback,options.style,description["scope"])):
                            # Retry from frame zero; never mix different tile profiles across a clip.
                            attempt["retry"]="confirmed accelerator OOM; restart using "+fallback["memory_profile"]
                            queue=[(fallback,y) if x["id"]==a["id"] else (x,y) for x,y in queue] if exc.stage=="restore" else [
                                (x,fallback) if y["id"]==b["id"] else (x,y) for x,y in queue]
                            queue.insert(0,(fallback,b) if exc.stage=="restore" else (a,fallback))
                            print(attempt["retry"],flush=True)
                        elif exc.stage=="restore":
                            blocked_spatial.add(a["id"])
                        else:
                            blocked_motion.add(b["id"])
                    else:
                        # Common encoder/source/output failure cannot be fixed by a different model.
                        raise
                    save(out/"finish.json",report)
                    continue
                report.update(evidence)
                report.update(upscaler=catalog.public(a),interpolator=catalog.public(b))
                if options.upscaler.provider and a["id"]!=options.upscaler.provider or options.interpolator.provider and b["id"]!=options.interpolator.provider:
                    report["events"]["preferred_provider_unavailable"]=1
                if report["events"]:
                    report["status"]="needs_review"
                else:
                    report["status"]="technical_pass"
                attempt["status"]="verified"
                report["sha256"]=catalog.digest(stage/"master.mp4")
                source_clock=timeline.record(description["source"]["frames"],description["source"]["fps"],
                                             description["cuts"],description["source_sha256"])
                report["picture_timeline"]=timeline.remap(source_clock,description["frames"],description["fps"],report["sha256"])
                timeline.write(stage/"master.mp4",report["picture_timeline"])
                for name in ("master.mp4","compare.mp4","master.timeline.json"):
                    if (stage/name).is_file():
                        (stage/name).rename(out/name)
                return report
        raise ValueError("All bounded finishing routes failed; inspect finish.json attempts")
    except (ValueError,OSError,subprocess.SubprocessError,RuntimeError) as exc:
        report.update(status="failed",reason=error_summary(exc))
        return report
    finally:
        report["seconds"]=round(time.monotonic()-start,3)
        save(out/"finish.json",report)


def qualify(report,options):
    if report["status"] not in ("technical_pass","needs_review") or set(report.get("events",{})) & {"detail_review","face_review","face_evidence_missing","preferred_provider_unavailable","interpolation_duplicate_review"}:
        raise ValueError("Only a verified technical trial without structural review warnings can be pinned")
    scope=report["scope"]
    if report.get("motion_needed"):
        evidence=report.get("cut_evidence",{})
        if scope.get("cut_policy")!=media.CUT_POLICY or not (evidence.get("auto") or evidence.get("timeline_bound") or evidence.get("explicit")):
            raise ValueError("Interpolation qualification requires the current cut policy and boundary evidence")
    # At least one complete full-sized context window, not a 1-frame smoke test.
    if report.get("max_window_frames",0)<options.window_frames+2*options.overlap:
        raise ValueError("Use a representative uncut shot that exercises a full window with both overlap margins")
    rows=catalog.discover(options.style,hashes=True)
    pins=[]
    for key in ("upscaler","interpolator"):
        row=report[key]
        if row["id"] in ("lanczos","preserve"):
            continue
        current=next((r for r in catalog.profiles(rows[row["id"]])
                      if r.get("fingerprint") and r["fingerprint"]==row.get("fingerprint")),None)
        if current is None:
            raise ValueError("Provider resources changed after trial")
        pins.append(str(catalog.pin(current,options.style,scope,dict(seconds=report["seconds"],sha256=report["sha256"]))))
    return pins
