"""Run in the selected provider's isolated Python environment."""
import json
import sys


def main(job):
    import torch
    import torchaudio
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if job["provider"] == "audiogen":
        from audiocraft.models import AudioGen
        model = AudioGen.get_pretrained(job.get("root") or "facebook/audiogen-medium", device=device)
        model.set_generation_params(duration=job["duration"])
        samples = model.generate([job["text"]])[0]
        rate = model.sample_rate
    elif job["provider"] == "chatterbox":
        from chatterbox.tts import ChatterboxTTS
        model = (ChatterboxTTS.from_local(job["root"], device=device) if job.get("root")
                 else ChatterboxTTS.from_pretrained(device=device))
        samples = model.generate(job["text"], audio_prompt_path=job["reference"])
        rate = model.sr
    else:
        raise ValueError("Unknown audio provider")
    torchaudio.save(job["output"], samples.detach().cpu(), rate)


if __name__ == "__main__":
    main(json.load(sys.stdin))
