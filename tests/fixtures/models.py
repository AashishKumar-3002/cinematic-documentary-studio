"""Minimal synthetic model bundle; no downloads or proprietary weights."""
import json
from tools import local_video_ai as ai


def stub_model(path):
    path.mkdir(exist_ok=True)
    (path / "model_index.json").write_text(json.dumps(ai.COMPONENTS))
    (path / "LICENSE").write_text("Test only")
    for k in ("scheduler", "tokenizer"):
        (path / k).mkdir()
        (path / k / (k + "_config.json")).write_text("{}")
    for key in ("vae", "text_encoder", "transformer"):
        (path / key).mkdir()
        (path / key / "config.json").write_text("{}")
        (path / key / "model.safetensors").write_bytes(b"fixture")
