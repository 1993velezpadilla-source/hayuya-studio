from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class GenerationRequest:
    images: list[Path]
    output_dir: Path
    mode: str = "quality"
    seeds: tuple[int, ...] = (0, 13, 37)
    target_faces: int = -1
    texture_size: int = 4096
    refine_resolution: int = 1024
    enable_refine: bool = True
    resume: bool = True
    enable_gaussian_oracle: bool = True

    def validate(self) -> None:
        if not self.images:
            raise ValueError("3DH needs at least one image")
        missing = [str(p) for p in self.images if not Path(p).is_file()]
        if missing:
            raise FileNotFoundError(f"Missing input images: {missing}")
        if self.mode not in {"quality", "balanced", "fast"}:
            raise ValueError("mode must be quality, balanced, or fast")
        if self.target_faces != -1 and self.target_faces < 1_000:
            raise ValueError("target_faces must be -1 (preserve master) or >= 1000")
        if self.refine_resolution not in {256, 512, 1024}:
            raise ValueError("refine_resolution must be 256, 512, or 1024")


@dataclass(slots=True)
class MeshMetrics:
    vertices: int = 0
    faces: int = 0
    components: int = 0
    degenerate_ratio: float = 1.0
    watertight: bool = False
    has_uv: bool = False
    has_vertex_colors: bool = False
    material_count: int = 0
    texture_count: int = 0
    pbr_channels: list[str] = field(default_factory=list)
    extent_ratio: float = 0.0
    file_size_bytes: int = 0


@dataclass(slots=True)
class Candidate:
    backend: str
    seed: int
    mesh_path: Path
    metrics: MeshMetrics = field(default_factory=MeshMetrics)
    score: float = 0.0
    stage: str = "base"
    metadata: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class GenerationResult:
    final_mesh: Path
    selected: Candidate
    candidates: list[Candidate]
    manifest: Path
