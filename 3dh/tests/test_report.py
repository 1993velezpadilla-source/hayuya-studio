import json
from pathlib import Path

from PIL import Image

from threedh.models import Candidate, MeshMetrics
from threedh.report import candidate_diagnostics, create_contact_sheet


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


def test_contact_sheet_accepts_spherical_view_metadata(tmp_path):
    render_dir = tmp_path / "renders"
    render_dir.mkdir()
    Image.new("RGB", (32, 32), (100, 120, 140)).save(
        render_dir / "view-000.png"
    )
    Image.new("RGB", (32, 32), (140, 120, 100)).save(
        render_dir / "view-001.png"
    )
    (render_dir / "views.json").write_text(
        json.dumps(
            {
                "views": [
                    {"index": 0, "azimuth_deg": 0.0, "elevation_deg": -30.0},
                    {"index": 1, "azimuth_deg": 90.0, "elevation_deg": 30.0},
                ]
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "sheet.jpg"
    result = create_contact_sheet(render_dir, output, columns=2, thumb_size=64)
    assert result == output
    assert output.is_file()
    assert Image.open(output).size[0] == 128
