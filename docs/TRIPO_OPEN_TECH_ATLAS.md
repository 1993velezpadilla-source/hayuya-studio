# Tripo Open Technology Atlas → HAYUYA 3D

Purpose: convert publicly documented Tripo/VAST research into an implementable HAYUYA pipeline. This document does not claim that the current commercial Tripo service is literally composed of these exact repositories. It maps published techniques from the same research ecosystem to observable product stages.

## 1. Input conditioning

### TripoSR precedent
TripoSR preprocesses the input by isolating/resizing the foreground before inference. The published runner can remove background, resize foreground by a ratio, normalize RGB/alpha, and preserve the processed input alongside the output.

### HAYUYA implementation target
- deterministic foreground crop and scale
- optional background removal
- subject occupancy target in frame
- alpha-safe neutral background
- preserve an immutable `input_conditioned.png` for every job
- quality metrics before generation: subject area, face area, blur, clipping, occlusion

This stage should be measured separately because a poor crop contaminates every later stage.

## 2. Coarse single-image reconstruction

### TripoSR precedent
TripoSR is a feed-forward Large Reconstruction Model style pipeline:
image → scene code → render/query representation → mesh extraction.
The public runner can extract the mesh directly or bake a texture through xatlas UV generation.

### HAYUYA implementation target
Use the existing HAYUYA image encoder/coarse shape module as a fast proposal stage, not as the final mesh. Its job is:
- pose/silhouette
- rough depth
- occupied volume
- semantic regions
- initial camera alignment

Gate on silhouette fidelity before expensive refinement.

## 3. High-fidelity shape synthesis

### TripoSG precedent
TripoSG publishes a large-scale rectified-flow transformer for high-fidelity image-to-3D shape generation. Its published architecture uses:
- image conditioning
- rectified-flow transformer
- 3D VAE latent representation
- SDF supervision
- surface-normal guidance
- eikonal loss
- large curated Image–SDF training pairs

### HAYUYA implementation target
The largest current HAYUYA quality gap should be attacked here:
- replace one-shot deformation as the final answer with an iterative latent shape-refinement stage
- train/fit against signed-distance or occupancy supervision
- add explicit surface-normal consistency
- add an eikonal/SDF regularizer where an SDF representation is used
- increase semantic conditioning around face, hands, layered cloth and silhouette extremities

For Stained Shade, face/veil/hands/stained-glass protrusions get separate high-frequency masks so the global body solve cannot erase them.

## 4. High-resolution arbitrary-topology surface

### TripoSF / SparseFlex precedent
TripoSF publishes a VAE for high-resolution arbitrary-topology modeling:
point cloud → sparse-transformer encoder → self-pruning sparse upsampling decoder → high-resolution SparseFlex parameters → mesh extraction.
The public implementation exposes 256/512/1024 extraction resolutions and recommends denser sampling for complex geometry; pruning improves open surfaces.

### HAYUYA implementation target
Add a dedicated surface-refine stage after semantic shape:
- adaptive sparse cells instead of globally dense voxels
- preserve open surfaces for veils, robes, cloth strips and thin props
- high sampling density only in high-curvature / semantic-detail regions
- self-prune empty space
- multi-resolution extraction, selecting mobile target after fidelity is established
- never use the game-ready triangle budget as the reconstruction budget

This is especially relevant to Stained Shade's layered torn cloth and stained-glass accents.

## 5. Part decomposition

### HoloPart precedent
HoloPart performs generative amodal 3D part segmentation and can decompose a mesh into complete parts, including reasoning about part structure rather than only visible connected components. It builds on the TripoSG family.

### HAYUYA implementation target
Represent characters as semantic parts before retopo:
- body
- head/face
- veil layers
- outer robe
- inner robe
- hands
- rope/belt
- crucifix
- stained-glass accent groups
- optional gameplay breakaway pieces

Use parts to prevent retopology from welding together things that must animate, disappear or use different materials.

## 6. UV and texture generation

### TripoSR precedent
The public TripoSR runner can use xatlas to create UVs and bake texture instead of only vertex color.

### TEXGen precedent
TEXGen is a feed-forward generative texture model that performs diffusion/flow-style generation directly in UV texture space. Its released implementation focuses on albedo generation over the mesh UV domain and uses image/depth-conditioned components.

### Current Tripo API signal
The current API separately exposes texture generation quality, PBR, texture model version, texture alignment, seeds and delight/de-lighting. Maximum documented texture quality is `extreme` (8K).

