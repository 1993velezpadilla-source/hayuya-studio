# 3DH — new image → AAA 3D engine

3DH is a clean, separate engine. **It does not modify or import Hayuya V1 code.**

The architecture deliberately avoids the failure mode that hurt Hayuya V1: no nun-specific silhouette constants, no fixed face/body proportions, and no assumption that every input is a human. Every job starts from neutral inputs, generates multiple independent candidates, measures generic mesh health, renders candidates back to images when Blender is available, retries across seeds/backends, and only accepts a refinement that survives the quality gates.

## Core stack

- **TripoSG** — primary image-conditioned high-fidelity geometry candidate.
- **Microsoft TRELLIS** — independent single-view/multi-view candidate plus textured GLB path.
- **TripoSF / SparseFlex** — high-resolution reconstruction/refinement at 256/512/1024.
- **3DH Visual Judge** — 24-view turntable + nearest-view matching against every supplied source photo.
- **3DH Fix Loop** — candidate scoring, retry, selection, refinement acceptance, manifest.

All default upstreams are pinned in `sources.lock.json`; 3DH imports no proprietary Tripo web backend and no leaked/private code.

## Why multi-engine instead of one checkpoint

A single image is underconstrained. 3DH treats each public model as an independent geometry hypothesis. In `quality` mode it explores several deterministic seeds, rejects obviously broken/flat/degenerate candidates, and—when Blender is installed—compares rendered silhouettes/colors back to the actual input photos. The strongest candidates then pass through the high-resolution refiner and are judged again.

## Bootstrap

```bash
cd 3dh
python scripts/bootstrap_upstreams.py
```

Then install CUDA/PyTorch and the requirements/model weights documented by each pinned upstream.

## Generate

```bash
pip install -e .
3dh front.png side.png back.png --out ./run-001 --mode quality --refine-resolution 1024
```

Single image is valid too:

```bash
3dh object.png --out ./run-single
```

Outputs:

- `final/3dh-master.*` — selected master asset.
- `3dh-manifest.json` — every candidate, score, mesh metrics, visual matches, warnings and backend failures.
- `work/` — intermediate candidates and turntable renders for debugging/comparison.

## 3DH invariants

1. Hayuya V1 stays untouched.
2. No photo-specific constants or subject-specific geometry patches.
3. Keep a high-detail master; optimization/LOD is a later explicit stage.
4. A refiner cannot silently replace a stronger base mesh with a broken one.
5. Every upstream is pinned and license-audited before entering the default core.
6. Failures from one model/seed do not kill the whole job.
7. Multi-photo inputs are not assumed to be front/side/back; every photo chooses its nearest rendered view.
