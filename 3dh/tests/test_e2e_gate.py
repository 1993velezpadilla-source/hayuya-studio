from pathlib import Path

from threedh.e2e import evaluate_aaa_gate
from threedh.models import Candidate, MeshMetrics


def good_candidate():
    return Candidate(
        backend="fixture",
        seed=0,
        mesh_path=Path("fixture.glb"),
        score=82.0,
        metrics=MeshMetrics(
            vertices=250_000,
            faces=480_000,
            degenerate_ratio=0.0002,
            extent_ratio=0.22,
            has_uv=True,
            material_count=1,
            texture_count=3,
            pbr_channels=[
                "base_color",
                "normal",
                "metallic_roughness",
            ],
        ),
        metadata={
            "visual_score": 76.0,
            "render_geometry_score": 88.0,
            "gaussian_oracle_score": 71.0,
        },
    )


def test_aaa_gate_accepts_complete_candidate():
    report = evaluate_aaa_gate(good_candidate())
    assert report["passed"]
    assert report["reasons"] == []


def test_aaa_gate_rejects_pbr_regression():
    candidate = good_candidate()
    candidate.metrics.pbr_channels = ["base_color"]
    report = evaluate_aaa_gate(candidate)
    assert not report["passed"]
    assert any("missing required PBR" in reason for reason in report["reasons"])


def test_aaa_gate_rejects_missing_visual_judge():
    candidate = good_candidate()
    candidate.metadata.pop("visual_score")
    report = evaluate_aaa_gate(candidate)
    assert not report["passed"]
    assert "visual judge score missing" in report["reasons"]


def test_aaa_gate_rejects_missing_gaussian_oracle():
    candidate = good_candidate()
    candidate.metadata.pop("gaussian_oracle_score")
    report = evaluate_aaa_gate(candidate)
    assert not report["passed"]
    assert "Gaussian 3D oracle score missing" in report["reasons"]


def test_aaa_gate_rejects_collapsed_multiview_assignment():
    candidate = good_candidate()
    candidate.metadata["visual_source_count"] = 3
    candidate.metadata["multiview_consistency_score"] = 22.0
    report = evaluate_aaa_gate(candidate)
    assert not report["passed"]
    assert any(
        "multi-view consistency" in reason
        for reason in report["reasons"]
    )


def test_aaa_gate_accepts_strong_multiview_assignment():
    candidate = good_candidate()
    candidate.metadata["visual_source_count"] = 3
    candidate.metadata["multiview_consistency_score"] = 88.0
    report = evaluate_aaa_gate(candidate)
    assert report["passed"]


def test_aaa_gate_rejects_duplicate_files_as_fake_multiview():
    candidate = good_candidate()
    candidate.metadata["visual_source_count"] = 3
    candidate.metadata["unique_source_observations"] = 1
    candidate.metadata["multiview_consistency_score"] = 100.0
    report = evaluate_aaa_gate(candidate)
    assert not report["passed"]
    assert any(
        "one unique camera observation" in reason
        for reason in report["reasons"]
    )
