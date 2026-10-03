from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from threedh.models import Candidate, GenerationRequest


def has_surface_appearance(candidate: Candidate) -> bool:
    m = candidate.metrics
    return bool(
        m.has_vertex_colors
        or (m.has_uv and m.texture_count > 0)
    )


def appearance_regression_reason(
    source: Candidate,
    target: Candidate,
) -> str | None:
    src = source.metrics
    dst = target.metrics

    if not has_surface_appearance(source):
        return None
    if not has_surface_appearance(target):
        return "appearance_loss"

    if src.texture_count > 0 and dst.texture_count <= 0:
        return "texture_loss"

    src_channels = set(src.pbr_channels)
    dst_channels = set(dst.pbr_channels)
    missing = sorted(src_channels - dst_channels)
    if missing:
        return "pbr_channel_loss:" + ",".join(missing)
    return None


class BlenderAppearanceTransfer:
    """Bake parent surface/PBR appearance onto an aligned refined mesh."""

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
        texture_dir = work_dir / f"{target.mesh_path.stem}-pbr"
        texture_dir.mkdir(parents=True, exist_ok=True)
        runner = (
            Path(__file__).resolve().parent
            / "runners"
            / "blender_transfer_appearance.py"
        )

        cmd = [
            str(self.blender),
            "--background",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            str(runner),
            "--",
            "--source",
            str(source.mesh_path.resolve()),
            "--target",
            str(target.mesh_path.resolve()),
            "--output",
            str(out.resolve()),
            "--texture-dir",
            str(texture_dir.resolve()),
            "--texture-size",
            str(request.texture_size),
        ]
        proc = subprocess.run(
            cmd,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
            timeout=60 * 60,
        )
        if proc.returncode != 0 or not out.is_file():
            raise RuntimeError(
                "appearance/PBR bake failed\n" + proc.stdout[-5000:]
            )

        return Candidate(
            backend=target.backend,
            seed=target.seed,
            mesh_path=out,
            stage="refined-textured",
            metadata={
                **target.metadata,
                "appearance_transfer": "blender-selected-to-active-pbr",
                "appearance_parent": str(source.mesh_path),
                "appearance_texture_dir": str(texture_dir),
                "appearance_log_tail": proc.stdout[-2000:],
            },
            warnings=list(target.warnings),
        )
