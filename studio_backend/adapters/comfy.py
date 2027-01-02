"""Owner-installed ComfyUI API graphs. Jobs can supply media and scalar values only."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlencode
from uuid import uuid4

from tools import local_cut


def manifest(name, spec):
    root = os.environ.get("RUSHES_COMFY_WORKFLOWS")
    if not root or not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", name):
        raise ValueError("Set RUSHES_COMFY_WORKFLOWS to an owner-controlled directory")
    path = Path(root) / (name + ".json")
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2**20:
        raise ValueError("Missing or invalid local workflow")
    raw = path.read_bytes()
    data = json.loads(raw)
    try:
        validate(data, spec)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid workflow manifest") from exc
    return data, hashlib.sha256(raw).hexdigest()


def validate(data, spec):
    op = spec["capability"]
    role = spec.get("role") or ("image-to-video" if op == "video.animate" else "cinematic")
    opts = spec.get("generation") or {}
    if role not in data["roles"] or opts.get("quality", "preview") != data["quality"]:
        raise ValueError("Workflow does not support requested role or quality")
    if spec.get("bits") or spec.get("memory_wait_seconds") is not None:
        raise ValueError("ComfyUI owns precision and memory management")
    required = {"prompt", "seed", "frames"}
    if op == "video.animate":
        required.add("image")
    required.update(k for k in ("negative_prompt", "steps") if opts.get(k) is not None)
    bindings = data["bindings"]
    if set(bindings) - required - {"negative_prompt", "steps"} or not required <= bindings.keys():
        raise ValueError("Missing or incompatible workflow bindings")
    if data["output"] not in data["graph"]:
        raise ValueError("Unknown workflow output node")
    used = set()
    for node, field in bindings.values():
        if (node, field) in used or field not in data["graph"][node]["inputs"]:
            raise ValueError("Invalid workflow input binding")
        used.add((node, field))


def request(route, body=None, mime="application/json", output=None):
    client = http.client.HTTPConnection("127.0.0.1", int(os.getenv("RUSHES_COMFY_PORT", "8188")), timeout=60)
    try:
        client.request("POST" if body is not None else "GET", route, body, {"Content-Type": mime})
        response = client.getresponse()
        if response.status != 200:
            raise ValueError(f"ComfyUI returned HTTP {response.status}")
        if output is None:
            return json.loads(response.read(64 << 20))
        with output.open("xb") as target:
            while chunk := response.read(1 << 20):
                if target.tell() + len(chunk) > 2 << 30:
                    raise ValueError("Workflow output exceeds 2 GiB")
                target.write(chunk)
    finally:
        client.close()


def render(folder, job):
    spec, data = job["spec"], job["workflow"]
    values = dict(prompt=spec["prompt"] + ("\n" + spec["context"] if spec.get("context") else ""),
                  frames=spec.get("frames") or 49, seed=spec["seed"])
    opts = spec.get("generation") or {}
    for key in ("negative_prompt", "steps"):
        if opts.get(key) is not None:
            values[key] = opts[key]
    if job["inputs"]:
        source = folder / job["inputs"][0]["file"]
        local_cut.run("ffmpeg", "-i", source, "-frames:v", "1", "-update", "1", folder / "input.png")
        boundary = uuid4().hex
        name = uuid4().hex + ".png"
        head = (f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\n'
                'Content-Type: image/png\r\n\r\n').encode()
        body = head + (folder / "input.png").read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        uploaded = request("/upload/image", body, "multipart/form-data; boundary=" + boundary)
        if uploaded["name"] != name:
            raise ValueError("Unexpected uploaded image identity")
        values["image"] = name
    for key, value in values.items():
        node, field = data["bindings"][key]
        data["graph"][node]["inputs"][field] = value
    token = request("/prompt", json.dumps({"prompt": data["graph"]}).encode())["prompt_id"]
    if not re.fullmatch("[A-Za-z0-9_-]+", token):
        raise ValueError("Invalid workflow job ID")
    (folder / "prompt-id.txt").write_text(token)
    while True:
        row = request("/history/" + token).get(token)
        if row:
            break
        time.sleep(1)
    if row["status"]["status_str"] != "success":
        raise ValueError("ComfyUI workflow failed")
    result = row["outputs"][data["output"]]
    files = [item for key in ("gifs", "images", "videos") for item in result.get(key, [])
             if item["filename"].lower().endswith(".mp4") and item["type"] == "output"]
    if len(files) != 1:
        raise ValueError("Expected one MP4 on the selected output node")
    item = files[0]
    path = folder / "generated.mp4"
    request("/view?" + urlencode({k: item[k] for k in ("filename","subfolder","type")}), output=path)
    local_cut.verify(path, 24, values["frames"], moving=True, sound=spec.get("role") == "sync-audio")
    if spec.get("role") == "sync-audio":
        from tools.native_mlx import check_audio
        check_audio(path, 24, values["frames"])
    result = dict(status="passed", backend="comfy", renderer_sha256=job["digest"], workflow=opts["workflow"])
    if job["inputs"]:
        from tools.video_reference import validate as verify_image
        result["conditioning"] = verify_image(folder / "input.png", path)
        if not result["conditioning"]["verified"]:
            raise ValueError("Workflow failed first-image conditioning verification")
    return result


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    try:
        result = render(folder, json.loads((folder / "workflow.json").read_text()))
    except Exception as exc:
        (folder / "report.json").write_text(json.dumps(dict(status="failed", reason=str(exc)[:320])))
        raise
    (folder / "report.json").write_text(json.dumps(result))
