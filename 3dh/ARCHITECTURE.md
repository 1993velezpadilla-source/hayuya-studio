# 3DH architecture v0.2

`input views -> candidate fan-out -> geometry QA -> 24-view render QA -> rank -> SparseFlex refine -> re-render/re-QA -> master export`

## Candidate fan-out

`TRELLIS` consumes one or multiple views. `TripoSG` provides an independent image-conditioned geometry prior. Quality mode evaluates multiple seeds from both instead of trusting the first stochastic sample.

## Geometry judge

The mesh judge measures model-agnostic properties: valid vertices/faces, degenerate ratio, component count as a soft feature, near-flat bounding boxes, UV presence, watertightness and artifact size. Nothing in this scorer contains human proportions or a particular reference silhouette.

## Visual judge

When Blender is available, 3DH renders 24 transparent turntable views around every candidate. Each supplied source image independently picks the rendered view that matches it best. The v0.2 visual score combines normalized silhouette IoU and foreground color-distribution similarity. Translation, crop and scale are normalized before silhouette comparison.

This avoids a major class of brittle hacks: the engine does not need to be told which image is "front", "side", or "back", and it does not assume the subject is a person.

## Fix loop

The engine ranks all base candidates using mesh health plus visual fidelity. It then attempts TripoSF on up to the top three. A refined asset is rendered and judged again. It is accepted only if it clears an absolute floor and does not collapse relative to its parent score; otherwise 3DH automatically tries the next base candidate.

## Next judge layers

The contracts are ready for learned image features, normal/depth consistency, region-aware repair, PBR rebaking, retopology/LOD and rigging without changing the generator/refiner interface.
