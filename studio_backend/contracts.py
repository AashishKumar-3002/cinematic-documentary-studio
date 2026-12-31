"""Validated operation inputs, shared by HTTP, CLI and MCP."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field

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


class Bible(Contract):
    expected_revision: Annotated[int, Field(ge=0)]
    brief: Text
    style: Annotated[str, Field(max_length=8000)] = ""
    continuity: dict[Slug, Annotated[str, Field(max_length=4000)]] = Field(default_factory=dict, max_length=50)
    constraints: list[Annotated[str, Field(max_length=1000)]] = Field(default_factory=list, max_length=40)
    acceptance: list[Annotated[str, Field(max_length=1000)]] = Field(default_factory=list, max_length=40)


class InputRef(Contract):
    take: Digest
    # When supplied, this is a dependency on a particular selected slot,
    # not just a pinned historical take.
    slot: Slug | None = None


class Render(Contract):
    capability: Literal["video.hold", "video.compose", "video.generate", "video.animate"]
    slot: Slug
    inputs: list[InputRef] = Field(default_factory=list, max_length=64)
    prompt: Annotated[str, Field(max_length=8000)] = ""
    role: Literal["cinematic", "animation", "preview", "sync-audio", "image-to-video"] | None = None
    frames: Annotated[int, Field(ge=9, le=241)] | None = None
    bits: Literal[4, 8, 16] | None = None
    seed: Annotated[int, Field(ge=0, lt=2**31)] = 42
    timeout_seconds: Annotated[int, Field(ge=15, le=86400)] = 3600
    # Optional frame ranges for each composition input, converted to 24 fps.
    trims: list[list[int]] = Field(default_factory=list, max_length=64)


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
