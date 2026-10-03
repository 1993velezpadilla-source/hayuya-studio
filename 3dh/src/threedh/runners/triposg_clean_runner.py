from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

import numpy as np
import torch
import trimesh
from PIL import Image


def has_real_alpha(image: Image.Image) -> bool:
    if image.mode != "RGBA":
        return False
    alpha = np.asarray(image.getchannel("A"), dtype=np.uint8)
    return bool(alpha.min() < 250 and alpha.max() > 5)


def simplify_mesh(mesh: trimesh.Trimesh, target_faces: int) -> trimesh.Trimesh:
    if target_faces < 0 or len(mesh.faces) <= target_faces:
        return mesh

    import pymeshlab

    ms = pymeshlab.MeshSet()
    ms.add_mesh(
        pymeshlab.Mesh(
            vertex_matrix=np.asarray(mesh.vertices),
            face_matrix=np.asarray(mesh.faces),
        )
    )
    ms.meshing_merge_close_vertices()
    ms.meshing_decimation_quadric_edge_collapse(targetfacenum=target_faces)
    out = ms.current_mesh()
    return trimesh.Trimesh(
        vertices=out.vertex_matrix(),
        faces=out.face_matrix(),
        process=False,
    )


def main() -> int:
    p = argparse.ArgumentParser(
        description="3DH clean TripoSG runner without BRIA RMBG"
    )
    p.add_argument("--triposg-repo", type=Path, required=True)
    p.add_argument("--triposplat-repo", type=Path, required=True)
    p.add_argument("--triposg-weights", type=Path, required=True)
    p.add_argument("--rmbg-weights", type=Path, required=True)
    p.add_argument("--image-input", type=Path, required=True)
    p.add_argument("--output-path", type=Path, required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--faces", type=int, default=-1)
    p.add_argument("--num-inference-steps", type=int, default=50)
    p.add_argument("--guidance-scale", type=float, default=7.0)
    args = p.parse_args()

    triposg_repo = args.triposg_repo.resolve()
    triposplat_repo = args.triposplat_repo.resolve()
    if not args.triposg_weights.is_dir():
        raise FileNotFoundError(
            f"TripoSG weights missing: {args.triposg_weights}"
        )
    if not args.rmbg_weights.is_file():
        raise FileNotFoundError(
            f"TripoSplat BiRefNet weights missing: {args.rmbg_weights}"
        )

    sys.path.insert(0, str(triposg_repo))
    sys.path.insert(0, str(triposg_repo / "scripts"))
    sys.path.insert(0, str(triposplat_repo))

    from model import BiRefNet  # TripoSplat MIT implementation
    from image_process import prepare_image
    from triposg.pipelines.pipeline_triposg import TripoSGPipeline

    device = torch.device("cuda")
    source = Image.open(args.image_input).convert("RGBA")

    if has_real_alpha(source):
        rgba = source
        rmbg_used = "input-alpha"
    else:
        rmbg = BiRefNet()
        rmbg.load_safetensors(str(args.rmbg_weights.resolve()))
        rmbg = rmbg.to(device=device, dtype=torch.float16).eval()
        rgba = rmbg.remove_background(source.convert("RGB"))
        del rmbg
        torch.cuda.empty_cache()
        rmbg_used = "triposplat-birefnet"

    with tempfile.TemporaryDirectory(prefix="3dh-triposg-") as td:
        rgba_path = Path(td) / "foreground.png"
        rgba.save(rgba_path)

        # TripoSG's own crop/composite logic is reused, but because this file
        # already carries a valid alpha matte it never calls its BRIA path.
        prepared = prepare_image(
            str(rgba_path),
            bg_color=np.array([1.0, 1.0, 1.0]),
            rmbg_net=None,
        )

    pipe = TripoSGPipeline.from_pretrained(
        str(args.triposg_weights.resolve())
    ).to(device, torch.float16)

    generator = torch.Generator(device=device).manual_seed(args.seed)
    outputs = pipe(
        image=prepared,
        generator=generator,
        num_inference_steps=args.num_inference_steps,
        guidance_scale=args.guidance_scale,
    )
    mesh = outputs.meshes[0]
    mesh = simplify_mesh(mesh, args.faces)

    args.output_path.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(args.output_path)
    print(
        "3DH_TRIPOSG_OK "
        f"output={args.output_path} seed={args.seed} "
        f"faces={len(mesh.faces)} rmbg={rmbg_used} "
        "bria=disabled"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
