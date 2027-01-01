"""Shared local provider selection, resource policies and owner-managed paths."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal
from contextlib import contextmanager

from pydantic import BaseModel, ConfigDict, Field


class ExecutionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    resource_mode: Literal["auto", "low", "balanced", "quality"] = "auto"
    mode: Literal["auto", "prefer", "strict"] = "auto"
    provider: str | None = Field(default=None, max_length=80)
    max_attempts: int = Field(default=4, ge=1, le=8)

    def candidates(self, available, *, lightweight=()):
        if self.mode == "auto" and self.provider is not None:
            raise ValueError("Use prefer or strict with an explicit provider")
        choices = list(dict.fromkeys(available))
        if self.mode == "strict":
            if self.provider not in choices:
                raise ValueError("Requested provider is not eligible for the task")
            choices = [self.provider]
        elif self.mode == "prefer":
            if self.provider not in choices:
                raise ValueError("Preferred provider is not eligible for the task")
            choices.remove(self.provider)
            choices.insert(0, self.provider)
        if self.resource_mode == "low":
            choices = [name for name in choices if name in lightweight]
        return choices[:self.max_attempts]


class RuntimeResource(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    python: str
    root: str | None = None


class ResourceRegistry(BaseModel):
    """Read exclusively from an owner-selected machine file, never from agent jobs."""
    model_config = ConfigDict(extra="forbid", strict=True)
    providers: dict[str, RuntimeResource] = Field(default_factory=dict)
    libraries: dict[str, str] = Field(default_factory=dict)
    allow_sound_downloads: bool = False
    allow_voice_downloads: bool = False
    allow_noncommercial: bool = False
    allow_reference_voices: bool = False

    @classmethod
    def load(cls, path=None):
        path = path or os.getenv("RUSHES_RESOURCE_CONFIG")
        return cls.model_validate_json(Path(path).expanduser().read_bytes()) if path else cls()

    def resolve(self, name):
        """Resolve alias/relative-file beneath a configured library, including symlinks."""
        alias, sep, leaf = name.partition("/")
        if not sep or alias not in self.libraries or not leaf:
            raise ValueError("Use a registered library alias and relative file")
        root = Path(self.libraries[alias]).expanduser().resolve(strict=True)
        candidate = Path(leaf)
        path = (root / candidate).resolve(strict=True)
        if candidate.is_absolute() or not path.is_relative_to(root) or not path.is_file():
            raise ValueError("Asset escapes registered library")
        return path

    @contextmanager
    def environment(self):
        # Only isolated worker/owner CLI calls enter this context.
        values = {}
        for name, provider in self.providers.items():
            if not name.replace("-", "").isalnum():
                raise ValueError("Invalid provider name in machine configuration")
            prefix = "RUSHES_" + name.upper().replace("-", "_")
            values[prefix+"_PYTHON"] = str(Path(provider.python).expanduser().absolute())
            if name == "qwen":
                values["STUDIO_QWEN_PYTHON"] = values[prefix+"_PYTHON"]
                if provider.root:
                    values["STUDIO_QWEN_MODEL"] = str(Path(provider.root).expanduser().absolute())
            if provider.root:
                values[prefix+"_ROOT"] = str(Path(provider.root).expanduser().absolute())
        old = {k: os.environ.get(k) for k in values}
        try:
            os.environ.update(values)
            yield
        finally:
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


AUDIO_PROVIDERS = {
    "mmaudio": {"tasks": ["effects", "ambience"], "video_conditioned": True, "cuda_free_mib": 8192},
    "thinksound": {"tasks": ["effects", "ambience"], "video_conditioned": True, "cuda_free_mib": 12288},
    "audiogen": {"tasks": ["effects", "ambience"], "video_conditioned": False, "cuda_free_mib": 8192,
                 "noncommercial": True},
    "chatterbox": {"tasks": ["dialogue"], "reference_required": True, "cuda_free_mib": 4096},
    "qwen": {"tasks": ["dialogue"], "local_voice_runtime": True},
    "piper-aligned": {"tasks": ["dialogue"], "lightweight": True},
    "recordings": {"tasks": ["effects", "ambience"], "lightweight": True},
    "clap": {"tasks": ["review"], "lightweight": False},
}
