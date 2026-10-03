from __future__ import annotations

import argparse
import os
from pathlib import Path

from threedh.models import GenerationRequest
from threedh.pipeline import ThreeDHEngine


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="3dh", description="3DH AAA image-to-3D engine")
    p.add_argument("images", nargs="+", type=Path)
    p.add_argument("--out", type=Path, default=Path("3dh-output"))
    p.add_argument(
        "--vendor-root",
        type=Path,
        default=Path(os.getenv("3DH_VENDOR_ROOT", ".3dh/vendor")),
    )
    p.add_argument("--mode", choices=["quality", "balanced", "fast"], default="quality")
    p.add_argument(
        "--faces",
        type=int,
        default=-1,
        help="TripoSG face cap; -1 preserves the full-resolution master (default)",
    )
    p.add_argument("--texture-size", type=int, default=4096)
    p.add_argument("--refine-resolution", type=int, choices=[256, 512, 1024], default=1024)
    p.add_argument("--no-refine", action="store_true")
    p.add_argument(
        "--no-gaussian-oracle",
        action="store_true",
        help="disable the TripoSplat 3D oracle judge for this job",
    )
    p.add_argument(
        "--no-resume",
        action="store_true",
        help="ignore valid 3DH candidate checkpoints and regenerate every stage",
    )
    return p


def main() -> int:
    args = build_parser().parse_args()
    req = GenerationRequest(
        images=args.images,
        output_dir=args.out,
        mode=args.mode,
        target_faces=args.faces,
        texture_size=args.texture_size,
        refine_resolution=args.refine_resolution,
        enable_refine=not args.no_refine,
        resume=not args.no_resume,
        enable_gaussian_oracle=not args.no_gaussian_oracle,
    )
    result = ThreeDHEngine(args.vendor_root).generate(req)
    print(f"3DH_OK {result.final_mesh}")
    print(f"3DH_MANIFEST {result.manifest}")
    print(f"3DH_SCORE {result.selected.score:.3f} backend={result.selected.backend}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
