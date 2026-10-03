# 3DH v0.3 — image → AAA 3D engine

3DH is a clean engine built beside Hayuya V1. **It does not modify or import Hayuya V1 code.**

The engine is deliberately generic: no nun-specific silhouette constants, no fixed human proportions, no assumption that inputs are front/side/back, and no hidden master-mesh decimation.

## Core pipeline

`images -> multi-backend/multi-seed hypotheses -> mesh QA -> 24-view RGB/depth/normal judge -> rank -> TripoSF 1024 refine -> source-space restore -> PBR rebake -> re-judge -> AAA gate -> master GLB`

Default pinned upstreams:

- **TripoSG** — independent image-conditioned geometry hypotheses.
- **Microsoft TRELLIS** — single/multi-view textured GLB hypotheses.
- **TripoSF / SparseFlex** — high-resolution 256/512/1024 reconstruction/refinement.

All default sources are pinned by repository + exact commit in `sources.lock.json`. The bootstrap and provenance audit fail closed on mismatched origins, commits, or missing license files. Proprietary/private leaked backends are not imported.

## What v0.3 adds

- Full-resolution master policy: `--faces -1` by default.
- 4096 texture target by default.
- Real multi-seed TripoSG sampling.
- Multi-photo TripoSG fan-out over every supplied image.
- TRELLIS joint multi-view lane.
- 24-view Blender beauty renders.
- Per-input nearest rendered-view matching.
- Silhouette + foreground appearance scoring.
- Additional depth/normal render passes for severe geometry-instability detection.
- TripoSF inverse normalization: refined geometry returns to parent scale/origin.
- GLB-preserving refinement path.
- PBR-aware material inspection.
- Selected-to-active rebake of base color, tangent normal, roughness and metallic.
- PBR regression blocking: a refinement cannot become final if it loses parent channels.
- Content-addressed checkpoints/resume for expensive GPU jobs.
- Separate Python/CUDA environments per backend.
- Strict automated AAA E2E gate.

## Bootstrap

```bash
cd 3dh
python scripts/bootstrap_upstreams.py
pip install -e .
```

Backend runtimes may be isolated:

```bash
export 3DH_PYTHON_TRIPOSG=/opt/3dh/triposg/bin/python
export 3DH_PYTHON_TRELLIS=/opt/3dh/trellis/bin/python
export 3DH_PYTHON_TRIPOSF=/opt/3dh/triposf/bin/python
3dh-doctor
```

If these variables are omitted, 3DH uses the control-plane Python executable for that backend.

## Generate

Single image:

```bash
3dh object.png --out ./run-single
```

Multi-image:

```bash
3dh front.png side.png back.png --out ./run-001 --mode quality
```

Completed candidates and raw refinements are checkpointed under `work/state/`. Re-running the same job resumes valid stages. Use `--no-resume` only when a clean regeneration is required.

Outputs:

- `final/3dh-master.*` — selected master asset.
- `3dh-manifest.json` — candidates, mesh/PBR metrics, visual matches, depth/normal metrics, failures and provenance.
- `work/renders/` — 24-view beauty/depth/normal judge renders.
- `work/state/` — content-addressed candidate checkpoints.
- `work/*-pbr/` — rebaked PBR textures when refinement needs appearance transfer.

## AAA gate

On a prepared CUDA machine:

```bash
python scripts/e2e_gate.py front.png side.png back.png --out ./aaa-e2e
```

The gate fails if the final asset is broken/flat, below score thresholds, missing visual or depth/normal validation, untextured, selection-blocked, or missing required PBR channels.

A manual GitHub workflow also exists at `.github/workflows/3dh-e2e-gpu.yml`. It targets a self-hosted runner labeled `gpu` and `3dh`; it is intentionally not started automatically.

## 3DH invariants

1. Hayuya V1 stays untouched.
2. No photo-specific or subject-specific geometry constants.
3. No automatic master-mesh decimation.
4. Refinement must restore source transform.
5. Parent texture/PBR quality cannot silently regress.
6. Failed seeds/backends do not kill the whole job.
7. Completed GPU work can resume after interruption.
8. Every default upstream is pinned and license-audited.
9. Multi-photo inputs are unordered observations, not hard-coded camera labels.
10. The PR remains draft until a real CUDA AAA E2E asset passes the gate.
