"""Private local cast library. Network access is restricted to explicit setup."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import urllib.request
import venv

from tools.director import check
from tools.video_characters import digest, identifier
from tools.video_registry import linked

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT/"generation/voices.lock.json").read_text(encoding="utf8"))
PIPER = "piper-aligned"
ENGINES = (PIPER, "qwen", "neural")


def home():
    return Path(os.environ.get("STUDIO_VOICE_ROOT", Path.home()/".studio"/"voices")).expanduser().absolute()


def runtime(engine=PIPER):
    if engine == "qwen":
        python = os.environ.get("STUDIO_QWEN_PYTHON")
        return Path(python).absolute() if python else None
    return home()/"runtime"/("Scripts/python.exe" if os.name == "nt" else "bin/python")


def package(name, base=None):
    spec = CATALOG["voices"][identifier(name)]
    folder = base or home()/name
    files = [folder/"model.onnx", folder/"model.onnx.json"]
    for file, key in zip(files, ("sha256", "config")):
        check(file.is_file() and not linked(file) and digest(file) == spec[key],
              f"Missing or changed voice {name}. Check video.py voices status")
    return files[0]


def download(name):
    target = home()/identifier(name)
    if target.exists():
        return package(name)
    spec = CATALOG["voices"][name]
    url = f"{CATALOG['source']}/resolve/{CATALOG['revision']}/{spec['file']}"
    with TemporaryDirectory(dir=home()) as scratch:
        stage = Path(scratch)/"voice"
        stage.mkdir()
        for suffix in ("", ".json"):
            with urllib.request.urlopen(url+suffix, timeout=120) as src, (stage/("model.onnx"+suffix)).open("wb") as out:
                shutil.copyfileobj(src,out)
        package(name,stage)
        stage.rename(target)
    return target/"model.onnx"


def resources():
    try:
        import psutil
        ram = psutil.virtual_memory()
        total, free = ram.total >> 20, ram.available >> 20
    except ImportError:
        total = free = None
        if runtime().is_file():
            try:
                values = subprocess.check_output([runtime(),"-Es","-c",
                    "import psutil; m=psutil.virtual_memory(); print(m.total>>20, m.available>>20)"],
                    stderr=subprocess.DEVNULL,timeout=5)
                total,free = map(int,values.split())
            except (OSError,ValueError,subprocess.SubprocessError):
                pass
    gpu = 0
    if shutil.which("nvidia-smi"):
        try:
            result = subprocess.check_output(["nvidia-smi","--query-gpu=memory.free",
                            "--format=csv,noheader,nounits"], timeout=4, stderr=subprocess.DEVNULL)
            gpu = int(result.splitlines()[0])
        except (ValueError, IndexError, OSError, subprocess.SubprocessError):
            pass
    return dict(ram_mib=total, available_mib=free, cuda_free_mib=gpu)


def route(mem):
    # Conservative estimates for 1.7B CustomVoice. Small hosts always have the CPU Piper route.
    if (mem["cuda_free_mib"] or 0) >= 6144 and (mem["available_mib"] or 0) >= 4096:
        return "cuda:0"
    if (mem["available_mib"] or 0) >= 12288:
        return "cpu"
    return None


def qwen_root():
    raw = os.getenv("STUDIO_QWEN_MODEL")
    return Path(raw).expanduser().absolute() if raw else None


def qwen_ready():
    model, python = qwen_root(),runtime("qwen")
    return bool(python and python.is_file() and model and (model/"config.json").is_file()
                and any(model.glob("*.safetensors")))


def identity(voice, mem):
    engine = voice["engine"]
    if engine == "qwen":
        check(isinstance(voice.get("speaker"),str) and voice["speaker"].strip(),"Missing CustomVoice speaker")
    name = identifier(voice.get("name")) if engine != "qwen" else None
    if engine == "neural":
        engine = "qwen" if voice.get("speaker") and qwen_ready() and route(mem) else PIPER
    if engine == PIPER:
        check(mem["available_mib"] is None or mem["available_mib"] >= 512,
              "Free at least 512 MiB of RAM before synthesizing speech")
        check(runtime().is_file(), "Run video.py voices setup --reviewed-licenses")
        check(name in CATALOG["voices"], "Unknown aligned voice")
        package(name)
        signature = CATALOG["voices"][name]
    else:
        check(qwen_ready() and voice.get("speaker"), "Configure local Qwen CustomVoice and a speaker")
        check(route(mem), "Insufficient free memory for the pinned Qwen voice")
        model = qwen_root()
        signature = {str(f.relative_to(model)):digest(f) for f in sorted(model.rglob("*"))
                     if f.is_file() and f.suffix in (".json",".safetensors",".txt",".model")}
    return dict(voice=dict(voice,engine=engine), weights=signature)


def cast(voices, spec, speakers):
    """Resolve once, before synthesis. A shared saved cast never falls back to another speaker."""
    pins = spec.get("voice_lock", {})
    check(isinstance(pins,dict) and pins.keys() <= voices.keys(), "Unknown locked voice")
    resolved = dict(voices)
    chosen = {}
    mem = None
    for name in sorted(speakers):
        if name in pins:
            check(isinstance(pins[name],dict) and isinstance(pins[name].get("voice"),dict) and
                  pins[name]["voice"].get("engine") in (PIPER,"qwen"),"Invalid voice lock")
        voice = voices[name]
        if voice.get("engine") not in ENGINES:
            check(name not in pins, "Locked voice is no longer neural")
            continue
        if name in pins:
            pinned = pins[name]["voice"]
            check(voice == pinned or (voice.get("engine") == "neural" and
                  dict(voice,engine=pinned["engine"]) == pinned), f"Changed voice settings for {name}")
            voice = pinned
        mem = mem or resources()
        selected = identity(voice,mem)
        check(name not in pins or pins[name] == selected,f"Changed voice weights for {name}")
        chosen[name] = selected
        resolved[name] = selected["voice"]
    return resolved, chosen


def synthesize(folder, voice, line, speed):
    engine = voice["engine"]
    job = dict(engine=engine, text=line["text"], speed=speed)
    if engine == PIPER:
        job.update(model=str(package(voice["name"])))
    else:
        device = route(resources())
        check(device and qwen_ready(),"Qwen is unavailable or busy. Keep the selected cast.")
        instruction = line.get("delivery") or f"Speak in a {line.get('emotion','neutral')} tone."
        job.update(model=str(qwen_root()),device=device,speaker=voice["speaker"],
                   language=voice.get("language","Auto"), instruction=instruction)
    proc = subprocess.run([runtime(engine),"-Es",ROOT/"tools/voice_worker.py"],cwd=folder,
                          input=json.dumps(job).encode(),capture_output=True,timeout=600)
    check(proc.returncode == 0,proc.stderr.decode(errors="replace")[-1200:] or "Local voice failed")
    return json.loads((folder/"alignment.json").read_text(encoding="utf8"))


def main(argv):
    parser = argparse.ArgumentParser(prog="video.py voices")
    parser.add_argument("action",choices=("setup","status"))
    parser.add_argument("--reviewed-licenses",action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.action == "setup":
            check(args.reviewed_licenses,"Review docs/NEURAL-VOICE.md before passing --reviewed-licenses")
            home().mkdir(exist_ok=True,parents=True)
            if not runtime().is_file():
                venv.create(home()/"runtime",with_pip=True)
            subprocess.run([runtime(),"-Es","-m","pip","install","openvino==2026.5.1",
                           "phonemizer-fork==3.3.2","espeakng-loader==0.2.4","numpy","Pillow","psutil"],
                           env=dict(os.environ,OPENVINO_TELEMETRY_OPTOUT="1"),check=True)
            for name in CATALOG["voices"]:
                download(name)
        mem = resources()
        availability = {}
        for name in CATALOG["voices"]:
            try:
                package(name)
                availability[name] = "verified"
            except ValueError:
                availability[name] = "missing or invalid"
        print(json.dumps(dict(memory=mem, voices=availability, worker=runtime().is_file(),
                              qwen_ready=qwen_ready(), qwen_device=route(mem) if qwen_ready() else None),indent=2))
        return 0
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        print("Voice setup stopped:",exc,file=sys.stderr)
        return 1
