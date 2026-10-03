# 3DH v0.6 — image → AAA 3D engine

3DH is a clean engine built beside Hayuya V1. **It does not modify or import Hayuya V1 code.**

## Core pipeline

`images -> source QA -> TripoSG/TRELLIS hypotheses -> static mesh/PBR QA -> spherical RGB/depth/normal render lattice -> duplicate-aware source assignment -> spherical multi-view consistency -> TripoSplat Gaussian oracle -> cross-engine uncertainty -> rank -> TripoSF 1024 refine -> source-space restore -> 4K PBR rebake -> full re-judge -> AAA gate -> diagnostics + master GLB`

## v0.6 camera judge

The old single-elevation turntable is gone.

Mode-specific render coverage:

- **Quality:** 16 azimuths × elevations -30° / 0° / +30° = 48 camera views.
- **Balanced:** 12 azimuths × elevations -20° / +20° = 24 camera views.
- **Fast:** 12 azimuths × 0° = 12 views.

Every rendered view carries explicit azimuth/elevation metadata. Multi-view consistency uses great-circle camera distance instead of assuming all cameras live on one flat ring.

Render cache folders include the lattice specification and are cleaned before each judge render, so switching Quality/Balanced/Fast cannot leave stale images that poison scoring.

## Duplicate-aware multi-view

Near-duplicate source photos are clustered into one observation group.

Distinct groups receive distinct best-fit rendered cameras through maximum-weight assignment. Duplicate members may share the same rendered camera.

This prevents two opposite failures:

- front/side/back all cheating by reusing the same pretty front view;
- duplicate uploads being falsely forced onto different angles.

The AAA gate separately records:

- uploaded file count;
- unique camera-observation count;
- spherical multi-view consistency.

Multiple files that collapse to one unique observation do **not** count as real multi-view evidence.

## Source-image QA

Every input is audited before generation:

- resolution;
- foreground occupancy;
- subject edge/crop contact;
- sharpness;
- shadow clipping;
- highlight clipping.

Weak source photos are reported as uncertainty. They do not silently become “mesh failures.”

## Independent model stack

- **TripoSG** — per-view, multi-seed mesh hypotheses.
- **Microsoft TRELLIS** — joint multi-view textured GLB hypothesis.
- **TripoSF / SparseFlex** — 1024 high-resolution refinement.
- **TripoSplat** — MIT clean background-removal lane + independent Gaussian 3D oracle.

TripoSG's upstream BRIA RMBG-1.4 demo preprocessing remains quarantined. 3DH uses the pinned TripoSplat BiRefNet path.

## Geometry uncertainty

3DH computes normalized volumetric signatures for candidates from different engine families.

TRELLIS↔TripoSG agreement is recorded as **cross-engine consensus**. This is advisory only: it never changes the winner by itself and never overrides source-image/PBR/AAA gates.

A low consensus value means the independent engines fundamentally disagree about hidden geometry, so the result is marked high-uncertainty.

## Refinement + PBR

- No automatic master decimation.
- TripoSF 1024 refinement.
- Exact inverse of TripoSF's internal normalization.
- Original source scale/origin restored.
- Refined geometry stays GLB.
- Selected-to-active 4K rebake:
  - base color;
  - tangent normal;
  - roughness;
  - metallic.
- Parent texture/PBR regressions block promotion.

## GPU efficiency / resume

- TripoSplat loads once per oracle batch, not once per input image.
- Completed expensive candidates are content-addressed.
- v0.6 uses checkpoint state `3dh-0.6.0`; older judge results cannot leak into the new spherical pipeline.

## Generate

```bash
cd 3dh
pip install -e .
python scripts/bootstrap_upstreams.py
python scripts/bootstrap_models.py
3dh-doctor

3dh front.png side.png back.png --out ./run-001 --mode quality
```

Outputs:

- `final/3dh-master.*`
- `3dh-manifest.json`
- `3dh-diagnostics.json`
- `3dh-report.html`
- `3dh-selected-turntable.jpg`
- `work/renders/` — spherical beauty/depth/normal views + `views.json`
- `work/oracle/triposplat/`
- `work/state/`
- `work/*-pbr/`

The PR stays draft until a real CUDA Quality run passes the full AAA gate and the generated visual artifacts are inspected.
