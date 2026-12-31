"""Isolated, silent, deterministic end-to-end smoke test. No models or downloads."""
from pathlib import Path
import json
import subprocess
import tempfile

from tools.studio_runtime import find_tool
from .contracts import CreateProject, Bible, Render, InputRef, Selection, Rederive
from .service import Studio, DEFAULT_DATA


def main():
    parent = DEFAULT_DATA / "demos"
    parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="proof-", dir=parent))
    s = Studio(root)
    project = "pipeline-proof"
    s.create(CreateProject(project=project, title="Backend pipeline proof", workflow="fiction"))
    s.update_bible(project, Bible(expected_revision=0, brief="Verify dependency tracking using synthetic test cards.",
                                 acceptance=["Render, compose, change upstream source, invalidate downstream takes."]))
    def import_card(name, color):
        image = root / (name+".png")
        subprocess.run([find_tool("ffmpeg"), "-v","error","-f","lavfi","-i",f"color=c={color}:s=320x180",
                        "-frames:v","1","-threads","1",str(image)], check=True)
        return s.import_asset(project, "design", image)

    def render(spec):
        s.enqueue(project, spec, "agent")
        result = s.work_once()
        if result["state"] != "succeeded":
            raise RuntimeError(f"See job {result['id']} under {root}: {result['error']}")
        return result["result"]["take"]

    a = import_card("original", "blue")
    s.select(project, "design", Selection(take=a["id"]))
    shot = render(Render(capability="video.hold", slot="shot",
                         inputs=[InputRef(take=a["id"],slot="design")]))
    s.select(project, "shot", Selection(take=shot))
    cut = render(Render(capability="video.compose", slot="cut",
                        inputs=[InputRef(take=shot,slot="shot"),InputRef(take=shot,slot="shot")],
                        trims=[[0,24],[24,48]]))
    s.select(project, "cut", Selection(take=cut))
    b = import_card("variant", "red")
    s.select(project, "design", Selection(take=b["id"], expected=a["id"]))
    stale = s.store.selections(project)
    assert s.store.take(project, shot)["stale"] and s.store.take(project, cut)["stale"]
    s.rederive(project, Rederive(take=shot), "agent")
    result = s.work_once()
    if result["state"] != "succeeded":
        raise RuntimeError(f"See {root}: {result}")
    newshot = s.store.take(project, result["result"]["take"])
    assert not newshot["stale"] and not newshot["selected"]
    print(json.dumps({"status":"passed", "data":str(root), "project":project,
                      "skill_count":s.discover()["skill_count"], "initial_cut":cut,
                      "stale_selections":stale, "new_proposal":newshot["id"],
                      "note":"Synthetic cards only; this validates backend behavior, not generative quality."}, indent=2))


if __name__ == "__main__":
    main()
