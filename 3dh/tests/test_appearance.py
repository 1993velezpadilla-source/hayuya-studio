from pathlib import Path

from threedh.appearance import (
    appearance_regression_reason,
    has_surface_appearance,
)
from threedh.models import Candidate, MeshMetrics


def candidate(
    *,
    has_uv: bool = False,
    materials: int = 0,
    textures: int = 0,
    channels=(),
    vertex_colors: bool = False,
):
    return Candidate(
        backend="fixture",
        seed=0,
        mesh_path=Path("fixture.glb"),
        metrics=MeshMetrics(
            has_uv=has_uv,
            has_vertex_colors=vertex_colors,
            material_count=materials,
            texture_count=textures,
            pbr_channels=list(channels),
        ),
    )


def test_appearance_requires_texture_uv_or_vertex_colors():
    assert has_surface_appearance(
        candidate(has_uv=True, materials=1, textures=1)
    )
    assert has_surface_appearance(candidate(vertex_colors=True))
    assert not has_surface_appearance(
        candidate(has_uv=True, materials=1, textures=0)
    )


def test_pbr_channel_loss_blocks_refined_candidate():
    parent = candidate(
        has_uv=True,
        materials=1,
        textures=3,
        channels=("base_color", "normal", "metallic_roughness"),
    )
    child = candidate(
        has_uv=True,
        materials=1,
        textures=1,
        channels=("base_color",),
    )
    reason = appearance_regression_reason(parent, child)
    assert reason is not None
    assert "normal" in reason
    assert "metallic_roughness" in reason


def test_equal_pbr_signature_is_preserved():
    parent = candidate(
        has_uv=True,
        materials=1,
        textures=2,
        channels=("base_color", "normal"),
    )
    child = candidate(
        has_uv=True,
        materials=1,
        textures=2,
        channels=("base_color", "normal"),
    )
    assert appearance_regression_reason(parent, child) is None
