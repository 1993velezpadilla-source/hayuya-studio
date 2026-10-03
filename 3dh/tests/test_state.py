from pathlib import Path

from PIL import Image

from threedh.models import Candidate, GenerationRequest, MeshMetrics
from threedh.state import CandidateStore


def make_request(tmp_path):
    image = tmp_path / "input.png"
    Image.new("RGB", (8, 8), (10, 20, 30)).save(image)
    return GenerationRequest(images=[image], output_dir=tmp_path / "out")


def test_candidate_store_roundtrip(tmp_path):
    req = make_request(tmp_path)
    mesh = tmp_path / "mesh.glb"
    mesh.write_bytes(b"mesh")
    candidate = Candidate(
        backend="fixture",
        seed=13,
        mesh_path=mesh,
        score=88.5,
        metrics=MeshMetrics(vertices=10, faces=12, has_uv=True),
        metadata={"hello": "world"},
    )
    store = CandidateStore(tmp_path / "work", req)
    key = store.key("base", candidate.backend, candidate.seed)
    store.save(key, candidate)
    loaded = store.load(key)

    assert loaded is not None
    assert loaded.backend == "fixture"
    assert loaded.score == 88.5
    assert loaded.metrics.faces == 12
    assert loaded.metadata["hello"] == "world"


def test_candidate_store_invalidates_when_input_changes(tmp_path):
    req = make_request(tmp_path)
    mesh = tmp_path / "mesh.glb"
    mesh.write_bytes(b"mesh")
    store = CandidateStore(tmp_path / "work", req)
    key = store.key("base", "fixture", 0)
    store.save(key, Candidate(backend="fixture", seed=0, mesh_path=mesh))

    Image.new("RGB", (8, 8), (99, 20, 30)).save(req.images[0])
    changed = CandidateStore(tmp_path / "work", req)
    assert changed.load(key) is None
