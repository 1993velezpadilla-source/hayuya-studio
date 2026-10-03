from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from threedh.models import Candidate, GenerationRequest


class BackendError(RuntimeError):
    pass


class GeometryBackend(ABC):
    name: str

    @abstractmethod
    def available(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def generate(self, request: GenerationRequest, seed: int, work_dir: Path) -> Candidate:
        raise NotImplementedError


class RefinerBackend(ABC):
    name: str

    @abstractmethod
    def available(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def refine(self, candidate: Candidate, request: GenerationRequest, work_dir: Path) -> Candidate:
        raise NotImplementedError
