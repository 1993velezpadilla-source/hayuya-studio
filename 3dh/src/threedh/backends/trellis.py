from __future__ import annotations

from pathlib import Path

from threedh.models import Candidate, GenerationRequest

from .base import GeometryBackend
from .process import python_for_backend, run_checked


class TrellisBackend(GeometryBackend):
    name = "trellis"

    def __init__(self, vendor_root: Path):
        self.root = vendor_root / "TRELLIS"

    def available(self) -> bool:
        return (self.root / "trellis").is_dir()

    def generate(self, request: GenerationRequest, seed: int, work_dir: Path) -> Candidate:
        out = work_dir / f"trellis-s{seed}.glb"
        runner = Path(__file__).resolve().parents[1] / "runners" / "trellis_runner.py"
        cmd = [
            python_for_backend("trellis"),
            str(runner),
            "--repo",
            str(self.root),
            "--output",
            str(out),
            "--seed",
            str(seed),
            "--texture-size",
            str(request.texture_size),
            "--target-faces",
            str(request.target_faces),
            "--images",
            *[str(p.resolve()) for p in request.images],
        ]
        log = run_checked(cmd, cwd=self.root, timeout=60 * 60 * 2)
        if not out.is_file():
            raise RuntimeError("TRELLIS completed without producing the requested GLB")
        return Candidate(
            backend=self.name,
            seed=seed,
            mesh_path=out,
            metadata={
                "log_tail": log[-2000:],
                "source_views": len(request.images),
                "python_executable": python_for_backend("trellis"),
            },
        )
