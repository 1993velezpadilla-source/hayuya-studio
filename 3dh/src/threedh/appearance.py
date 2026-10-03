from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from threedh.models import Candidate, GenerationRequest


def has_surface_appearance(candidate: Candidate) -> bool:
    return bool(candidate.metrics.has_uv and candidate.metrics.material_count > 0)


class BlenderAppearanceTransfer:
    """Bake parent base-color appearance onto an aligned refined mesh."""

    def __init__(self, blender: str | None = None):
        self.blender = blender or shutil.which("blender")

    def available(self) -> bool:
        return bool(self.blender)

    def transfer(
        self,
        source: Candidate,
        target: Candidate,
        request: GenerationRequest,
        work_dir: Path,
    ) -> Candidate:
        if not self.available():
            raise RuntimeError("Blender is unavailable for appearance transfer")

        out = work_dir / f"{target.mesh_path.stem}-appearance.glb"
        texture = work_dir / f"{target.mesh_path.stem}-basecolor.png"
        runner = Path(__file__).resolve().parent / "runners" / "blender_transfer_appearance.py"

        cmd = [
            str(self.blender),
            "--background",
            "--factory-startup",
            "--python",
            str(runner),
            "--",
            "--source",
            str(source.mesh_path.resolve()),
            "--target",
            str(target.mesh_path.resolve()),
            "--output",
            str(out.resolve()),
            "--texture",
            str(texture.resolve()),
            "--texture-size",
            str(request.texture_size),
        ]
        proc = subprocess.run(
            cmd,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
            timeout=45 * 60,
        )
        if proc.returncode != 0 or not out.is_file():
            raise RuntimeError(
                "appearance bake failed\n" + proc.stdout[-5000:]
            )

        return Candidate(
            backend=target.backend,
            seed=target.seed,
            mesh_path=out,
            stage="refined-textured",
            metadata={
                **target.metadata,
                "appearance_transfer": "blender-selected-to-active-diffuse",
                "appearance_parent": str(source.mesh_path),
                "appearance_texture": str(texture),
                "appearance_log_tail": proc.stdout[-2000:],
            },
            warnings=list(target.warnings),
        )
