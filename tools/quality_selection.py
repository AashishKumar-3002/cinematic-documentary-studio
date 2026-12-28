"""Compare prepared routes within one shot. Never grant editorial approval."""

from types import SimpleNamespace
from tools.director import check, read


def policy(plan, shot):
    settings = plan["delivery"].get("visual_review")
    if settings is None:
        return None
    check(isinstance(settings, dict), "Use a visual_review object.")
    check(
        set(settings) <= {"style", "subjects", "vision", "locked_camera", "max_warnings", "aligned"},
        "Unknown visual_review option.",
    )
    options = {
        "style": "natural",
        "subjects": False,
        "vision": False,
        "locked_camera": False,
        "max_warnings": 0,
        "aligned": {},
        **settings,
    }
    check(options["style"] in ("anime", "natural", "documentary", "commercial"), "Unknown review style.")
    check(
        all(type(options[k]) is bool for k in ("vision", "subjects", "locked_camera")),
        "Use review booleans.",
    )
    check(not options["locked_camera"] or options["subjects"], "Locked camera requires subjects.")
    n = options["max_warnings"]
    check(type(n) is int and n >= 0, "Use an integer max_warnings >= 0.")
    refs = options.pop("aligned")
    check(
        isinstance(refs, dict)
        and set(refs) <= {s["id"] for s in plan["shots"]}
        and all(isinstance(p, str) and p.strip() for p in refs.values()),
        "Map shot IDs to reference paths.",
    )
    return {**options, "reference": refs.get(shot["id"]), "version": 1}


def evaluate(video, work, shot, config, reference):
    from tools.visual_review import review

    output = work / "evidence"
    review(
        SimpleNamespace(
            source=video,
            output=output,
            reference=reference,
            aligned=bool(reference),
            cut=[],
            style=config["style"],
            intent=shot["action"],
            face=None,
            background=None,
            locked_camera=config["locked_camera"],
            pose_model=None,
            subjects=config["subjects"],
            vision=config["vision"],
        )
    )
    result = read(output / "report.json")["shots"][0]
    warnings = result["warnings"]
    score = sum(item["count"] for item in warnings.values())
    reasons = []
    if score > config["max_warnings"]:
        reasons.extend(sorted(warnings))
    if config["vision"] and (result["vision"] or {}).get("verdict") != "pass":
        reasons.append("Requested model did not confirm this shot.")
    if config["subjects"]:
        counts = result["subjects"]["coverage"]
        if not counts.get("face_frames") and not counts.get("body_frames"):
            reasons.append("No subject coverage.")
    return dict(
        policy=config,
        events=score,
        median=result["median"],
        warnings=warnings,
        vision=result["vision"],
        coverage=result.get("subjects", {}).get("coverage"),
        reasons=reasons,
    )


def rank(row):
    visual = row["visual"]
    return (visual["events"], visual["median"].get("aligned_mae", 0), -row["quality"], row["index"])


def require(data, config):
    if config is None:
        return
    result = data.get("visual") or {}
    check(
        result.get("policy") == config
        and result.get("reasons") == []
        and type(result.get("events")) is int
        and 0 <= result["events"] <= config["max_warnings"],
        "Missing or rejected visual review. Run correct.",
    )
    if config["vision"]:
        check((result.get("vision") or {}).get("verdict") == "pass", "Vision review unresolved.")
    if config["subjects"]:
        coverage = result.get("coverage") or {}
        check(coverage.get("face_frames") or coverage.get("body_frames"), "Subject coverage missing.")
