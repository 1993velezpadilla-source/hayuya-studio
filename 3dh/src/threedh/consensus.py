from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh

from threedh.models import Candidate


def backend_family(name: str) -> str:
    base = str(name).split("+", 1)[0]
    if base.startswith("triposg"):
        return "triposg"
    if base.startswith("trellis"):
        return "trellis"
    return base.split("-", 1)[0]


def _normalize_points(points: np.ndarray) -> np.ndarray:
    points = np.asarray(points, dtype=np.float32)
    lo = np.quantile(points, 0.01, axis=0)
    hi = np.quantile(points, 0.99, axis=0)
    center = (lo + hi) * 0.5
    scale = float(np.max(hi - lo))
    if scale <= 1e-9:
        raise ValueError("degenerate geometry")
    return (points - center) / scale


def mesh_signature(path: Path, *, samples: int = 24000, resolution: int = 28) -> np.ndarray:
    loaded = trimesh.load(path, process=False, force="scene")
    meshes: list[trimesh.Trimesh] = []
    if isinstance(loaded, trimesh.Trimesh):
        meshes = [loaded]
    else:
        for geom in loaded.geometry.values():
            if isinstance(geom, trimesh.Trimesh) and len(geom.faces):
                meshes.append(geom)
    if not meshes:
        raise RuntimeError(f"no mesh geometry in {path}")

    mesh = trimesh.util.concatenate(meshes)
    state = np.random.get_state()
    np.random.seed(2026)
    try:
        points, _ = trimesh.sample.sample_surface(mesh, samples)
    finally:
        np.random.set_state(state)

    points = _normalize_points(points)
    clipped = np.clip(points, -0.55, 0.55)
    coords = ((clipped + 0.55) / 1.10 * resolution).astype(np.int32)
    coords = np.clip(coords, 0, resolution - 1)
    grid = np.zeros((resolution, resolution, resolution), dtype=np.uint8)
    grid[coords[:, 0], coords[:, 1], coords[:, 2]] = 1

    padded = np.pad(grid, 1)
    expanded = np.zeros_like(grid)
    for dx in range(3):
        for dy in range(3):
            for dz in range(3):
                expanded |= padded[
                    dx : dx + resolution,
                    dy : dy + resolution,
                    dz : dz + resolution,
                ]
    return expanded.astype(bool)


def signature_iou(a: np.ndarray, b: np.ndarray) -> float:
    union = np.logical_or(a, b).sum()
    if union == 0:
        return 0.0
    return float(np.logical_and(a, b).sum() / union)


def annotate_cross_engine_consensus(candidates: list[Candidate]) -> None:
    """Attach advisory cross-family agreement; never changes candidate scores."""
    signatures: dict[int, np.ndarray] = {}
    families = [backend_family(candidate.backend) for candidate in candidates]

    for index, candidate in enumerate(candidates):
        try:
            signatures[index] = mesh_signature(candidate.mesh_path)
        except Exception as exc:
            candidate.warnings.append(f"consensus signature failed: {exc}")

    for index, candidate in enumerate(candidates):
        own = signatures.get(index)
        if own is None:
            continue

        per_family: dict[str, float] = {}
        for other_index, other in enumerate(candidates):
            if other_index == index or other_index not in signatures:
                continue
            family = families[other_index]
            if family == families[index]:
                continue
            score = signature_iou(own, signatures[other_index])
            per_family[family] = max(per_family.get(family, 0.0), score)

        if not per_family:
            candidate.metadata["cross_engine_consensus_score"] = None
            candidate.metadata["cross_engine_consensus_families"] = {}
            continue

        consensus = 100.0 * float(np.mean(list(per_family.values())))
        candidate.metadata["cross_engine_consensus_score"] = round(consensus, 3)
        candidate.metadata["cross_engine_consensus_families"] = {
            family: round(value * 100.0, 3)
            for family, value in sorted(per_family.items())
        }
        if consensus < 22.0:
            candidate.warnings.append(
                "strong cross-engine geometry disagreement; treat result as high uncertainty"
            )
