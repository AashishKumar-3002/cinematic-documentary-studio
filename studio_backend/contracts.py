"""Validated operation inputs, shared by HTTP, CLI and MCP."""
from __future__ import annotations

from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .resources import ExecutionPolicy
from .finishing.options import FinishingOptions

Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Text = Annotated[str, Field(min_length=1, max_length=24000)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class CreateProject(Contract):
    project: Slug
    title: Annotated[str, Field(min_length=1, max_length=200)]
    workflow: Slug = "custom"
    mode: Literal["assisted", "autonomous"] = "assisted"


class VisualSubject(Contract):
    kind: Literal["character", "prop", "environment"]
    description: Annotated[str, Field(min_length=1, max_length=600)]
    # Explicit video timestamp; None selects the middle of the source video.
    seconds: float | None = Field(default=None, ge=0, le=86400, allow_inf_nan=False)


class VisualAnchor(VisualSubject):
    take: Digest


class VisualReference(VisualSubject):
    entity: Slug
    input_index: int = Field(ge=0, le=3)
    # Only require features that should actually be visible in this shot.
    visible_details: Annotated[str, Field(min_length=1, max_length=400)]


class OpeningCrop(Contract):
    """Normalized region in the canonical frame, applied before inference."""
    x: float = Field(ge=0, lt=1, allow_inf_nan=False)
    y: float = Field(ge=0, lt=1, allow_inf_nan=False)
    width: float = Field(gt=0, le=1, allow_inf_nan=False)
    height: float = Field(gt=0, le=1, allow_inf_nan=False)

    @model_validator(mode="after")
    def inside_frame(self):
        if self.x + self.width > 1 + 1e-9 or self.y + self.height > 1 + 1e-9:
            raise ValueError("Opening crop crosses the canonical frame boundary")
        return self


class VisualContinuity(Contract):
    primary: Slug
    references: list[VisualReference] = Field(min_length=1, max_length=4)
    review_mode: Literal["manual", "local-vision"] = "manual"
    require_audio: bool = False
    # The full canonical image remains the identity evidence, even when an
    # in-camera detail view of that same source conditions a new shot.
    opening_crop: OpeningCrop | None = None
    # Optional additional managed image (not a canonical identity reference).
    # The same index is relative to the reference inputs in a review job.
    opening_input_index: int | None = Field(default=None, ge=0, le=4)
    framing: Annotated[str, Field(max_length=600)] = ""


class Bible(Contract):
    expected_revision: Annotated[int, Field(ge=0)]
    brief: Text
    style: Annotated[str, Field(max_length=8000)] = ""
    continuity: dict[Slug, Annotated[str, Field(max_length=4000)]] = Field(default_factory=dict, max_length=50)
    visual_anchors: dict[Slug, VisualAnchor] = Field(default_factory=dict, max_length=32)
    constraints: list[Annotated[str, Field(max_length=1000)]] = Field(default_factory=list, max_length=40)
    acceptance: list[Annotated[str, Field(max_length=1000)]] = Field(default_factory=list, max_length=40)


class InputRef(Contract):
    take: Digest
    # When supplied, this is a dependency on a particular selected slot,
    # not just a pinned historical take.
    slot: Slug | None = None


class GenerationOptions(Contract):
    workflow: Slug | None = None
    retry_vision: Literal["off", "optional", "required"] = "off"
    quality: Literal["preview", "production"] = "preview"
    negative_prompt: Annotated[str, Field(max_length=2000)] | None = None
    steps: Annotated[int, Field(ge=20, le=80)] | None = None


class Render(Contract):
    capability: Literal["video.hold", "video.compose", "video.generate", "video.animate",
                        "video.finish", "video.sound", "video.review", "audio.speech",
                        "video.audio-direct", "audio.plan",
                        "production.plan", "production.film", "production.episode",
                        "character.performance", "video.lipsync", "video.native"]
    slot: Slug
    inputs: list[InputRef] = Field(default_factory=list, max_length=64)
    prompt: Annotated[str, Field(max_length=24000)] = ""
    context: Annotated[str, Field(max_length=8000)] = ""
    role: Literal["cinematic", "animation", "preview", "sync-audio", "image-to-video"] | None = None
    frames: Annotated[int, Field(ge=9, le=241)] | None = None
    bits: Literal[4, 8, 16] | None = None
    seed: Annotated[int, Field(ge=0, lt=2**31)] = 42
    timeout_seconds: Annotated[int, Field(ge=15, le=86400)] = 3600
    memory_wait_seconds: Annotated[int, Field(ge=0, le=86400)] | None = None
    # Optional frame ranges for each composition input, converted to 24 fps.
    trims: list[list[int]] = Field(default_factory=list, max_length=64)
    generation: GenerationOptions | None = None
    finishing: FinishingOptions | None = None
    production: ProductionOptions | None = None
    voice: VoiceOptions | None = None
    sound: SoundOptions | None = None
    audio_direction: AudioDirection | None = None
    review: ReviewOptions | None = None
    visual_continuity: VisualContinuity | None = None
    performance: PerformanceOptions | None = None
    lipsync: LipsyncOptions | None = None
    native: NativeOptions | None = None


class Selection(Contract):
    take: Digest
    expected: Digest | None = None


class UndoSelection(Contract):
    expected: Digest


class Feedback(Contract):
    take: Digest
    note: Annotated[str, Field(min_length=1, max_length=4000)]
    time_seconds: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None
    decision: Literal["note", "revise", "reject", "approve"] = "note"


class Rederive(Contract):
    # Keep the source take immutable; resolve its named input slots to current selections.
    take: Digest
    seed: Annotated[int, Field(ge=0, lt=2**31)] | None = None
    prompt: Annotated[str, Field(min_length=1, max_length=8000)] | None = None


class ProductionOptions(Contract):
    studio: Slug | None = None
    format: Literal["film", "episode"] = "film"
    quality: Literal["preview", "production"] = "production"
    upscaler: Literal["auto", "neural", "regional", "lanczos", "realesrgan"] = "auto"
    vision: Literal["off", "auto", "advisory", "required"] = "auto"
    audio: Literal["source", "auto", "narrate"] = "auto"
    max_shots: Annotated[int, Field(ge=1, le=1000)] = 24
    max_renders: Annotated[int, Field(ge=1, le=8)] = 1
    scene_beats: Annotated[int, Field(ge=1, le=24)] = 4
    # Clip input order can be mapped to explicitly numbered beats.
    clip_beats: list[Annotated[int, Field(ge=1, le=1000)]] = Field(default_factory=list, max_length=64)
    faces: Literal["auto", "required", "off"] = "auto"


class VoiceOptions(Contract):
    # Named, installed voice only; no remote model, reference cloning or arbitrary path.
    name: Slug | None = None
    engine: Literal["piper-aligned", "neural", "qwen"] = "piper-aligned"
    speaker: Annotated[str, Field(min_length=1,max_length=100)] | None = None
    language: Annotated[str, Field(min_length=1,max_length=100)] = "Auto"
    delivery: Annotated[str, Field(max_length=400)] = ""
    speed: Annotated[float, Field(ge=0.7, le=1.5, allow_inf_nan=False)] = 1.0


class SpatialOptions(Contract):
    # Point source relative to listener; omit for stereo ambience/music.
    pan_start: float = Field(default=0, ge=-1, le=1, allow_inf_nan=False)
    pan_end: float | None = Field(default=None, ge=-1, le=1, allow_inf_nan=False)
    distance_start_m: float = Field(default=1, gt=0, le=10000, allow_inf_nan=False)
    distance_end_m: float | None = Field(default=None, gt=0, le=10000, allow_inf_nan=False)


class AudioCue(Contract):
    key: Slug
    kind: Literal["bed", "effect", "dialogue"]
    start: float = Field(ge=0, le=86400, allow_inf_nan=False)
    duration: float = Field(gt=0, le=600, allow_inf_nan=False)
    description: str = Field(default="", max_length=800)
    movement: str = Field(default="", max_length=200)
    position: SpatialOptions | None = None
    gain: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    speaker: Slug | None = None
    line: str = Field(default="", max_length=1000)
    delivery: str = Field(default="", max_length=400)
    missing: bool = False
    # Source position inside an explicitly supplied managed recording.
    source_start: float = Field(default=0, ge=0, le=86400, allow_inf_nan=False)
    native_gain: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    asset_index: int | None = Field(default=None, ge=1, le=63)
    asset_alias: str | None = Field(default=None, min_length=1, max_length=300)
    policy: ExecutionPolicy | None = None


class ReferenceVoice(Contract):
    engine: Literal["chatterbox"]
    name: Slug
    reference_alias: str | None = Field(default=None, max_length=300)


class AudioScore(Contract):
    # Preserve native sound unless an explicitly planned complete scene mix
    # is requested. Never infer permission to mute speech from noisy audio.
    native_mix: Literal["preserve", "replace"] = "preserve"
    cast: dict[Slug, VoiceOptions | ReferenceVoice] = Field(default_factory=dict, max_length=32)
    voice_fallbacks: dict[Slug, Annotated[list[VoiceOptions | ReferenceVoice], Field(max_length=3)]] = Field(default_factory=dict, max_length=32)
    cues: list[AudioCue] = Field(default_factory=list, max_length=16)


class AudioDirection(Contract):
    memory_wait_seconds: int = Field(default=0, ge=0, le=86400)
    score: AudioScore = Field(default_factory=AudioScore)
    policy: ExecutionPolicy = Field(default_factory=ExecutionPolicy)
    vision: bool = False
    clap: bool = False
    allow_downloads: bool = False
    allow_voice_downloads: bool = False
    noncommercial: bool = False
    reference_voices: bool = False
    # An earlier managed audio.plan/report input containing audio bible state.
    previous_index: int | None = Field(default=None, ge=1, le=63)


class SoundLayer(Contract):
    label: Slug
    start: float = Field(default=0, ge=0, le=86400, allow_inf_nan=False)
    duration: float | None = Field(default=None, gt=0, le=86400, allow_inf_nan=False)
    gain: float = Field(default=1, ge=0, le=1, allow_inf_nan=False)
    loop: bool = False
    fade: float = Field(default=0, ge=0, le=10, allow_inf_nan=False)
    spatial: SpatialOptions | None = None


class NativeDuck(Contract):
    start: float = Field(ge=0, le=86400, allow_inf_nan=False)
    duration: float = Field(gt=0, le=86400, allow_inf_nan=False)
    gain: float = Field(ge=0, le=1, allow_inf_nan=False)


class SoundOptions(Contract):
    native_ducks: list[NativeDuck] = Field(default_factory=list, max_length=16)
    layers: list[SoundLayer] = Field(default_factory=list, max_length=16)
    mode: Literal["mix", "replace"] = "mix"
    source_gain: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)] = 0.65
    added_gain: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)] = 1.0


