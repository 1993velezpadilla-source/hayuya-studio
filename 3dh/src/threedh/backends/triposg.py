from __future__ import annotations

import sys
from pathlib import Path

from threedh.models import Candidate, GenerationRequest

from .base import GeometryBackend
from .process import run_checked


class TripoSGBackend(GeometryBackend):
    name = "triposg"

    def __init__(self, vendor_root: Path):
        self.root = vendor_root / "TripoSG"

    def available(self) -> bool:
        return (self.root / "scripts" / "inference_triposg.py").is_file()

    def generate(self, request: GenerationRequest, seed: int, work_dir: Path) -> Candidate:
        out = work_dir / f"triposg-s{seed}.glb"
        cmd = [
            sys.executable,
            "-m",
            "scripts.inference_triposg",
            "--image-input",
            str(request.images[0].resolve()),
            "--output-path",
            str(out.resolve()),
            "--seed",
            str(seed),
            "--faces",
            str(request.target_faces),
        ]
        env = {"PYTHONHASHSEED": str(seed)}
        log = run_checked(cmd, cwd=self.root, env=env)
        if not out.is_file():
            raise RuntimeError("TripoSG completed without producing the requested GLB")
        return Candidate(
            backend=self.name,
            seed=seed,
            mesh_path=out,
            metadata={"log_tail": log[-2000:], "source_views": 1},
        )
