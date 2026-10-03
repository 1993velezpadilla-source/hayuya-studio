from __future__ import annotations

import math

import numpy as np


def maximum_weight_assignment(scores: np.ndarray) -> list[int]:
    """Assign each source row to a distinct render column using Hungarian O(n^2*m)."""
    scores = np.asarray(scores, dtype=np.float64)
    if scores.ndim != 2:
        raise ValueError("scores must be a 2D matrix")
    rows, cols = scores.shape
    if rows == 0:
        return []
    if rows > cols:
        raise ValueError("need at least as many rendered views as source images")

    # Hungarian algorithm for rectangular minimization (rows <= cols).
    max_score = float(np.max(scores)) if scores.size else 0.0
    cost = max_score - scores
    u = np.zeros(rows + 1, dtype=np.float64)
    v = np.zeros(cols + 1, dtype=np.float64)
    p = np.zeros(cols + 1, dtype=np.int32)
    way = np.zeros(cols + 1, dtype=np.int32)

    for i in range(1, rows + 1):
        p[0] = i
        j0 = 0
        minv = np.full(cols + 1, np.inf, dtype=np.float64)
        used = np.zeros(cols + 1, dtype=bool)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = np.inf
            j1 = 0
            for j in range(1, cols + 1):
                if used[j]:
                    continue
                cur = cost[i0 - 1, j - 1] - u[i0] - v[j]
                if cur < minv[j]:
                    minv[j] = cur
                    way[j] = j0
                if minv[j] < delta:
                    delta = minv[j]
                    j1 = j
            for j in range(cols + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break

    assignment = [-1] * rows
    for j in range(1, cols + 1):
        if p[j] > 0:
            assignment[p[j] - 1] = j - 1
    if any(index < 0 for index in assignment):
        raise RuntimeError("Hungarian assignment failed")
    return assignment


def circular_view_distance(a: int, b: int, views: int) -> float:
    if views <= 1:
        return 0.0
    raw = abs(int(a) - int(b)) % views
    wrapped = min(raw, views - raw)
    return float(wrapped / max(views / 2.0, 1.0))


def multiview_consistency(
    source_pair_similarity: np.ndarray,
    assigned_views: list[int],
    total_views: int,
) -> tuple[float, dict]:
    """Check that visually different source images map to meaningfully different angles."""
    source_pair_similarity = np.asarray(source_pair_similarity, dtype=np.float64)
    n = len(assigned_views)
    if n <= 1:
        return 100.0, {
            "source_diversity": 0.0,
            "assigned_angular_diversity": 0.0,
            "consistency": 1.0,
            "pairs": 0,
        }
    if source_pair_similarity.shape != (n, n):
        raise ValueError("source_pair_similarity must be NxN")

    source_diversities = []
    angular_distances = []
    weighted_alignment = []
    for i in range(n):
        for j in range(i + 1, n):
            source_diversity = float(
                np.clip(1.0 - source_pair_similarity[i, j], 0.0, 1.0)
            )
            angular = circular_view_distance(
                assigned_views[i], assigned_views[j], total_views
            )
            source_diversities.append(source_diversity)
            angular_distances.append(angular)

            # Similar source images are allowed to land on nearby views.
            # Distinct sources are expected to spread around the turntable.
            if source_diversity < 0.12:
                weighted_alignment.append(1.0)
            else:
                # Source appearance diversity is not a calibrated camera angle.
                # Three strongly different observations can legitimately be ~120°
                # apart, so map source diversity to a softer angular expectation.
                expected = max(0.16, 0.70 * source_diversity)
                weighted_alignment.append(
                    float(np.clip(angular / expected, 0.0, 1.0))
                )

    consistency = float(np.mean(weighted_alignment)) if weighted_alignment else 1.0
    metrics = {
        "source_diversity": round(float(np.mean(source_diversities)), 5),
        "assigned_angular_diversity": round(float(np.mean(angular_distances)), 5),
        "consistency": round(consistency, 5),
        "pairs": len(weighted_alignment),
    }
    return 100.0 * consistency, metrics
