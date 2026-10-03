from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--texture-size", type=int, default=2048)
    parser.add_argument("--target-faces", type=int, default=350000)
    parser.add_argument("--images", nargs="+", required=True)
    args = parser.parse_args()

    repo = Path(args.repo).resolve()
    sys.path.insert(0, str(repo))
    from trellis.pipelines import TrellisImageTo3DPipeline  # type: ignore
    from trellis.utils import postprocessing_utils  # type: ignore

    images = [Image.open(p).convert("RGBA") for p in args.images]
    pipeline = TrellisImageTo3DPipeline.from_pretrained("microsoft/TRELLIS-image-large")
    pipeline.cuda()

    common = dict(
        seed=args.seed,
        formats=["gaussian", "mesh"],
        sparse_structure_sampler_params={"steps": 18, "cfg_strength": 7.5},
        slat_sampler_params={"steps": 18, "cfg_strength": 3.0},
    )
    if len(images) == 1:
        outputs = pipeline.run(images[0], **common)
    else:
        outputs = pipeline.run_multi_image(images, mode="stochastic", **common)

    simplify = 0.0
    glb = postprocessing_utils.to_glb(
        outputs["gaussian"][0],
        outputs["mesh"][0],
        simplify=simplify,
        texture_size=args.texture_size,
        verbose=False,
    )
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    glb.export(args.output)
    print(f"3DH_TRELLIS_OK output={args.output} views={len(images)} seed={args.seed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
