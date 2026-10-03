from __future__ import annotations

from pathlib import Path

from threedh.models import Candidate, GenerationRequest

from .base import GeometryBackend
from .process import python_for_backend, run_checked


class TripoSGBackend(GeometryBackend):
    def __init__(self, vendor_root: Path, image_index: int | None = None):
        self.root = vendor_root / "TripoSG"
        self.triposplat_root = vendor_root / "TripoSplat"
        self.image_index = image_index

    @property
    def name(self) -> str:
        return (
            "triposg"
            if self.image_index is None
            else f"triposg-v{self.image_index}"
        )

    @property
    def runner(self) -> Path:
        return (
            Path(__file__).resolve().parents[1]
            / "runners"
            / "triposg_clean_runner.py"
        )

    @property
    def triposg_weights(self) -> Path:
        return self.root / "pretrained_weights" / "TripoSG"

    @property
    def rmbg_weights(self) -> Path:
        return (
            self.triposplat_root
            / "ckpts"
            / "background_removal"
            / "birefnet.safetensors"
        )

    def available(self) -> bool:
        return (
            (self.root / "triposg").is_dir()
            and (self.triposplat_root / "model.py").is_file()
            and self.runner.is_file()
        )

    def generate(
        self,
        request: GenerationRequest,
        seed: int,
        work_dir: Path,
    ) -> Candidate:
        index = 0 if self.image_index is None else self.image_index
        if index < 0 or index >= len(request.images):
            raise IndexError(
                f"TripoSG image_index {index} outside "
                f"{len(request.images)} input views"
            )

        out = work_dir / f"triposg-v{index}-s{seed}.glb"
        cmd = [
            python_for_backend("triposg"),
            str(self.runner),
            "--triposg-repo",
            str(self.root.resolve()),
            "--triposplat-repo",
            str(self.triposplat_root.resolve()),
            "--triposg-weights",
            str(self.triposg_weights.resolve()),
            "--rmbg-weights",
            str(self.rmbg_weights.resolve()),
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
            raise RuntimeError(
                "TripoSG completed without producing the requested GLB"
            )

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
                "background_remover": "VAST-AI/TripoSplat BiRefNet",
                "background_remover_license": "MIT",
                "bria_rmbg_enabled": False,
                "runner": "3dh-triposg-clean",
            },
        )
