import numpy as np

from threedh.matching import (
    assign_source_groups,
    duplicate_source_groups,
    maximum_weight_assignment,
    multiview_consistency,
    spherical_camera_distance,
)


def test_assignment_prevents_all_sources_reusing_same_render():
    scores = np.array(
        [
            [0.99, 0.95, 0.10, 0.10],
            [0.98, 0.94, 0.10, 0.10],
            [0.97, 0.20, 0.93, 0.10],
        ]
    )
    assignment = maximum_weight_assignment(scores)
    assert len(set(assignment)) == 3
    assert assignment[2] == 2


def test_multiview_consistency_rewards_diverse_sources_spread_around_turntable():
    source_similarity = np.array(
        [
            [1.0, 0.15, 0.20],
            [0.15, 1.0, 0.10],
            [0.20, 0.10, 1.0],
        ]
    )
    good, _ = multiview_consistency(source_similarity, [0, 8, 16], 24)
    bad, _ = multiview_consistency(source_similarity, [0, 1, 2], 24)
    assert good > 90
    assert good > bad + 40


def test_multiview_consistency_allows_duplicate_source_photos_near_same_angle():
    source_similarity = np.array(
        [
            [1.0, 0.97],
            [0.97, 1.0],
        ]
    )
    score, metrics = multiview_consistency(source_similarity, [4, 5], 24)
    assert score == 100.0
    assert metrics["source_diversity"] < 0.12


def test_spherical_camera_distance_sees_elevation_difference():
    a = {"azimuth_deg": 0.0, "elevation_deg": -30.0}
    b = {"azimuth_deg": 0.0, "elevation_deg": 30.0}
    c = {"azimuth_deg": 180.0, "elevation_deg": 30.0}
    assert 0.30 < spherical_camera_distance(a, b) < 0.35
    assert spherical_camera_distance(a, c) > 0.65


def test_multiview_consistency_uses_spherical_camera_metadata():
    source_similarity = np.array(
        [
            [1.0, 0.20],
            [0.20, 1.0],
        ]
    )
    views = [
        {"azimuth_deg": 0.0, "elevation_deg": -30.0},
        {"azimuth_deg": 0.0, "elevation_deg": 30.0},
        {"azimuth_deg": 180.0, "elevation_deg": 30.0},
    ]
    spread, metrics = multiview_consistency(
        source_similarity,
        [0, 2],
        3,
        view_metadata=views,
    )
    collapsed, _ = multiview_consistency(
        source_similarity,
        [0, 1],
        3,
        view_metadata=views,
    )
    assert metrics["distance_mode"] == "spherical"
    assert spread > collapsed


def test_duplicate_source_groups_cluster_near_identical_inputs():
    similarity = np.array(
        [
            [1.0, 0.97, 0.20],
            [0.97, 1.0, 0.22],
            [0.20, 0.22, 1.0],
        ]
    )
    assert duplicate_source_groups(similarity) == [[0, 1], [2]]


def test_group_assignment_allows_duplicate_sources_to_share_camera():
    scores = np.array(
        [
            [0.98, 0.10, 0.05],
            [0.97, 0.11, 0.05],
            [0.10, 0.95, 0.05],
        ]
    )
    similarity = np.array(
        [
            [1.0, 0.98, 0.10],
            [0.98, 1.0, 0.12],
            [0.10, 0.12, 1.0],
        ]
    )
    assignment, groups = assign_source_groups(scores, similarity)
    assert groups == [[0, 1], [2]]
    assert assignment[0] == assignment[1]
    assert assignment[2] != assignment[0]
