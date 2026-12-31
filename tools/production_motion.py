"""Plan foot contacts, generate optional low-strength gait plates and review motion."""
import math
import re
import subprocess

import numpy as np
from PIL import Image, ImageDraw

from tools import pose_capture, video_reference
from tools.director import check
from tools.studio_runtime import find_tool


def contacts(row):
    text = row["action"].lower()
    if not re.search(r"\b(walk(?:s|ing|ed)?|strid(?:es?|ing)|footsteps?)\b", text):
        return []
    if re.search(r"\b(no|never|without|stops?|doesn't)\s+(?:\w+ )?walk", text):
        return []
    n = row["end"] - row["start"]
    explicit = re.search(r"\b(one|two|three|four|\d+)\b(?: [\w-]+){0,3} steps?\b", text)
    count = round(n/14)
    if explicit:
        word = explicit[1]
        count = int(word) if word.isdecimal() else ["", "one", "two", "three", "four"].index(word)
    count = min(max(1, count), max(1, n//6))
    return [int((i+.5)*n/count) for i in range(count)]


def direct(board, plan):
    for row, shot in zip(board["shots"], plan["shots"], strict=True):
        beats = contacts(row)
        if "clip" in shot or not beats:
            continue
        times = ", ".join(f"{(frame+int(row['follow']))/24:.2f}" for frame in beats)
        cue = (f"Alternate heel contacts at {times} seconds. Roll each planted foot to the toe, "
               "lift the opposite knee and counter-swing the arms. Keep both shoes intact.")
        if shot["camera"] == "track":
            if re.search(r"\b(left|right|alongside|sideways|profile)\b", row["action"], re.I):
                shot["track_walk"] = True
            cue += " Match walking speed with the camera. Keep the torso centred as the scenery moves past."
        shot["motion"] = (shot.get("motion", "") + " " + cue).strip()


def landmarks(image, detector):
    import mediapipe as mp
    sample = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.array(image.convert("RGB")))
    result = detector.detect(sample)
    if not result.pose_landmarks:
        return None
    pose = result.pose_landmarks[0]
    if min(pose[i].visibility or 0 for i in (0,11,12,23,24,27,28,29,30)) < .45:
        return None
    return [(p.x, p.y) for p in pose]


def gait_frame(size, box, phase, sign, colour):
    """Side view two-link IK. Stance travels linearly relative to the tracking camera."""
    w,h = size
    left, top, right, bottom = box
    height = (bottom-top)*h
    cx, floor = (left+right)*w/2, bottom*h
    hip = floor - height*(.46-.016*math.cos(4*math.pi*phase))
    img = Image.new("RGB", size, (108,108,108))
    pen = ImageDraw.Draw(img)
    def limb(points, thickness, shade):
        pen.line(points, fill=shade, width=max(1, round(height*thickness)), joint="curve")
    for side in (0,1):
        q = (phase+.5*side)%1
        stride = min(.16*height, (right-left)*w*.37)
        dx = sign*stride*(1-4*q if q<.5 else -math.cos(2*math.pi*(q-.5)))
        lift = 0 if q<.5 else .105*height*math.sin(2*math.pi*(q-.5))**2
        ankle = floor - lift - .024*height
        dy = ankle-hip
        length = math.hypot(dx, dy)
        bend = math.sqrt(max(0, (.237*height)**2-length**2/4))
        knee = (cx+dx/2+sign*bend*dy/length, hip+dy/2-sign*bend*dx/length)
        shade = tuple(int(v*(.7 if not side else 1)) for v in colour)
        limb([(cx,hip),knee,(cx+dx,ankle)],.078,shade)
        limb([(cx+dx,ankle),(cx+dx+sign*.09*height,ankle)],.045,shade)
        limb([(cx,hip-.26*height),(cx-dx*.46,hip-.09*height),
              (cx-dx*.82+sign*.04*height,hip+.055*height)],.046,shade)
    limb([(cx,hip+.02*height),(cx,hip-.29*height)],.145,colour)
    pen.ellipse((cx-.063*height,hip-.45*height,cx+.063*height,hip-.29*height),fill=colour)
    return img


def guide(root, shot, row, report, args):
    beats = contacts(row)
    report["planned_contacts"] = beats
    if not beats or "guidance" in shot or "clip" in shot or shot["camera"]!="track":
        return
    report["gait"] = "prompt"
    if "image" not in shot or shot["frames"] < 17:
        return
    side = re.search(r"\b(left|right)\b", row["action"].lower())
    if not side:
        return
    image = video_reference.still(root/shot["image"])
    box = args.walk_bounds.get(row["id"])
    if not box and args.pose_model:
        with pose_capture.detector(args.pose_model) as detector:
            points = landmarks(image, detector)
        if points:
            x = (points[23][0]+points[24][0])/2
            box = [max(0,x-.19),max(0,points[0][1]-.1),min(1,x+.19),
                   min(1,max(points[i][1] for i in (27,28))+.04)]
    if not box or box[3]-box[1] < .3 or box[2]-box[0] < .05:
        return
    w,h = image.size
    width = max(64, min(1024, 2*round(160*w/h)))
    crop = image.crop(tuple(round(v*k) for v,k in zip(box,(w,h,w,h))))
    colour = crop.resize((1,1)).getpixel((0,0))
    path = root/(row["id"]+"-gait.mp4")
    cmd = [find_tool("ffmpeg"),"-v","error","-nostdin","-f","rawvideo","-pix_fmt","rgb24",
           "-s",f"{width}x320","-r","24","-i","pipe:0","-c:v","libx264","-pix_fmt","yuv420p",str(path)]
    interval = (row["end"]-row["start"])/len(beats)
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
        for frame in range(shot["frames"]):
            phase = (frame-beats[0])/(2*interval)
            proc.stdin.write(gait_frame((width,320), box, phase, 1 if side[1]=="right" else -1, colour).tobytes())
    check(proc.returncode==0,"Could not encode gait plate")
    shot["guidance"] = dict(video=path.name,every=8,strength=min(args.guide_strength,.15))
    report.update(gait="kinematic", guide="gait", bounds=box)


def contact_check(poses, shifts):
    """Compare planted heel drift to measured horizontal ground travel."""
    missing = sum(p is None for p in poses)
    result = dict(untracked=missing, planted_pairs=0, slipped_pairs=0, contacts=[])
    if not poses or missing > .4*len(poses):
        return dict(result, status="unverified")
    for foot in (29,30):
        floor = float(np.percentile([p[foot][1] for p in poses if p],90))
        run = 0
        for i, pose in enumerate(poses):
            if not pose or pose[foot][1]<floor-.025:
                run = 0
                continue
            run += 1
            if run==2:
                result["contacts"].append(i-1)
            if run>=2 and shifts[i] is not None:
                travel = pose[foot][0] - poses[i-1][foot][0]
                result["planted_pairs"] += 1
                if abs(travel-shifts[i])>.035:
                    result["slipped_pairs"] += 1
    result["contacts"].sort()
    if result["planted_pairs"]<4:
        return dict(result,status="unverified")
    slipped = result["slipped_pairs"]>=max(3,.22*result["planted_pairs"])
    return dict(result,status="possible_slide" if slipped else "tracked")


def ground(first, current):
    from tools.video_continuity import track
    # Seek consensus at the left and right borders. Ignore textureless sky and padding.
    offsets = []
    for x in (8,76):
        for y in (9,24,36):
            patch = first[y:y+10,x:x+12]
            if patch.mean(axis=2).std()<10:
                continue
            err, u, v = track(patch,current,x,y,4)
            if err < 12 and abs(v-y)<=1:
                offsets.append(u-x)
    if len(offsets)>=3:
        centre = float(np.median(offsets))
        if sum(abs(v-centre)<=1 for v in offsets)>=3:
            return centre/96
    return None


def review(movie, rows, args, report):
    from contextlib import nullcontext
    from tools import video_continuity, production_cadence
    from tools.cine_composite import reader
    size = report["size"]
    detector = pose_capture.detector(args.pose_model) if args.pose_model else nullcontext()
    report["performance"] = []
    with detector as model, video_continuity.decode(movie) as stream:
        frames = video_continuity.frames(stream)
        for row, beat in zip(rows,args.beats,strict=True):
            deltas, shifts, poses = [], [], []
            previous = None
            measured = dict(id=row["id"],camera=beat["camera"])
            walking = bool(contacts(beat))
            for i in range(row["start"],row["end"]):
                frame = next(frames,None)
                check(frame is not None,"Incomplete performance review")
                if previous is not None:
                    deltas.append(float(np.abs(frame-previous).mean()))
                shifts.append(ground(previous,frame) if previous is not None and walking else None)
                previous = frame
            def flag(name):
                report["events"][name+"_"+row["id"]] = dict(first_frame=row["start"],count=1)
            if args.cadence=="auto" and production_cadence.pattern(deltas):
                flag("repeated_cadence")
            if walking:
                observed = [v for v in shifts if v is not None]
                measured.update(ground_samples=len(observed),background_dx=round(sum(observed),4))
                if (beat["camera"]=="track" and re.search(r"\b(left|right|alongside|sideways|profile)\b",beat["action"],re.I)
                        and len(observed)>=max(12,len(shifts)*.6) and abs(sum(observed))<.02):
                    flag("tracking_unconfirmed")
                feet = dict(status="unverified")
                if model:
                    # Reader starts at the exact retained ordinal, independent of keyframes.
                    with reader(movie,(640,360) if size[0]>size[1] else (360,640),
                                row["end"]-row["start"],row["start"]) as read:
                        for _ in shifts:
                            poses.append(landmarks(read(),model))
                    feet = contact_check(poses,shifts)
                    if feet["status"]=="possible_slide":
                        flag("foot_slide")
                    if feet["status"]=="unverified":
                        flag("foot_tracking_unverified")
                measured["feet"] = feet
            report["performance"].append(measured)
        check(next(frames,None) is None,"Review contains extra frames")
