# 3DH architecture v0.4

`observations -> mesh hypothesis fan-out -> RGB/depth/normal judge -> independent Gaussian 3D oracle -> rank -> 1024 refinement -> source-space restore -> PBR transfer -> complete re-judge -> AAA gate -> master`

## Mesh hypotheses

TRELLIS consumes all images jointly. TripoSG produces independent hypotheses per input view and seed. Inputs are unordered observations, not prescribed camera labels.

3DH does **not** invoke TripoSG's upstream BRIA demo preprocessing. Its clean runner supplies a valid alpha matte generated with the pinned TripoSplat BiRefNet implementation/weights before entering TripoSG's crop/composite path.

## Static judge

Measures model-agnostic mesh/material health: vertex/face validity, degeneracy, components, near-flat bounds, UVs, vertex color, material/texture counts, PBR channels, watertightness and artifact size.

## Render judge

Every candidate gets a 24-angle Blender turntable:

- beauty RGBA
- normalized depth
- encoded surface normals

Each source independently selects its nearest beauty view. Source matching uses normalized silhouette IoU plus foreground appearance. Depth/normal analysis detects severe discontinuity and disappearing-view failures.

## Gaussian oracle

TripoSplat independently converts source observations to learned 3D Gaussian clouds. 3DH normalizes candidate surface samples and Gaussian centers into robust unit space, builds low-resolution dilated occupancy signatures, and computes per-view volumetric IoU.

Oracle fusion is conservative:

`final_after_oracle = 0.90 * existing_score + 0.10 * oracle_score`

It is another learned opinion—not truth. It cannot independently rescue a candidate rejected by PBR/selection gates.

Quality mode can use all source oracle lanes; balanced uses one; fast skips it.

## Refinement + appearance

Top candidates pass through TripoSF. Because TripoSF normalizes inputs internally, 3DH records and inverses that transform so reconstruction returns to source scale/origin.

If the parent has appearance, Blender selected-to-active baking transfers:

- base color
- tangent normal
- roughness
- metallic

The refined GLB is fully inspected and rendered again. Lost PBR channels create a selection block.

## State

v0.4 content fingerprints include exact input bytes, face policy, texture size, refine resolution, oracle enablement and pipeline version. Stale candidates cannot silently survive a judge change.

## Runtime + model bootstrap

Backends may run in separate Python/CUDA environments:

- `3DH_PYTHON_TRIPOSG`
- `3DH_PYTHON_TRELLIS`
- `3DH_PYTHON_TRIPOSF`
- `3DH_PYTHON_TRIPOSPLAT`

`bootstrap_models.py` installs declared official TripoSG, TripoSplat and TripoSF weights into deterministic locations. `3dh-doctor` then checks source provenance, backend imports, CUDA, Blender and required model files before E2E.

## AAA gate

Final selection must have healthy geometry, source-image visual validation, depth/normal stability, surface appearance, required PBR channels and no selection block. The manual GPU workflow publishes the final master, manifest, renders and oracle artifacts for inspection.
