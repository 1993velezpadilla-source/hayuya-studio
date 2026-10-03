import numpy as np

from threedh.matching import maximum_weight_assignment, multiview_consistency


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
