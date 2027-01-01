"""Typed user/agent controls. Local executable/model paths are owner configuration."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from studio_backend.resources import ExecutionPolicy


class FinishingOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    resolution: Literal["source", "720p", "1080p", "4k"] = "1080p"
    fps: int | None = Field(default=None, ge=12, le=120)
    style: Literal["general", "cinematic", "documentary", "anime", "illustration", "commercial"] = "general"
    cadence: Literal["auto", "preserve", "smooth"] = "auto"
    upscaler: ExecutionPolicy = Field(default_factory=ExecutionPolicy)
    interpolator: ExecutionPolicy = Field(default_factory=ExecutionPolicy)
    window_frames: int = Field(default=24, ge=8, le=96)
    overlap: int = Field(default=4, ge=1, le=12)
    cuts: list[int] = Field(default_factory=list, max_length=10000)
    detect_cuts: bool = True
    faces: Literal["auto", "required", "off"] = "auto"
    compare: bool = False
    crf: int = Field(default=16, ge=12, le=24)

    @model_validator(mode="after")
    def validate_policy(self):
        if self.overlap * 2 >= self.window_frames:
            raise ValueError("Overlap must be smaller than half the window")
        if self.cuts != sorted(set(self.cuts)) or any(n <= 0 for n in self.cuts):
            raise ValueError("Cuts must be unique increasing frame indices above zero")
        for policy in (self.upscaler, self.interpolator):
            if (policy.mode == "auto") != (policy.provider is None):
                raise ValueError("Use prefer or strict with a named provider, or auto without one")
        return self
