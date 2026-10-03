from __future__ import annotations

import math
from pathlib import Path

from threedh.models import Candidate, MeshMetrics

MASTER_DENSITY_REFERENCE_FACES = 350_000

_PBR_TEXTURE_ATTRS = {
    "baseColorTexture": "base_color",
    "metallicRoughnessTexture": "metallic_roughness",
    "normalTexture": "normal",
    "occlusionTexture": "occlusion",
    "emissiveTexture": "emissive",
}


def _material_texture_channels(material) -> tuple[set[str], int]:
    if material is None:
        return set(), 0
    channels: set[str] = set()
    count = 0
    for attr, channel in _PBR_TEXTURE_ATTRS.items():
        try:
            if getattr(material, attr, None) is not None:
                channels.add(channel)
                count += 1
        except Exception:
            pass
    try:
        image = getattr(material, "image", None)
        if image is not None and "base_color" not in channels:
            channels.add("base_color")
            count += 1
    except Exception:
        pass
    return channels, count


def inspect_mesh(path: Path) -> MeshMetrics:
    import numpy as np
    import trimesh

    loaded = trimesh.load(path, process=False, force="scene")
    meshes: list[trimesh.Trimesh] = []
    if isinstance(loaded, trimesh.Trimesh):
        meshes = [loaded]
    else:
        for geom in loaded.geometry.values():
            if isinstance(geom, trimesh.Trimesh):
                meshes.append(geom)
    if not meshes:
        return MeshMetrics(
            file_size_bytes=path.stat().st_size if path.exists() else 0
        )

    has_uv = False
    has_vertex_colors = False
    material_tokens: set[str] = set()
    pbr_channels: set[str] = set()
    texture_count = 0

    for index, geom in enumerate(meshes):
        try:
            uv = getattr(geom.visual, "uv", None)
            if uv is not None and len(uv) == len(geom.vertices):
                has_uv = True
        except Exception:
            pass

        try:
            colors = getattr(geom.visual, "vertex_colors", None)
            if colors is not None and len(colors) == len(geom.vertices):
                has_vertex_colors = True
        except Exception:
            pass

        try:
            material = getattr(geom.visual, "material", None)
            if material is not None:
                name = getattr(material, "name", None)
                material_tokens.add(str(name) if name else f"material-{index}")
                channels, count = _material_texture_channels(material)
                pbr_channels.update(channels)
                texture_count += count
        except Exception:
            pass

    mesh = trimesh.util.concatenate(meshes)
    faces = len(mesh.faces)
    vertices = len(mesh.vertices)
    if faces:
        try:
            components = len(mesh.split(only_watertight=False))
        except Exception:
            # Component count is a soft quality feature. Never make the
            # entire asset inspection fail because an optional graph engine
            # is unavailable; scene geometry count is a conservative fallback.
            components = max(1, len(meshes))
    else:
        components = 0
    try:
        degenerate = ~mesh.nondegenerate_faces()
        degenerate_ratio = (
            float(np.mean(degenerate)) if len(degenerate) else 0.0
        )
    except Exception:
        degenerate_ratio = 0.0

    extents = np.asarray(mesh.bounding_box.extents, dtype=float)
    positive = extents[extents > 1e-9]
    extent_ratio = (
        float(positive.min() / positive.max())
        if positive.size == 3
        else 0.0
    )

    return MeshMetrics(
        vertices=vertices,
        faces=faces,
        components=components,
        degenerate_ratio=degenerate_ratio,
        watertight=bool(mesh.is_watertight),
        has_uv=has_uv,
        has_vertex_colors=has_vertex_colors,
        material_count=len(material_tokens),
        texture_count=texture_count,
        pbr_channels=sorted(pbr_channels),
        extent_ratio=extent_ratio,
        file_size_bytes=path.stat().st_size,
    )


def score_metrics(m: MeshMetrics, target_faces: int) -> float:
    """Score generic mesh health without encoding any object/category assumptions."""
    if m.vertices <= 0 or m.faces <= 0:
        return 0.0

    density_reference = (
        target_faces if target_faces >= 1_000 else MASTER_DENSITY_REFERENCE_FACES
    )

    score = 33.0
    density = min(
        1.0,
        math.log10(max(m.faces, 10)) / math.log10(density_reference),
    )
    score += 25.0 * density

    if m.components <= 8:
        score += 12.0
    elif m.components <= 32:
        score += 6.0

    score += 12.0 * max(
        0.0, 1.0 - min(1.0, m.degenerate_ratio * 20.0)
    )
    score += 8.0 * min(1.0, m.extent_ratio / 0.08)
    score += 3.0 if m.has_uv else 0.0
    score += 2.0 if m.has_vertex_colors or m.texture_count > 0 else 0.0
    score += min(3.0, 0.75 * len(m.pbr_channels))
    score += 2.0 if m.watertight else 0.0
    score += 2.0 if m.file_size_bytes > 32_000 else 0.0
    return max(0.0, min(100.0, score))


def evaluate(candidate: Candidate, target_faces: int) -> Candidate:
    candidate.metrics = inspect_mesh(candidate.mesh_path)
    candidate.score = score_metrics(candidate.metrics, target_faces)
    if candidate.metrics.faces < 1_000:
        candidate.warnings.append("mesh has fewer than 1k faces")
    if candidate.metrics.degenerate_ratio > 0.02:
        candidate.warnings.append("high degenerate-face ratio")
    if candidate.metrics.extent_ratio < 0.015:
        candidate.warnings.append("mesh bounding box is nearly flat")
    if candidate.metrics.texture_count > 0 and not candidate.metrics.has_uv:
        candidate.warnings.append("textured material present without a usable UV set")
    return candidate
