"""Cast once on first synthesis. Preserve an established voice across cuts."""
import subprocess

from . import audio_sources, operations, audio_selection
import json


def render(folder, video, cue, voices, library, event, low, authorized, download, resolver, registry):
    attempts = event["attempts"] = []
    # All local choices first, then at most one explicit provisioning retry for Piper.
    queue = [(v,False) for v in voices] + ([(v,True) for v in voices if v.engine == "piper-aligned"] if download else [])
    for voice, provision in queue:
        attempt = {"provider": voice.engine}
        attempts.append(attempt)
        if low and voice.engine != "piper-aligned":
            attempt["skipped"] = "low-resource"
            continue
        if voice.engine == "chatterbox" and not authorized:
            attempt["skipped"] = "requires --authorized-chatterbox and authorized reference"
            continue
        work = folder / f"voice-{len(attempts)}"
        work.mkdir()
        try:
            if voice.engine == "chatterbox":
                ref = registry.resolve(voice.reference_alias) if voice.reference_alias else library / "voices" / (voice.name + ".wav")
                if not ref.is_file():
                    raise ValueError(f"Missing voice recording {ref.name}")
                attempt["admission"] = audio_selection.admitted("chatterbox")
                path = audio_sources.generate("chatterbox", work, video, cue, ref)
                event["voice_pin"] = dict(reference_sha256=operations.digest(ref))
            else:
                if provision:
                    from tools import neural_voice
                    if (neural_voice.runtime().is_file() and voice.name in neural_voice.CATALOG["voices"]
                            and not (neural_voice.home()/voice.name).exists()):
                        neural_voice.download(voice.name)
                        attempt["downloaded"] = True
                    else:
                        raise ValueError("Piper runtime unavailable or voice already present")
                operations.speech(work, dict(voice={**voice.model_dump(), "delivery":cue.delivery or voice.delivery}, prompt=cue.line))
                path = work / "voice.wav"
                event["voice_pin"] = json.loads((work/"operation-report.json").read_text(encoding="utf8"))["voice"]
                event["voice_pin"]["voice"].pop("delivery", None)
            if not resolver(path, 0, cue.duration):
                raise ValueError("Silent speech")
            if float(operations.probe(path)["format"]["duration"]) > cue.duration + .01:
                raise ValueError("Line would be truncated. Extend its slot or rerecord.")
            event["decision"] = voice.engine
            return path, voice
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            attempt["skipped"] = str(exc)[-300:]
    event["decision"] = "missing-dialogue"
    return None, None
