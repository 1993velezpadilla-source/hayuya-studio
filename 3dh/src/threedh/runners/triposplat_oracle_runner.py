from __future__ import annotations

import argparse
import gc
import sys
from pathlib import Path

import torch


def main() -> int:
    p = argparse.ArgumentParser(
        description="3DH batched TripoSplat Gaussian oracle runner"
    )
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, required=True)
    p.add_argument("--seed", type=int, default=19)
    p.add_argument("--num-gaussians", type=int, default=131072)
    p.add_argument("--indices", nargs="+", type=int, required=True)
    p.add_argument("--images", nargs="+", type=Path, required=True)
    args = p.parse_args()

    if len(args.indices) != len(args.images):
        raise ValueError("--indices and --images must have the same length")

    repo = args.repo.resolve()
    sys.path.insert(0, str(repo))
    from triposplat import TripoSplatPipeline

    pipe = TripoSplatPipeline(
        ckpt_path=str(
            repo
            / "ckpts"
            / "diffusion_models"
            / "triposplat_fp16.safetensors"
        ),
        decoder_path=str(
            repo
            / "ckpts"
            / "vae"
            / "triposplat_vae_decoder_fp16.safetensors"
        ),
        dinov3_path=str(
            repo / "ckpts" / "clip_vision" / "dino_v3_vit_h.safetensors"
        ),
        flux2_vae_encoder_path=str(
            repo / "ckpts" / "vae" / "flux2-vae.safetensors"
        ),
        rmbg_path=str(
            repo
            / "ckpts"
            / "background_removal"
            / "birefnet.safetensors"
        ),
        device="cuda",
    )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    for index, image in zip(args.indices, args.images):
        output = args.output_dir / f"view-{index:02d}-s{args.seed}.ply"
        gaussian, prepared = pipe.run(
            str(image.resolve()),
            seed=args.seed,
            steps=20,
            guidance_scale=3.0,
            shift=3.0,
            num_gaussians=args.num_gaussians,
            show_progress=True,
        )
        gaussian.save_ply(str(output))
        prepared.save(output.with_suffix(".prepared.webp"))
        del gaussian
        gc.collect()
        torch.cuda.empty_cache()
        print(
            f"3DH_TRIPOSPLAT_ORACLE_VIEW_OK index={index} "
            f"output={output} gaussians={args.num_gaussians} seed={args.seed}"
        )

    print(
        f"3DH_TRIPOSPLAT_ORACLE_BATCH_OK views={len(args.images)} "
        f"gaussians={args.num_gaussians} seed={args.seed}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
