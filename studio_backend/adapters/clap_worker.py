"""Offline Transformers 4.x CLAP scoring in an isolated environment."""
import json
import sys
import wave

import numpy as np
import torch
from transformers import ClapModel, ClapProcessor


def main(job):
    model = ClapModel.from_pretrained(job["model"], local_files_only=True).eval()
    processor = ClapProcessor.from_pretrained(job["model"], local_files_only=True)
    margins = []
    for path in job["files"]:
        with wave.open(path, "rb") as stream:
            data = np.frombuffer(stream.readframes(stream.getnframes()), "<i2")
            mono = data.reshape(-1, 2).mean(axis=1).astype("float32") / 32768
        inputs = processor(text=job["labels"], audios=mono, sampling_rate=48000,
                           padding=True, return_tensors="pt")
        with torch.inference_mode():
            logits = model(**inputs).logits_per_audio[0]
        margins.append(float(logits[0] - logits[1:].max()))
    print(json.dumps(margins, allow_nan=False))


if __name__ == "__main__":
    main(json.load(sys.stdin))
