from pathlib import Path

from threedh.backends.base import GeometryBackend
from threedh.models import Candidate, GenerationRequest
from threedh.pipeline import ThreeDHEngine


class FakeBackend(GeometryBackend):
    def __init__(self, name: str, score_hint: int):
        self.name = name
        self.score_hint = score_hint

    def available(self) -> bool:
        return True

    def generate(self, request: GenerationRequest, seed: int, work_dir: Path) -> Candidate:
        raise NotImplementedError


def test_request_rejects_empty_images(tmp_path):
    req = GenerationRequest(images=[], output_dir=tmp_path)
    try:
        req.validate()
    except ValueError as exc:
        assert "at least one image" in str(exc)
    else:
        raise AssertionError("expected validation error")


def test_engine_keeps_custom_backends(tmp_path):
    engine = ThreeDHEngine(tmp_path, generators=[FakeBackend("a", 1)], refiner=None)
    assert [b.name for b in engine.generators] == ["a"]
