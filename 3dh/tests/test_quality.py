from threedh.models import MeshMetrics
from threedh.quality import score_metrics


def test_good_generic_mesh_scores_high():
    m = MeshMetrics(
        vertices=180_000,
        faces=350_000,
        components=3,
        degenerate_ratio=0.0002,
        watertight=True,
        has_uv=True,
        material_count=1,
        extent_ratio=0.3,
        file_size_bytes=9_000_000,
    )
    assert score_metrics(m, 350_000) > 90


def test_flat_broken_mesh_loses_score():
    m = MeshMetrics(
        vertices=100,
        faces=150,
        components=70,
        degenerate_ratio=0.5,
        watertight=False,
        has_uv=False,
        extent_ratio=0.0001,
        file_size_bytes=2000,
    )
    assert score_metrics(m, 350_000) < 55
