from __future__ import annotations

from pathlib import Path

from threedh.models import Candidate, GenerationRequest

from .base import RefinerBackend
from .process import python_for_backend, run_checked


def _source_normalization(mesh_path: Path) -> tuple[list[float], float]:
    """Mirror TripoSF's normalize_mesh transform so we can invert it afterward."""
    import trimesh

    scene = trimesh.load(mesh_path, process=False, force="scene")
    meshes = []
    for node_name in scene.graph.nodes_geometry:
        transform, geom_name = scene.graph[node_name]
        geometry = scene.geometry[geom_name].copy()
        if isinstance(geometry, trimesh.Trimesh):
            geometry.apply_transform(transform)
            meshes.append(geometry)
    if not meshes:
        raise RuntimeError(f"cannot compute TripoSF normalization for {mesh_path}")

    mesh = trimesh.util.concatenate(meshes)
    center = mesh.bounding_box.centroid
    scale = float(max(mesh.bounding_box.extents))
    if scale <= 1e-12:
        raise RuntimeError("cannot refine a zero-scale mesh")
    return [float(v) for v in center], scale


def _restore_source_space(reconstructed: Path, output: Path, center: list[float], scale: float) -> None:
    import trimesh

    loaded = trimesh.load(reconstructed, process=False, force="mesh")
    if not isinstance(loaded, trimesh.Trimesh):
        raise RuntimeError(f"TripoSF reconstruction is not a mesh: {reconstructed}")
    loaded.apply_scale(scale)
    loaded.apply_translation(center)
    loaded.export(output)


class TripoSFRefiner(RefinerBackend):
    name = "triposf"

    def __init__(self, vendor_root: Path):
        self.root = vendor_root / "TripoSF"

    def available(self) -> bool:
        return (self.root / "inference.py").is_file()

    def _config_for(self, resolution: int) -> Path:
        candidates = [
            self.root / "configs" / f"TripoSFVAE_{resolution}.yaml",
            self.root / "configs" / f"triposfVAE_{resolution}.yaml",
        ]
        for path in candidates:
            if path.is_file():
                return path
        raise FileNotFoundError(f"No TripoSF config found for {resolution}")

    def refine(self, candidate: Candidate, request: GenerationRequest, work_dir: Path) -> Candidate:
        out_dir = work_dir / f"triposf-{candidate.backend}-s{candidate.seed}"
        out_dir.mkdir(parents=True, exist_ok=True)
        config = self._config_for(request.refine_resolution)
        center, scale = _source_normalization(candidate.mesh_path)

        cmd = [
            python_for_backend("triposf"),
            "inference.py",
            "--mesh-path",
            str(candidate.mesh_path.resolve()),
            "--output-dir",
            str(out_dir.resolve()),
            "--config",
            str(config.resolve()),
        ]
        log = run_checked(cmd, cwd=self.root, timeout=60 * 60 * 2)
        stem = candidate.mesh_path.stem
        reconstructed = out_dir / f"{stem}_reconstruction.obj"
        if not reconstructed.is_file():
            matches = sorted(out_dir.glob("*_reconstruction.obj"))
            if not matches:
                raise RuntimeError("TripoSF completed without a reconstruction mesh")
            reconstructed = matches[-1]

        final = work_dir / f"{stem}-sf{request.refine_resolution}-source-space.glb"
        _restore_source_space(reconstructed, final, center, scale)

        return Candidate(
            backend=f"{candidate.backend}+triposf",
            seed=candidate.seed,
            mesh_path=final,
            stage="refined",
            metadata={
                **candidate.metadata,
                "refiner": "triposf",
                "triposf_resolution": request.refine_resolution,
                "triposf_source_center": center,
                "triposf_source_scale": scale,
                "triposf_transform_restored": True,
                "triposf_output_format": "glb",
                "python_executable": python_for_backend("triposf"),
                "appearance_parent": str(candidate.mesh_path),
                "log_tail_refine": log[-2000:],
            },
        )