### HAYUYA implementation target
Split texture into its own product stage:
1. robust UV unwrap with seam/texel-density QA
2. reference-aligned base-color synthesis
3. separate material semantic masks
4. de-light input/reference before material inference
5. generate/refine base color in UV domain
6. derive/refine normal, roughness, metallic and AO independently
7. seam-aware dilation/inpainting
8. face/hands receive independent texture-detail budget
9. texture resolution is chosen independently of game mesh LOD

For mobile, generate master textures high-resolution first, then bake/pack down to engine targets.

## 7. Retopology / game-ready branch

### Tripo API precedent
The commercial API exposes H-series high-detail geometry separately from P-series clean topology / quad workflows and smart low-poly modes. This separation is important: reconstruction quality and game topology are different objectives.

### HAYUYA implementation target
Maintain two meshes:
- `reconstruction_master`: highest-fidelity geometry
- `game_mesh`: topology optimized for deformation and mobile rendering

Bake normal/AO/detail from master → game mesh. Do not ask one mesh to satisfy both reconstruction fidelity and runtime budget.

## 8. Skeleton prediction and skinning

### UniRig precedent
UniRig separates:
1. skeleton prediction using a GPT-like autoregressive transformer with Skeleton Tree Tokenization
2. skinning/attribute prediction using bone–point cross-attention

It predicts hierarchical skeleton topology first and skin weights second.

### HAYUYA implementation target
Upgrade AutoRig from fixed-template-only behavior:
- mesh encoder → skeleton hierarchy proposal
- validate/refine joints
- then skin-weight solve
- confidence per bone/joint
- topology-aware weight cleanup
- special treatment for layered cloth and props
- preserve reusable HAYUYA humanoid skeleton where appropriate, but allow nonstandard joints for special enemies

## 9. Quality gates

Each stage should emit measurable evidence instead of a single subjective "looks good":

### Input
- subject coverage
- face pixel area
- blur/occlusion flags
- alpha/background quality

### Geometry master
- silhouette error from reference
- multiview consistency
- face/hand/detail landmark error
- holes/non-manifold count
- thin-surface survival
- triangle density by semantic region

### Parts
- semantic part completeness
- accidental welds
- detached/floating fragments
- gameplay-breakaway readiness

### Texture/PBR
- UV overlap
- texel density
- seam error
- texture resolution
- base-color reference similarity
- normal/roughness/metallic completeness

### Rig
- skeleton hierarchy validity
- joint placement
- weight normalization
- deformation tests for idle/walk/crouch/crawl

## 10. Stained Shade benchmark plan

Run the same fixed input and seed through:
1. HAYUYA current pipeline
2. official Tripo H3.1 max-quality authorized run
3. official Tripo H3.1 parts pass
4. optional Tripo P2/game-ready pass
5. public Tripo nun references where downloads are explicitly permitted

Audit every model with `audit_glb.py` and compare with `compare_audits.py`.

The comparison is not "copy Tripo." It answers:
- where HAYUYA loses geometry detail
- whether the loss occurs before or after retopo
- whether texture resolution or UV quality is the bottleneck
- whether PBR channels are missing
- whether part separation helps layered cloth
- whether rigging/skinning destroys silhouette or face quality

## Sources / projects to study

- VAST-AI-Research/TripoSR — fast single-image reconstruction, MIT
- VAST-AI-Research/TripoSG — rectified-flow high-fidelity shape synthesis
- VAST-AI-Research/TripoSF — SparseFlex high-resolution arbitrary-topology surface representation, MIT
- VAST-AI-Research/HoloPart — generative amodal part segmentation
- CVMI-Lab/TEXGen — generative UV-domain mesh texture synthesis
- VAST-AI-Research/UniRig — autoregressive skeleton prediction + bone-point cross-attention skinning
- Official Tripo v3 API / CLI — observable commercial-stage parameters and authorized outputs

## Engineering conclusion for HAYUYA

The key architectural change is to stop treating image→3D as one monolithic generation step. HAYUYA should preserve explicit artifacts between stages:

`input_conditioned`
→ `coarse_scene`
→ `semantic_shape`
→ `surface_master`
→ `parts`
→ `uv_master`
→ `texture_pbr_master`
→ `game_mesh`
→ `baked_game_materials`
→ `skeleton`
→ `skinned_asset`
→ `animation_validation`

That makes every quality loss attributable and fixable.
