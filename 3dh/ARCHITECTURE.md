# 3DH architecture v0.3

`input observations -> hypothesis fan-out -> mesh/PBR QA -> 24-view beauty+depth+normal QA -> rank -> 1024 refine -> transform restore -> PBR transfer -> re-QA -> AAA gate -> master`

## 1. Hypothesis fan-out

TRELLIS receives the complete image set jointly. TripoSG receives each supplied image as an independent lane and explores deterministic seeds. A source image is never assumed to be front, side or back.

## 2. Mesh + material judge

The static judge measures model-agnostic properties: vertices/faces, severe degeneracy, components, near-flat bounds, UVs, vertex colors, material/texture counts, PBR texture channels, watertightness and artifact size.

No human-body dimensions or source-photo-specific constants exist in this layer.

## 3. Render judge

For every candidate, Blender renders a 24-angle turntable plus analysis passes:

- beauty RGBA
- normalized depth
- encoded surface normals

Each source image independently selects its nearest beauty view. Source matching combines normalized silhouette IoU and foreground appearance similarity.

Depth/normal passes are evaluated independently for severe adjacent discontinuities and disappearing-view coverage. This is deliberately a conservative stability signal; it is not used to smooth away legitimate fine detail.

## 4. Score fusion

When all render signals exist:

- 50% static mesh/material score
- 36% source-image visual score
- 14% rendered depth/normal stability

If a signal is unavailable, weighting falls back without inventing a score.

## 5. Refinement contract

TripoSF normalizes input meshes internally. 3DH mirrors that transform and inverts it after reconstruction so the refined mesh returns to the parent scale and origin. The restored asset stays GLB.

Only top-ranked bases are refined. A refinement must clear both an absolute score floor and a relative parent-quality floor.

## 6. PBR preservation

If a parent carries surface appearance, 3DH transfers appearance to the refined topology in Blender using selected-to-active baking:

- base color
- tangent-space normal
- roughness
- metallic

After export, the refined GLB is inspected again. Missing parent texture/PBR channels produce `selection_blocked_reason`; the refinement remains available for inspection but cannot become the master.

## 7. Crash-safe state

Each completed candidate is stored with a content-addressed key derived from:

- exact input-image bytes
- master face policy
- texture size
- refinement resolution
- backend
- seed
- pipeline state version

Changing an input or material pipeline version invalidates stale checkpoints automatically.

## 8. Runtime isolation

The control plane can invoke different Python interpreters per backend:

- `3DH_PYTHON_TRIPOSG`
- `3DH_PYTHON_TRELLIS`
- `3DH_PYTHON_TRIPOSF`

This prevents CUDA/native dependency conflicts from forcing all upstream engines into one environment.

## 9. AAA E2E gate

The final hard gate requires:

- healthy non-flat geometry
- overall score floor
- render-to-reference visual score
- rendered depth/normal stability score
- surface appearance
- required PBR channels
- no selection block

The manual GPU workflow runs only on a prepared self-hosted `gpu,3dh` runner. It is not automatically scheduled and therefore does not create surprise compute spend.
