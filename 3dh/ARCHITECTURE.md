# 3DH architecture v0.5

`observations -> hypothesis fan-out -> static mesh/PBR QA -> 24-view RGB/depth/normal renders -> distinct multi-view source assignment -> Gaussian oracle -> rank -> 1024 refinement -> transform restore -> PBR rebake -> full re-judge -> AAA gate -> report/master`

## Multi-view assignment

Older 3DH scoring allowed each source image to independently choose its best rendered view. That could let several different photographs all select the same front render.

v0.5 builds a complete source×render similarity matrix and solves a maximum-weight one-to-one assignment. With 24 rendered angles, each source gets a distinct candidate view.

It then compares:
- visual diversity between source photographs
- angular diversity between their assigned turntable views

Duplicate/similar sources are allowed to land near each other. Distinct source observations must spread around the turntable or multi-view consistency falls.

## Render and 3D judges

Each candidate receives:
- 24 beauty renders
- 24 normalized-depth renders
- 24 surface-normal renders
- source silhouette/appearance matching
- multi-view angular consistency
- TripoSplat Gaussian occupancy agreement

The Gaussian oracle remains advisory at 10% score weight.

## Refinement and PBR

TripoSF reconstruction is inverse-transformed to the original source coordinate space. Textured parents are rebaked to refined geometry with base color, tangent normal, roughness and metallic. Missing parent PBR channels block promotion.

## GPU efficiency

TripoSplat is loaded once for the entire oracle batch rather than once per image. Completed work remains content-addressed and resumable; the v0.5 judge invalidates older checkpoints.

## Diagnostics

Every completed job writes:
- ranked candidate diagnostics
- weakest source-image match and render angle
- gate failures/warnings
- mobile-friendly HTML report
- 24-view selected-model contact sheet when renders exist

## Hard gate

A multi-image Quality E2E requires healthy geometry, source visual agreement, depth/normal stability, Gaussian oracle execution, multi-view consistency, surface appearance, required PBR channels, and no selection block.
