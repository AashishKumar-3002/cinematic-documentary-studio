"""Tiny, disposable render proofs. No project data or editorial decisions."""
from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from tools import local_cut, shot_engines
from tools.director import check

FIXTURES = Path(__file__).parent / "engine-proofs"


def prepare(name, folder, tools):
    take = {"route": name, "need": "motion"}
    if name in ("still", "layers", "frames"):
        for key in ("red", "blue"):
            local_cut.run("ffmpeg", "-f", "lavfi", "-i", f"color=c={key}:s=64x64",
                          "-frames:v", "1", "-threads", "1", folder / (key + ".png"))
        if name == "still":
            take.update(need="hold", src="red.png")
        elif name == "layers":
            take.update(layers=[{"src": "blue.png", "keys": [[0, 32, 90, 0], [11, 288, 90, 90]]}])
        else:
            take.update(frames=["blue.png", "red.png"] * 6)
    elif name in ("puppet","rig3d"):
        (folder / "cast.json").write_text('{"test":{"shell":"#ffc040"}}')
        (folder / "wave.json").write_text('{"actors":{"test":{"origin":[410,436],"motion":"walk"}}}')
        take.update(src="wave.json",cast="cast.json",need="performance")
    elif name == "clip":
        local_cut.run("ffmpeg", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=24",
                      "-frames:v", "12", "-c:v", "libx264", folder / "test.mp4")
        take.update(src="test.mp4")
    elif name == "blender":
        shot_engines.invoke([tools[name], "-b", "--factory-startup", "--python-exit-code", "1",
                             "-P", FIXTURES / "cube.py"], folder)
        take.update(src="cube.blend")
    elif name == "threejs":
        shutil.copyfile(FIXTURES / "spin.mjs", folder / "spin.mjs")
        take.update(src="spin.mjs")
    elif name == "hyperframes":
        modules = Path(tools[name]).parents[2]
        shutil.copyfile(modules / "gsap/dist/gsap.min.js", folder / "gsap.min.js")
        shutil.copyfile(FIXTURES / "card.html", folder / "index.html")
        take.update(src="index.html")
    elif name == "remotion":
        modules = Path(tools[name]).parents[2]
        text = (FIXTURES / "card.js").read_text(encoding="utf8")
        for package in ("react", "remotion"):
            text = text.replace(json.dumps(package), json.dumps((modules / package).as_posix()))
        (folder / "scene.js").write_text(text, encoding="utf8")
        (folder / "package.json").write_text('{"private":true}', encoding="utf8")
        take.update(src="scene.js", composition="Check")
    return take


def smoke(root, name, inventory, folder):
    tools = inventory["tools"]
    runtime = inventory["routes"][name]["runtime"]
    fps = Fraction(24)
    if name == "ltx":
        from tools import local_video_ai
        model = min((m for m in local_video_ai.inventory() if "bytes" in m), key=lambda m: m["bytes"])
        take = dict(model=model["name"], prompt="A blue ball rolls across a wooden floor", steps=3)
        path, metrics = local_video_ai.generate(folder, take, folder, [256, 160], 9, fps)
        return {**metrics, "bytes": path.stat().st_size}
    if name == "bloodshot":
        check(runtime == tools["bloodshot_launcher"], "Use a trusted checkout to run the Copper Relay proof.")
        src = Path(runtime).parent.parent / "src/examples/flagship/copper_relay.blood"
        shot_engines.bloodshot_render(runtime, "copper_relay", src, folder / "test.mp4", True)
        take = dict(need="motion", route="clip", src="test.mp4")
    else:
        take = prepare(name, folder, tools)
    shot = {"take": take, "in": 0, "out": 12}
    external = None
    if take["route"] in shot_engines.EXTERNAL:
        external = shot_engines.external(take, folder, folder, runtime, 12, fps,
                                         local_cut.run, tools, [320, 180])
    path, metrics = local_cut.render(folder, shot, {"size": [320, 180]}, fps, folder, external)
    return {**metrics, "bytes": path.stat().st_size}


def verify(root, inventory, selected=None, benchmark=False):
    cache = root / ".cache"
    cache.mkdir(exist_ok=True)
    report = {}
    for name, route in inventory["routes"].items():
        if selected and name not in selected:
            continue
        if name == "ltx" and not selected:
            report[name] = dict(state="skipped", reason="Run explicitly with --only ltx to load weights.")
            continue
        if not route["available"]:
            report[name] = dict(state="skipped", reason=route["reason"])
            continue
        row = report[name] = {}
        finish = shot_engines.monitor(row) if benchmark else None
        start = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                row.update(smoke(root, name, inventory, Path(tmp)), state="passed")
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            row.update(state="failed", reason=str(exc)[-900:])
        finally:
            row["seconds"] = round(time.monotonic()-start, 3)
            if finish:
                finish()
    return report
