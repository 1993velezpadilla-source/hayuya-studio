from __future__ import annotations

from pathlib import Path

from threedh.models import Candidate, GenerationRequest

from .base import GeometryBackend
from .process import python_for_backend, run_checked


class TripoSGBackend(GeometryBackend):
    def __init__(self, vendor_root: Path, image_index: int | None = None):
        self.root = vendor_root / "TripoSG"
        self.image_index = image_index

    @property
    def name(self) -> str:
        return "triposg" if self.image_index is None else f"triposg-v{self.image_index}"

    def available(self) -> bool:
        return (self.root / "scripts" / "inference_triposg.py").is_file()

    def generate(self, request: GenerationRequest, seed: int, work_dir: Path) -> Candidate:
        index = 0 if self.image_index is None else self.image_index
        if index < 0 or index >= len(request.images):
            raise IndexError(f"TripoSG image_index {index} outside {len(request.images)} input views")

        out = work_dir / f"triposg-v{index}-s{seed}.glb"
        cmd = [
            python_for_backend("triposg"),
            "-m",
            "scripts.inference_triposg",
            "--image-input",
            str(request.images[index].resolve()),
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
            metadata={
                "log_tail": log[-2000:],
                "source_views": 1,
                "source_image_index": index,
                "source_image": str(request.images[index]),
                "python_executable": python_for_backend("triposg"),
            },
        )
