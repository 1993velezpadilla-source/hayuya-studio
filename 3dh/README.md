# 3DH v0.5 — image → AAA 3D engine

3DH is a clean engine built beside Hayuya V1. **It does not modify or import Hayuya V1 code.**

## Core pipeline

`images -> TripoSG/TRELLIS hypotheses -> static QA -> 24-view RGB/depth/normal judge -> distinct multi-view assignment -> TripoSplat Gaussian oracle -> rank -> TripoSF 1024 refine -> source-space restore -> 4K PBR rebake -> complete re-judge -> AAA gate -> master GLB`

### v0.5 additions

- Multi-photo sources can no longer all reuse the same pretty front render.
- Exact maximum-weight one-to-one source→render assignment.
- Source-image diversity vs assigned angular diversity consistency score.
- Similar/duplicate source photos are allowed to map to neighboring angles.
- Different source photos are expected to spread meaningfully around the 360° turntable.
- Multi-view consistency becomes a hard AAA gate for multi-image jobs.
- TripoSplat oracle now loads **once per job** and processes all oracle source views in one GPU process.
- Mobile-friendly `3dh-report.html`, `3dh-diagnostics.json`, and selected 24-view contact sheet.
- Diagnostic report names the weakest source image, matched render angle, low PBR/geometry/oracle signals, and selection blocks.
- Checkpoint state bumped to `3dh-0.5.0`.

## Default sources

- **TripoSG** — per-view, multi-seed mesh hypotheses.
- **Microsoft TRELLIS** — joint multi-view textured GLB hypothesis.
- **TripoSF / SparseFlex** — 1024 high-resolution geometry refinement.
- **TripoSplat** — MIT background-removal path + independent Gaussian 3D oracle.

The upstream TripoSG demo's BRIA RMBG-1.4 dependency remains quarantined; 3DH's clean runner uses the pinned TripoSplat BiRefNet path instead.

## Generate

```bash
cd 3dh
pip install -e .
python scripts/bootstrap_upstreams.py
python scripts/bootstrap_models.py
3dh-doctor

3dh front.png side.png back.png --out ./run-001 --mode quality
```

Outputs include:
- `final/3dh-master.*`
- `3dh-manifest.json`
- `3dh-diagnostics.json`
- `3dh-report.html`
- `3dh-selected-turntable.jpg`
- `work/renders/`
- `work/oracle/triposplat/`
- `work/state/`
- `work/*-pbr/`

Quality mode uses all source Gaussian-oracle lanes, Balanced uses one, Fast skips the oracle. All expensive completed stages are resumable.

The PR stays draft until a real CUDA model passes the full AAA E2E gate.
