# 3DH architecture v0

`input views -> candidate fan-out -> generic geometry QA -> rank -> SparseFlex refine -> re-QA -> master export`

## Candidate fan-out

`TRELLIS` consumes one or multiple views. `TripoSG` provides an independent image-conditioned geometry prior. Quality mode evaluates multiple seeds from both instead of trusting the first stochastic sample.

## Judge / Fix loop

The v0 judge measures model-agnostic geometry properties: valid vertices/faces, degenerate ratio, component count as a soft feature, near-flat bounding boxes, UV presence, watertightness and artifact size. Nothing in this scorer contains human proportions or a particular reference silhouette.

The loop ranks all base candidates, then attempts TripoSF on up to the top three. A refined asset is accepted only if it clears an absolute floor and does not collapse relative to its parent score. Otherwise 3DH automatically tries the next base candidate.

## Next judge layer

Rendered-view comparison is additive: render canonical views from each candidate; match provided source images to the nearest candidate view; score silhouette IoU + learned image features + normal/depth consistency. It can plug into the same candidate score without hard-coding a particular source photo.
