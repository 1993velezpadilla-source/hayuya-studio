from __future__ import annotations

from dataclasses import asdict

from threedh.appearance import has_surface_appearance
from threedh.models import Candidate


def evaluate_aaa_gate(
    candidate: Candidate,
    *,
    min_score: float = 62.0,
    min_visual_score: float = 45.0,
    min_geometry_score: float = 55.0,
    require_texture: bool = True,
    require_gaussian_oracle: bool = True,
    min_multiview_consistency: float = 45.0,
    required_pbr_channels: tuple[str, ...] = (
        "base_color",
        "normal",
        "metallic_roughness",
    ),
) -> dict:
    reasons: list[str] = []
    metrics = candidate.metrics
    metadata = candidate.metadata

    if candidate.score < min_score:
        reasons.append(
            f"score {candidate.score:.3f} below minimum {min_score:.3f}"
        )
    if metrics.faces < 1_000:
        reasons.append(f"mesh has only {metrics.faces} faces")
    if metrics.extent_ratio < 0.015:
        reasons.append("mesh is nearly flat")
    if metrics.degenerate_ratio > 0.02:
        reasons.append(
            f"degenerate ratio {metrics.degenerate_ratio:.5f} exceeds 0.02"
        )

    blocked = metadata.get("selection_blocked_reason")
    if blocked:
        reasons.append(f"selection blocked: {blocked}")

    visual = metadata.get("visual_score")
    if visual is None:
        reasons.append("visual judge score missing")
    elif float(visual) < min_visual_score:
        reasons.append(
            f"visual score {float(visual):.3f} below {min_visual_score:.3f}"
        )

    geometry = metadata.get("render_geometry_score")
    if geometry is None:
        reasons.append("depth/normal geometry score missing")
    elif float(geometry) < min_geometry_score:
        reasons.append(
            f"render geometry score {float(geometry):.3f} "
            f"below {min_geometry_score:.3f}"
        )

    oracle = metadata.get("gaussian_oracle_score")
    if require_gaussian_oracle and oracle is None:
        reasons.append("Gaussian 3D oracle score missing")

    source_count = int(metadata.get("visual_source_count", 1) or 1)
    unique_observations = int(
        metadata.get("unique_source_observations", source_count) or source_count
    )
    multiview = metadata.get("multiview_consistency_score")
    if source_count > 1:
        if unique_observations <= 1:
            reasons.append(
                "multiple source files collapse to one unique camera observation"
            )
        if multiview is None:
            reasons.append("multi-view consistency score missing")
        elif float(multiview) < min_multiview_consistency:
            reasons.append(
                f"multi-view consistency {float(multiview):.3f} "
                f"below {min_multiview_consistency:.3f}"
            )

    if require_texture and not has_surface_appearance(candidate):
        reasons.append("final asset has no preserved surface appearance")

    available = set(metrics.pbr_channels)
    missing = sorted(set(required_pbr_channels) - available)
    if missing:
        reasons.append("missing required PBR channels: " + ",".join(missing))

    return {
        "passed": not reasons,
        "reasons": reasons,
        "score": candidate.score,
        "visual_score": visual,
        "render_geometry_score": geometry,
        "gaussian_oracle_score": oracle,
        "multiview_consistency_score": multiview,
        "source_count": source_count,
        "unique_source_observations": unique_observations,
        "metrics": asdict(metrics),
        "backend": candidate.backend,
        "seed": candidate.seed,
        "mesh_path": str(candidate.mesh_path),
    }
