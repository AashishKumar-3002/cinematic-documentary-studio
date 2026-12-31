"""Shared local Diffusers execution. Only trusted Python callers supply classes and options."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Interface:
    output: str
    fps: bool = False
    conditioning: str | None = None
    joint_audio: bool = False


FRAMES = Interface("pil")
FIRST_IMAGE = Interface("pil", conditioning="image")
CONDITIONS = Interface("np", fps=True, conditioning="conditions")
AUDIO_VIDEO = Interface("np", fps=True, joint_audio=True)


def load(pipeline_class, directory, dtype, **components):
    return pipeline_class.from_pretrained(str(directory), local_files_only=True,
                                          use_safetensors=True, torch_dtype=dtype, **components)


def infer(pipe, interface, take, size, count, fps, *, conditioning=None, offset=0, sampler=None):
    """Run one batch. Preserve prepared prompt embeddings and deterministic chunk seeds."""
    import torch
    prompts = getattr(pipe, "studio_prompts", None)
    if prompts is None:
        prompts = dict(prompt=take["prompt"], negative_prompt=take.get("negative", ""))
    kwargs = dict(prompts, width=size[0], height=size[1], num_frames=count,
                  num_inference_steps=take.get("steps", 30), output_type=interface.output,
                  generator=torch.Generator(device="cpu").manual_seed(take.get("seed", 0) + offset))
    if interface.fps:
        kwargs["frame_rate"] = float(fps)
    if interface.conditioning:
        if interface.conditioning == "image" and conditioning is None:
            raise ValueError("An opening image is required")
        kwargs[interface.conditioning] = conditioning
    elif conditioning is not None or "first" in take:
        raise ValueError("This pipeline cannot accept image conditioning")
    if interface.joint_audio:
        kwargs["return_dict"] = False
    with torch.inference_mode():
        result = pipe(**kwargs, **(sampler or {}))
    if interface.joint_audio:
        video, audio = result
        if audio is None or video is None:
            raise ValueError("Missing joint audio/video output")
        return video[0], audio[0]
    return result.frames[0]