class ReviewOptions(Contract):
    equal_shots: int = Field(default=1, ge=1, le=6)
    motion: Literal["auto", "hold", "moving"] = "auto"
    require_audio: bool = False
    sharpness: Literal["off", "advisory", "required"] = "off"
    vision: Literal["off", "optional", "required"] = "off"


class PerformanceOptions(Contract):
    motion: Literal["idle", "nod", "walk", "run", "wave", "reach", "point", "shrug", "dance", "think"] = "idle"
    expression: Literal["neutral", "happy", "surprised", "angry", "worried", "tired", "focused"] = "neutral"
    frames: Annotated[int, Field(ge=12, le=1440)] = 48
    shell: Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")] = "#ff8060"
    scale: Annotated[float, Field(ge=0.25, le=1.5, allow_inf_nan=False)] = 1.0


class MouthKey(Contract):
    frame: Annotated[int, Field(ge=0)]
    box: list[Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]] = Field(min_length=4,max_length=4)


class LipsyncOptions(Contract):
    start_frame: Annotated[int, Field(ge=0)] = 0
    frames: Annotated[int, Field(ge=1, le=1440)]
    keys: list[MouthKey] = Field(min_length=1, max_length=1440)
    # Optional user-supplied mouth atlas: one image per listed shape, in input order.
    atlas_shapes: list[Literal["X","A","B","C","D","E","F","G","H"]] = Field(default_factory=list,max_length=9)
    shapes: Annotated[str, Field(pattern=r"^[XABCDEFGH]*$",max_length=1440)] = ""


