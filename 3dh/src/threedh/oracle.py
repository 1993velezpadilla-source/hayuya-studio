from __future__ import annotations

import math
import subprocess
from pathlib import Path

import numpy as np
import trimesh

from threedh.backends.process import python_for_backend
from threedh.models import Candidate, GenerationRequest


def _normalize_points(points: np.ndarray) -> np.ndarray:
    points = np.asarray(points, dtype=np.float32)
    if points.ndim != 2 or points.shape[1] != 3 or len(points) == 0:
        raise ValueError("expected non-empty Nx3 points")
    lo = np.quantile(points, 0.01, axis=0)
    hi = np.quantile(points, 0.99, axis=0)
    center = (lo + hi) * 0.5
    scale = float(np.max(hi - lo))
    if scale <= 1e-9:
        raise ValueError("degenerate point cloud")
    return (points - center) / scale


def _load_oracle_points(path: Path, max_points: int = 65536) -> np.ndarray:
    loaded = trimesh.load(path, process=False)
    if isinstance(loaded, trimesh.points.PointCloud):
        points = np.asarray(loaded.vertices, dtype=np.float32)
    elif isinstance(loaded, trimesh.Trimesh):
        points = np.asarray(loaded.vertices, dtype=np.float32)
    elif isinstance(loaded, trimesh.Scene):
        chunks = []
        for geom in loaded.geometry.values():
            vertices = getattr(geom, "vertices", None)
            if vertices is not None and len(vertices):
                chunks.append(np.asarray(vertices, dtype=np.float32))
        if not chunks:
            raise RuntimeError(f"no points found in oracle PLY: {path}")
        points = np.concatenate(chunks, axis=0)
    else:
        raise RuntimeError(f"unsupported oracle PLY type: {type(loaded)!r}")

    if len(points) > max_points:
        step = max(1, math.floor(len(points) / max_points))
        points = points[::step][:max_points]
    return _normalize_points(points)


def _sample_mesh_points(path: Path, count: int = 32768) -> np.ndarray:
    loaded = trimesh.load(path, process=False, force="scene")
    meshes: list[trimesh.Trimesh] = []
    if isinstance(loaded, trimesh.Trimesh):
        meshes = [loaded]
    else:
        for geom in loaded.geometry.values():
            if isinstance(geom, trimesh.Trimesh) and len(geom.faces):
                meshes.append(geom)
    if not meshes:
        raise RuntimeError(f"no mesh geometry in candidate: {path}")

    mesh = trimesh.util.concatenate(meshes)
    rng_state = np.random.get_state()
    np.random.seed(1337)
    try:
        points, _ = trimesh.sample.sample_surface(mesh, count)
    finally:
        np.random.set_state(rng_state)
    return _normalize_points(points)


def _voxel_signature(points: np.ndarray, resolution: int = 28) -> np.ndarray:
    clipped = np.clip(points, -0.55, 0.55)
    coords = ((clipped + 0.55) / 1.10 * resolution).astype(np.int32)
    coords = np.clip(coords, 0, resolution - 1)
    grid = np.zeros((resolution, resolution, resolution), dtype=np.uint8)
    grid[coords[:, 0], coords[:, 1], coords[:, 2]] = 1

    # Small dilation reduces sensitivity to sampling density without turning
    # this into a smoothing/repair operation.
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


def occupancy_iou(a_points: np.ndarray, b_points: np.ndarray) -> float:
    a = _voxel_signature(a_points)
    b = _voxel_signature(b_points)
    union = np.logical_or(a, b).sum()
    if union == 0:
        return 0.0
    return float(np.logical_and(a, b).sum() / union)


class TripoSplatOracle:
    """Independent Gaussian 3D prior used only as a low-weight judge signal."""

    def __init__(self, vendor_root: Path):
        self.root = Path(vendor_root) / "TripoSplat"
        self.runner = (
            Path(__file__).resolve().parent
            / "runners"
            / "triposplat_oracle_runner.py"
        )

    def available(self) -> bool:
        return (
            (self.root / "triposplat.py").is_file()
            and self.runner.is_file()
            and self._weights_ready()
        )

    def _weights_ready(self) -> bool:
        required = [
            self.root / "ckpts" / "diffusion_models" / "triposplat_fp16.safetensors",
            self.root / "ckpts" / "vae" / "triposplat_vae_decoder_fp16.safetensors",
            self.root / "ckpts" / "clip_vision" / "dino_v3_vit_h.safetensors",
            self.root / "ckpts" / "vae" / "flux2-vae.safetensors",
            self.root / "ckpts" / "background_removal" / "birefnet.safetensors",
        ]
        return all(path.is_file() for path in required)

    def generate(
        self,
        request: GenerationRequest,
        work_dir: Path,
        *,
        max_views: int | None = None,
        num_gaussians: int = 131072,
        seed: int = 19,
    ) -> list[Path]:
        images = list(
            request.images if max_views is None else request.images[:max_views]
        )
        out_dir = work_dir / "oracle" / "triposplat"
        out_dir.mkdir(parents=True, exist_ok=True)
        outputs = [
            out_dir / f"view-{index:02d}-s{seed}.ply"
            for index in range(len(images))
        ]

        missing = [
            (index, image, outputs[index])
            for index, image in enumerate(images)
            if not outputs[index].is_file()
        ]
        if missing:
            cmd = [
                python_for_backend("triposplat"),
                str(self.runner),
                "--repo",
                str(self.root.resolve()),
                "--output-dir",
                str(out_dir.resolve()),
                "--seed",
                str(seed),
                "--num-gaussians",
                str(num_gaussians),
                "--indices",
                *[str(index) for index, _, _ in missing],
                "--images",
                *[str(Path(image).resolve()) for _, image, _ in missing],
            ]
            proc = subprocess.run(
                cmd,
                cwd=str(self.root),
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                check=False,
                timeout=max(90 * 60, len(missing) * 45 * 60),
            )
            absent = [str(path) for _, _, path in missing if not path.is_file()]
            if proc.returncode != 0 or absent:
                raise RuntimeError(
                    "TripoSplat oracle batch generation failed\n"
                    + proc.stdout[-7000:]
                    + ("\nmissing=" + ",".join(absent) if absent else "")
                )
        return outputs

    def score(self, candidate: Candidate, oracle_paths: list[Path]) -> float | None:
        if not oracle_paths:
            return None
        mesh_points = _sample_mesh_points(candidate.mesh_path)
        scores = []
        for path in oracle_paths:
            oracle_points = _load_oracle_points(path)
            scores.append(occupancy_iou(mesh_points, oracle_points))
        if not scores:
            return None

        arr = np.asarray(scores, dtype=np.float32)
        # Penalize a candidate that strongly disagrees with any supplied view,
        # without allowing this independent prior to dominate source-photo evidence.
        fused = 100.0 * (0.70 * float(arr.mean()) + 0.30 * float(arr.min()))
        candidate.metadata["gaussian_oracle_score"] = round(fused, 3)
        candidate.metadata["gaussian_oracle_per_view"] = [
            round(float(value) * 100.0, 3) for value in arr
        ]
        candidate.metadata["gaussian_oracle"] = "VAST-AI/TripoSplat"
        return fused


def apply_oracle_score(candidate: Candidate, oracle_score: float | None) -> Candidate:
    if oracle_score is None:
        return candidate
    previous = float(candidate.score)
    candidate.metadata["pre_oracle_score"] = round(previous, 3)
    # Deliberately low weight: the oracle is another learned hypothesis, not truth.
    candidate.score = 0.90 * previous + 0.10 * float(oracle_score)
    return candidate
