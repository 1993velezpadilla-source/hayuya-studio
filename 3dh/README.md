# 3DH v0.4 — image → AAA 3D engine

3DH is a clean engine built beside Hayuya V1. **It does not modify or import Hayuya V1 code.**

No nun-specific silhouette constants, no fixed human proportions, no hard-coded front/side/back labels, and no hidden master-mesh decimation.

## Core pipeline

`images -> mesh hypotheses -> static QA -> 24-view RGB/depth/normal QA -> TripoSplat Gaussian oracle -> rank -> TripoSF 1024 refine -> transform restore -> PBR rebake -> re-judge -> AAA gate -> master GLB`

Pinned default sources:

- **TripoSG** — independent image-conditioned mesh hypotheses.
- **Microsoft TRELLIS** — joint single/multi-view textured GLB hypotheses.
- **TripoSF / SparseFlex** — 1024-class high-resolution geometry refinement.
- **TripoSplat** — MIT Gaussian 3D prior used for clean background removal and as a low-weight independent 3D oracle.

The default TripoSG demo's BRIA RMBG-1.4 path is explicitly disabled/quarantined. 3DH runs TripoSG through its own clean runner using the pinned TripoSplat BiRefNet weights instead.

## What v0.4 adds

- Content-addressed crash-safe GPU resume.
- 4096 texture target by default.
- Full-resolution master policy (`--faces -1`).
- Real multi-seed TripoSG.
- TripoSG fan-out across every supplied source image.
- TRELLIS joint multi-view lane.
- 24-view beauty, depth and normal judging.
- TripoSplat Gaussian oracle, up to 131,072 Gaussians per oracle lane by default.
- Oracle is deliberately capped at **10% score weight**; it can expose hidden-volume disagreement but cannot overrule stronger mesh/photo evidence alone.
- TripoSF inverse normalization back to source scale/origin.
- GLB-preserving refined geometry.
- Base color + tangent normal + roughness + metallic rebake.
- PBR regression blocking.
- Separate Python/CUDA executables for TripoSG, TRELLIS, TripoSF and TripoSplat.
- Official model-weight bootstrap.
- Strict GPU AAA E2E gate.

## Bootstrap

```bash
cd 3dh
pip install -e .
python scripts/bootstrap_upstreams.py
python scripts/bootstrap_models.py
3dh-doctor
```

The model bootstrap pulls only the declared official model repositories:

- `VAST-AI/TripoSG`
- `VAST-AI/TripoSplat`
- `VAST-AI/TripoSF` (1024 reconstruction checkpoint)

Backend runtimes can be isolated:

```bash
export 3DH_PYTHON_TRIPOSG=/opt/3dh/triposg/bin/python
export 3DH_PYTHON_TRELLIS=/opt/3dh/trellis/bin/python
export 3DH_PYTHON_TRIPOSF=/opt/3dh/triposf/bin/python
export 3DH_PYTHON_TRIPOSPLAT=/opt/3dh/triposplat/bin/python
3dh-doctor
```

## Generate

```bash
3dh front.png side.png back.png --out ./run-001 --mode quality
```

Quality mode uses all available Gaussian-oracle views. Balanced mode uses one oracle view. Fast mode skips the Gaussian oracle. You can explicitly disable it with `--no-gaussian-oracle`.

Completed candidates are checkpointed under `work/state/`; repeated identical jobs resume them. Changing input bytes or the v0.4 pipeline state invalidates stale checkpoints.

## Outputs

- `final/3dh-master.*` — selected full-resolution master.
- `3dh-manifest.json` — every candidate, judge metric, oracle score and failure.
- `work/renders/` — beauty/depth/normal turns.
- `work/oracle/triposplat/` — independent Gaussian priors.
- `work/state/` — crash-safe checkpoints.
- `work/*-pbr/` — rebaked PBR maps.

## Hard GPU gate

```bash
python scripts/e2e_gate.py front.png side.png back.png --out ./aaa-e2e
```

The final gate rejects broken/flat geometry, missing render validation, low visual/depth-normal scores, missing surface appearance, required PBR loss, or any selection block.

The GitHub GPU workflow is manual and targets a self-hosted runner labeled `gpu,3dh`; it is intentionally not auto-triggered.

## Invariants

1. Hayuya V1 stays untouched.
2. No subject-specific geometry constants.
3. No automatic master decimation.
4. Source scale/origin survive refinement.
5. Parent appearance/PBR cannot silently regress.
6. Independent models are hypotheses, never treated as ground truth.
7. TripoSplat oracle has a strict low score weight.
8. Failed lanes do not kill the whole job.
9. Completed expensive work resumes.
10. Default sources + model origins are explicitly declared and audited.
11. BRIA RMBG-1.4 is not part of the default 3DH runtime.
12. PR remains draft until a real CUDA master passes the AAA gate.