class NativeOptions(Contract):
    frames: Annotated[int, Field(ge=1, le=1440)] = 48
    first: Annotated[int, Field(ge=0)] = 1
    width: Annotated[int, Field(ge=64, le=3840)] = 960
    height: Annotated[int, Field(ge=64, le=2160)] = 540
    need: Literal["hold", "motion", "performance"] = "motion"
    film: Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,63}$")] | None = None


class StepInput(Contract):
    # Exactly one of an existing take or an earlier step; resolved in the service.
    take: Digest | None = None
    step: Slug | None = None
    slot: Slug | None = None


class ProductionStep(Contract):
    id: Slug
    operation: Render
    sources: list[StepInput] = Field(default_factory=list, max_length=64)
    attempts: Annotated[int, Field(ge=1, le=8)] = 1


class ProductionRun(Contract):
    title: Annotated[str, Field(min_length=1, max_length=200)]
    expected_revision: Annotated[int, Field(ge=0)]
    steps: list[ProductionStep] = Field(min_length=1, max_length=256)
    # An owner must explicitly authorize unattended draft selection.
    policy: Literal["manual", "technical-preview", "local-vision"] = "manual"


class RunDraft(Contract):
    title: Annotated[str, Field(min_length=1, max_length=200)]
    prompt: Text
    expected_revision: Annotated[int, Field(ge=0)]
    production: ProductionOptions = Field(default_factory=ProductionOptions)
    finishing: FinishingOptions | None = None
    frames: Annotated[int, Field(ge=9, le=241)] | None = None
    bits: Literal[4, 8, 16] | None = None
    timeout_seconds: Annotated[int, Field(ge=15, le=86400)] = 3600
    policy: Literal["manual", "technical-preview", "local-vision"] = "manual"
    sound: SoundOptions | None = None
    tracks: list[InputRef] = Field(default_factory=list, max_length=16)
    footage: list[InputRef] = Field(default_factory=list, max_length=64)


class RunDecision(Contract):
    take: Digest
    action: Literal["accept", "reject"]
    note: Annotated[str, Field(min_length=1, max_length=4000)]


# Resolve shared option contracts after all declarations.
Render.model_rebuild()
ProductionStep.model_rebuild()
ProductionRun.model_rebuild()
