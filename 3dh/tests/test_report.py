from pathlib import Path

from threedh.models import Candidate, MeshMetrics
from threedh.report import candidate_diagnostics


def test_report_localizes_weakest_source_and_multiview_failure():
    candidate = Candidate(
        backend="fixture",
        seed=7,
        mesh_path=Path("fixture.glb"),
        score=60.0,
        metrics=MeshMetrics(
            vertices=10000,
            faces=20000,
            extent_ratio=0.2,
            degenerate_ratio=0.0,
        ),
        metadata={
            "visual_source_count": 3,
            "visual_score": 40.0,
            "render_geometry_score": 70.0,
            "multiview_consistency_score": 20.0,
            "visual_matches": [
                {"combined": 0.80, "silhouette": 0.85, "color": 0.60, "view": 0, "angle_degrees": 0},
                {"combined": 0.30, "silhouette": 0.25, "color": 0.45, "view": 8, "angle_degrees": 120},
                {"combined": 0.70, "silhouette": 0.75, "color": 0.55, "view": 16, "angle_degrees": 240},
            ],
        },
    )
    report = candidate_diagnostics(candidate)
    assert report["worst_source_match"]["source_index"] == 1
    codes = {issue["code"] for issue in report["issues"]}
    assert "low_visual_score" in codes
    assert "low_multiview_consistency" in codes
    assert "weakest_source_match" in codes
