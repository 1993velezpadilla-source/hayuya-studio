# 3DH architecture v0.6

`observations -> source QA -> hypothesis fan-out -> static QA -> spherical render QA -> duplicate-aware source↔camera assignment -> spherical multi-view consistency -> Gaussian oracle -> cross-engine uncertainty -> refinement -> source-space restore -> PBR transfer -> full re-judge -> AAA gate -> report/master`

## 1. Source quality

3DH records image quality separately from reconstruction quality. Resolution, foreground occupancy, crop/edge contact, sharpness and exposure clipping are stored in the manifest/report.

The engine does not pretend poor source evidence is a confident geometry signal.

## 2. Spherical render lattice

Quality mode renders 48 views using three elevation rings (-30°, 0°, +30°) and 16 azimuths. Balanced renders 24 views across two elevation rings. Fast uses a single 12-view ring.

Each render writes explicit camera metadata to `views.json`.

## 3. Duplicate-aware source matching

3DH builds complete source×render similarity and source×source similarity matrices.

Near-duplicate sources are clustered. A Hungarian maximum-weight assignment is solved over **unique observation groups**, allowing duplicate images to share a render while forcing genuinely distinct observations onto distinct cameras.

## 4. Spherical consistency

Multi-view consistency uses great-circle distance between the assigned camera directions, not flat index distance.

Visually distinct source observations should correspond to meaningful angular separation. Similar/duplicate sources are allowed to remain close.

## 5. Static + render + Gaussian judges

Candidates are measured through independent signals:

- mesh topology/material health;
- source silhouette/foreground appearance;
- rendered depth stability;
- rendered normal stability;
- spherical multi-view consistency;
- TripoSplat Gaussian occupancy agreement.

The Gaussian oracle remains capped at 10% score influence.

## 6. Cross-engine uncertainty

TRELLIS and TripoSG candidates receive normalized voxel signatures. Agreement with another engine family is written as `cross_engine_consensus_score`.

This score is **diagnostic only**. It does not vote the candidate up or down. Its purpose is to expose hidden-shape uncertainty when different engines disagree.

## 7. Refinement / PBR contract

TripoSF normalization is mirrored and inverted so refined geometry returns to source scale/origin.

If a parent carries appearance, Blender rebakes base color, tangent normal, roughness and metallic onto refined geometry. Missing parent PBR channels create a selection block.

## 8. State isolation

The v0.6 content fingerprint includes exact input bytes and engine parameters. Camera-lattice render directories include their lattice specification and are cleaned before render, eliminating stale-view contamination between modes.

## 9. Diagnostics

The mobile HTML/JSON report includes:

- source-image QA;
- ranked candidate diagnostics;
- weakest source match;
- matched azimuth/elevation;
- duplicate observation groups;
- spherical multi-view score;
- Gaussian oracle agreement;
- cross-engine geometry disagreement;
- selection/PBR failures;
- spherical contact sheet.

## 10. Hard gate

A multi-image Quality E2E requires healthy geometry, visual agreement, depth/normal stability, actual Gaussian-oracle execution, more than one unique observation when multiple files were supplied, spherical multi-view consistency, preserved appearance, required PBR channels, and no selection block.
