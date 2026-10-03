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


def camera_direction(azimuth_deg: float, elevation_deg: float) -> np.ndarray:
    az = math.radians(float(azimuth_deg))
    el = math.radians(float(elevation_deg))
    direction = np.array(
        [
            math.cos(el) * math.cos(az),
            math.cos(el) * math.sin(az),
            math.sin(el),
        ],
        dtype=np.float64,
    )
    norm = float(np.linalg.norm(direction))
    if norm <= 1e-12:
        raise ValueError("invalid camera direction")
    return direction / norm


def spherical_camera_distance(a: dict, b: dict) -> float:
    """Normalized great-circle distance between camera directions: 0=same, 1=opposite."""
    va = camera_direction(a["azimuth_deg"], a["elevation_deg"])
    vb = camera_direction(b["azimuth_deg"], b["elevation_deg"])
    dot = float(np.clip(np.dot(va, vb), -1.0, 1.0))
    return float(math.acos(dot) / math.pi)


def multiview_consistency(
    source_pair_similarity: np.ndarray,
    assigned_views: list[int],
    total_views: int,
    view_metadata: list[dict] | None = None,
) -> tuple[float, dict]:
    """Check that visually different source images map to meaningfully different cameras."""
    source_pair_similarity = np.asarray(source_pair_similarity, dtype=np.float64)
    n = len(assigned_views)
    if n <= 1:
        return 100.0, {
            "source_diversity": 0.0,
            "assigned_angular_diversity": 0.0,
            "consistency": 1.0,
            "pairs": 0,
            "distance_mode": "spherical" if view_metadata else "circular",
        }
    if source_pair_similarity.shape != (n, n):
        raise ValueError("source_pair_similarity must be NxN")

    if view_metadata is not None:
        if len(view_metadata) < total_views:
            raise ValueError("view_metadata must describe every rendered view")
        view_distance = lambda a, b: spherical_camera_distance(
            view_metadata[int(a)], view_metadata[int(b)]
        )
        distance_mode = "spherical"
    else:
        view_distance = lambda a, b: circular_view_distance(a, b, total_views)
        distance_mode = "circular"

    source_diversities = []
    angular_distances = []
    weighted_alignment = []
    for i in range(n):
        for j in range(i + 1, n):
            source_diversity = float(
                np.clip(1.0 - source_pair_similarity[i, j], 0.0, 1.0)
            )
            angular = float(view_distance(assigned_views[i], assigned_views[j]))
            source_diversities.append(source_diversity)
            angular_distances.append(angular)

            if source_diversity < 0.12:
                weighted_alignment.append(1.0)
            else:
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
        "distance_mode": distance_mode,
    }
    return 100.0 * consistency, metrics


def duplicate_source_groups(
    source_pair_similarity: np.ndarray,
    threshold: float = 0.94,
) -> list[list[int]]:
    """Cluster near-duplicate source observations without assuming capture order."""
    sim = np.asarray(source_pair_similarity, dtype=np.float64)
    if sim.ndim != 2 or sim.shape[0] != sim.shape[1]:
        raise ValueError("source_pair_similarity must be square")
    n = sim.shape[0]
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(n):
        for j in range(i + 1, n):
            if float(sim[i, j]) >= threshold:
                union(i, j)

    grouped: dict[int, list[int]] = {}
    for index in range(n):
        grouped.setdefault(find(index), []).append(index)
    return sorted(grouped.values(), key=lambda group: group[0])


def assign_source_groups(
    score_matrix: np.ndarray,
    source_pair_similarity: np.ndarray,
    duplicate_threshold: float = 0.94,
) -> tuple[list[int], list[list[int]]]:
    """Assign distinct camera views to distinct source groups; duplicates may share a view."""
    scores = np.asarray(score_matrix, dtype=np.float64)
    groups = duplicate_source_groups(source_pair_similarity, duplicate_threshold)
    if not groups:
        return [], []
    grouped_scores = np.stack(
        [scores[group].mean(axis=0) for group in groups],
        axis=0,
    )
    group_views = maximum_weight_assignment(grouped_scores)
    assignments = [-1] * scores.shape[0]
    for group, view in zip(groups, group_views):
        for source_index in group:
            assignments[source_index] = int(view)
    if any(index < 0 for index in assignments):
        raise RuntimeError("grouped source assignment failed")
    return assignments, groups
