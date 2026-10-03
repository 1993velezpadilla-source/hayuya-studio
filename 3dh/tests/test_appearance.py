from pathlib import Path

from threedh.appearance import has_surface_appearance
from threedh.models import Candidate, MeshMetrics


def candidate(has_uv: bool, materials: int):
    return Candidate(
        backend="fixture",
        seed=0,
        mesh_path=Path("fixture.glb"),
        metrics=MeshMetrics(has_uv=has_uv, material_count=materials),
    )


def test_appearance_requires_uv_and_material():
    assert has_surface_appearance(candidate(True, 1))
    assert not has_surface_appearance(candidate(False, 1))
    assert not has_surface_appearance(candidate(True, 0))
