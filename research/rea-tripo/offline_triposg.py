"""HAYUYA local TripoSG geometry adapter. Original mesh only, no texture claims."""
import argparse
import os
from pathlib import Path


def prepare_reference(path):
    from PIL import Image
    with Image.open(path) as source:
        if source.width * source.height > 40_000_000:
            raise ValueError('reference too large')
        rgba = source.convert('RGBA')
    alpha = rgba.getchannel('A')
    lo, hi = alpha.getextrema()
    if lo == 255 or hi == 0:
        raise ValueError('supply a reference with a transparent background and visible object')
    box = alpha.getbbox()
    crop = rgba.crop(box)
    crop.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    side = max(crop.size) + 2 * max(1, round(max(crop.size) * 0.1))
    canvas = Image.new('RGB', (side, side), 'white')
    canvas.paste(crop, ((side-crop.width)//2, (side-crop.height)//2), crop.getchannel('A'))
    return canvas


def run(image, weights, output, seed=42, steps=50, guidance=7.0):
    weights, output = Path(weights), Path(output)
    if not weights.is_dir() or not (weights / 'model_index.json').is_file():
        raise ValueError('local TripoSG pipeline weights required')
    if output.suffix.lower() != '.glb' or output.exists():
        raise ValueError('output must be a new GLB file')
    if not 0 <= seed < 2**63 or not 1 <= steps <= 200 or not 0 <= guidance <= 30:
        raise ValueError('invalid generation settings')
    prepared = prepare_reference(image)
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    import torch
    import numpy as np
    import trimesh
    from triposg.pipelines.pipeline_triposg import TripoSGPipeline
    if not torch.cuda.is_available():
        raise RuntimeError('CUDA GPU required')
    pipe = TripoSGPipeline.from_pretrained(str(weights.resolve()), local_files_only=True).to('cuda', torch.float16)
    with torch.inference_mode():
        vertices, faces = pipe(image=prepared, generator=torch.Generator(device='cuda').manual_seed(seed),
                               num_inference_steps=steps, guidance_scale=guidance).samples[0]
    vertices, faces = np.asarray(vertices), np.asarray(faces)
    if (vertices.ndim != 2 or vertices.shape[1] != 3 or len(vertices) < 3 or
        not np.isfinite(vertices).all() or faces.ndim != 2 or faces.shape[1] != 3 or
        len(faces) == 0 or not np.issubdtype(faces.dtype, np.integer) or
        faces.min() < 0 or faces.max() >= len(vertices)):
        raise RuntimeError('invalid generated geometry')
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    data = mesh.export(file_type='glb')
    with output.open('xb') as target:
        target.write(data)
    return {'vertices': len(vertices), 'triangles': len(faces), 'textured': False, 'visualApproved': False}


def self_test():
    from PIL import Image, ImageDraw
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as root:
        root = Path(root)
        src = root / 'input.png'
        img = Image.new('RGBA', (120, 80))
        ImageDraw.Draw(img).rectangle((20, 20, 59, 39), fill=(255, 0, 0, 255))
        img.save(src)
        p = prepare_reference(src)
        assert p.mode == 'RGB'
        assert p.size == (48, 48)
        assert p.getpixel((0, 0)) == (255, 255, 255)
        assert p.getpixel((24, 24)) == (255, 0, 0)
        for mode, color in [('RGBA', (0,0,0,0)), ('RGB', (255,255,255))]:
            Image.new(mode, (10,10), color).save(root / 'bad.png')
            try:
                prepare_reference(root / 'bad.png')
            except ValueError:
                pass
            else:
                raise AssertionError('expected unusable alpha rejection')
        try:
            run(src, root / 'missing', root / 'asset.glb')
        except ValueError as exc:
            assert 'weights' in str(exc)
        else:
            raise AssertionError('expected local weights rejection')
    print('PASS: 7 CPU preflight assertions; GPU not tested')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('--image', type=Path)
    parser.add_argument('--weights', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--steps', type=int, default=50)
    parser.add_argument('--guidance', type=float, default=7.0)
    args = parser.parse_args()
    if args.self_test:
        self_test()
    elif args.image and args.weights and args.output:
        print(run(args.image, args.weights, args.output, args.seed, args.steps, args.guidance))
    else:
        parser.error('--image, --weights and --output required')
