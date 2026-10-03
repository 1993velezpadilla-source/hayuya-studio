from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> int:
    p = argparse.ArgumentParser(description="3DH TripoSplat Gaussian oracle runner")
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--image", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--seed", type=int, default=19)
    p.add_argument("--num-gaussians", type=int, default=131072)
    args = p.parse_args()

    repo = args.repo.resolve()
    sys.path.insert(0, str(repo))
    from triposplat import TripoSplatPipeline

    pipe = TripoSplatPipeline(
        ckpt_path=str(repo / "ckpts" / "diffusion_models" / "triposplat_fp16.safetensors"),
        decoder_path=str(repo / "ckpts" / "vae" / "triposplat_vae_decoder_fp16.safetensors"),
        dinov3_path=str(repo / "ckpts" / "clip_vision" / "dino_v3_vit_h.safetensors"),
        flux2_vae_encoder_path=str(repo / "ckpts" / "vae" / "flux2-vae.safetensors"),
        rmbg_path=str(repo / "ckpts" / "background_removal" / "birefnet.safetensors"),
        device="cuda",
    )
    gaussian, prepared = pipe.run(
        str(args.image.resolve()),
        seed=args.seed,
        steps=20,
        guidance_scale=3.0,
        shift=3.0,
        num_gaussians=args.num_gaussians,
        show_progress=True,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    gaussian.save_ply(str(args.output))
    prepared.save(args.output.with_suffix(".prepared.webp"))
    print(
        f"3DH_TRIPOSPLAT_ORACLE_OK output={args.output} "
        f"gaussians={args.num_gaussians} seed={args.seed}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
