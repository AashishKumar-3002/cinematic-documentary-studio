"""Isolated local inference. Receives one JSON job via stdin and emits a WAV and timing report."""
import json
import os
from pathlib import Path
import sys
import unicodedata
import wave

import numpy as np

os.environ.update(OPENVINO_TELEMETRY_OPTOUT="1", HF_HUB_OFFLINE="1",
                  HF_HUB_DISABLE_TELEMETRY="1", TRANSFORMERS_OFFLINE="1")


def piper(job):
    import openvino as ov
    import espeakng_loader as loader
    from phonemizer.backend import EspeakBackend
    from phonemizer.backend.espeak.wrapper import EspeakWrapper
    EspeakWrapper.set_library(loader.get_library_path())
    EspeakWrapper.set_data_path(loader.get_data_path())
    path = job["model"]
    cfg = json.loads(Path(path+".json").read_text(encoding="utf8"))
    language = cfg["espeak"]["voice"]
    if language == "en":
        language = cfg.get("language",{}).get("code","en_US").lower().replace("_","-")
    backend = EspeakBackend(language, with_stress=True, preserve_punctuation=True)
    text = backend.phonemize([" ".join(job["text"].split())])[0].strip()
    table = cfg["phoneme_id_map"]
    phones = [p for p in unicodedata.normalize("NFD", text) if p in table and p not in "^$_"]
    if not phones or len(phones) > 500:
        raise ValueError("Use a short line in the voice's language")
    # A pad token follows every symbol. Include it in that symbol's duration.
    tokens = [("^", table["^"])] + [(p, table[p]+table["_"]) for p in phones] + [("$", table["$"])]
    ids = [i for _, values in tokens for i in values]
    core = ov.Core()
    model = core.read_model(path)
    model.add_outputs("/Ceil_output_0")
    infer = core.compile_model(model, "CPU", {"INFERENCE_NUM_THREADS": 4, "INFERENCE_PRECISION_HINT": "f32"})
    defaults = cfg["inference"]
    params = [defaults["noise_scale"], defaults["length_scale"]/job["speed"], defaults["noise_w"]]
    result = infer({"input": np.array([ids],np.int64), "input_lengths": np.array([len(ids)],np.int64),
                    "scales": np.array(params,np.float32)})
    samples, units = result[0].ravel(), result[1].ravel()
    if len(units) != len(ids) or not np.isfinite(units).all() or units.min() < 0 or units.sum() <= 0:
        raise ValueError("Invalid neural phoneme durations")
    edges = np.r_[0,np.rint(np.cumsum(units.astype(float))*len(samples)/units.sum()).astype(int)]
    timings, pos = [], 0
    for p, values in tokens:
        stop = pos+len(values)
        if edges[stop] > edges[pos]:
            timings.append([p, int(edges[pos]), int(edges[stop])])
        pos = stop
    return samples, cfg["audio"]["sample_rate"], timings


def qwen(job):
    import torch
    from qwen_tts import Qwen3TTSModel
    device = job["device"]
    model = Qwen3TTSModel.from_pretrained(job["model"], device_map=device,
                dtype=torch.float16 if device.startswith("cuda") else torch.float32,
                attn_implementation="eager", local_files_only=True)
    waves, rate = model.generate_custom_voice(text=job["text"], language=job["language"],
                    speaker=job["speaker"], instruct=job["instruction"])
    return np.asarray(waves[0]).reshape(-1), rate, []


def main(job):
    audio, rate, times = (piper if job["engine"] == "piper-aligned" else qwen)(job)
    if not len(audio) or not np.isfinite(audio).all() or np.max(np.abs(audio)) < .001:
        raise ValueError("Invalid or silent neural output")
    data = (audio*(29500 / np.max(np.abs(audio)))).round().astype("<i2")
    with wave.open("voice.wav","wb") as stream:
        stream.setparams((1,2,rate,0,"NONE",""))
        stream.writeframes(data.tobytes())
    Path("alignment.json").write_text(json.dumps(dict(rate=rate, samples=len(data), phones=times)),encoding="utf8")


if __name__ == "__main__":
    main(json.load(sys.stdin.buffer))
