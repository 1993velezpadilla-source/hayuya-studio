from __future__ import annotations

import shutil
import sys
from pathlib import Path

from threedh.models import Candidate, GenerationRequest

from .base import RefinerBackend
from .process import run_checked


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
        cmd = [
            sys.executable,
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
        final = work_dir / f"{stem}-sf{request.refine_resolution}.obj"
        shutil.copy2(reconstructed, final)
        return Candidate(
            backend=f"{candidate.backend}+triposf",
            seed=candidate.seed,
            mesh_path=final,
            stage="refined",
            metadata={**candidate.metadata, "refiner": "triposf", "log_tail_refine": log[-2000:]},
        )
