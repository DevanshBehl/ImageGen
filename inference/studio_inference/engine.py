"""Engine contract. Nothing outside this package may depend on a specific backend."""
from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path


class EngineState(StrEnum):
    STOPPED = "stopped"
    STARTING = "starting"
    READY = "ready"
    BUSY = "busy"
    FAILED = "failed"


class ResidencyMode(StrEnum):
    PERSISTENT = "persistent"
    ADAPTIVE = "adaptive"
    LOW_MEMORY = "low_memory"


class EngineError(RuntimeError):
    """The backend failed; the message is safe to show and log."""


class GenerationCancelled(EngineError):
    """The backend confirmed that the generation stopped."""


@dataclass(frozen=True)
class GenerationRequest:
    prompt: str
    image: Path | None = None
    seed: int = 0
    references: tuple[Path, ...] = ()
    # Extra named workflow inputs, e.g. {"steps": 25}. Unknown names are rejected.
    settings: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class Progress:
    stage: str
    step: int | None = None
    total: int | None = None


@dataclass(frozen=True)
class GenerationResult:
    image: Path
    seconds: float
    # Wall time by workflow node class; model loading is included in the node that triggers it.
    stage_seconds: dict[str, float]


ProgressCallback = Callable[[Progress], None]


class ImageInferenceEngine(ABC):
    @abstractmethod
    def load(self) -> None: ...

    @abstractmethod
    def unload(self) -> None: ...

    @abstractmethod
    def abort(self) -> None:
        """Kill any work at once, from any thread. Call unload() before using the engine again."""

    @abstractmethod
    def generate(
        self,
        request: GenerationRequest,
        on_progress: ProgressCallback | None = None,
        cancel: threading.Event | None = None,
    ) -> GenerationResult: ...

    @abstractmethod
    def get_status(self) -> EngineState: ...

    @abstractmethod
    def describe(self) -> dict[str, object]:
        """What produces the images: backend version, model files and workflow."""

    @abstractmethod
    def get_memory_stats(self) -> dict[str, object]: ...
