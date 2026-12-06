# HAYUYA Cloud V1
Three visible engines: TripoSG, Hunyuan3D 2.0 and Hunyuan3D Mini Turbo. Each adapter is an isolated official Space embedded in the same shell. Only one iframe is active. Direct links are a fallback for browser embedding restrictions. No API credentials, model downloads, GPU purchases, or third-party job submission are performed by the shell itself.
 
## Portable online launcher
Open index.html locally or deploy this branch as a Vercel Preview. Internet and provider GPU quota are required. The workflow packages the HTML and engine manifest into a portable online artifact. This is NOT a self-contained inference runtime.
 
## Local portable source staging
Each upstream Space and model is listed in engines.json. The optional script tools/stage-engine.py downloads a chosen engine's upstream source snapshot and weights into its own directory, records resolved commits, and can be rerun with the lock file. Dependencies, CUDA compatibility, texture dependencies and actual generation still require validation; do not label staged source as a certified portable executable.
 
## Legacy
The original index is preserved as legacy-studio.html; existing hub.js, hub.css and API files are unchanged. No native-engine link is shown in the cloud UI. Hidden is not access control.
 
## Qualification
The CI browser test checks exactly three buttons, active workspace isolation, switching, fallback links and preservation of the legacy page using intercepted requests. It does NOT prove upstream GPU generation. Run one real image-to-GLB generation per engine before production certification. Check license terms, including Tencent's non-commercial terms in its Space source and TripoSG's texture/background-removal dependencies, before commercial deployment.
 
2.5 is intentionally not listed: no public installable weights verified. 2.0 is the requested fallback.

## V1.4 cloud routing
Default: Hunyuan3D 2.0 (real geometry PASS). Mini points to frogleo/Image-to-3D (community source declares Mini Turbo; real GLB PASS, weights not runtime-attested). TripoSG remains visible with an explicit failure warning. Official Mini source remains the staging target; no portable runtime is certified. Provider attribution is displayed before user uploads. See runs 47669915795 and 47670309430. Textures not certified.

## V1.5 TripoSG recovery
Official geometry endpoint failed twice, including a pre-isolated image. Generic RuntimeError does not establish root cause. Public provider discovery is read-only: no credentials, uploads or remote source execution. Candidates are not approved until their source/model declaration, runtime, endpoint, privacy terms and genuine GLB test are reviewed. Do not silently use another model. Hunyuan 2.0 and community Mini remain unchanged.

## V1.6 — two-engine edition (current)
Owner requested pausing TripoSG. Only Hunyuan3D 2.0 and Mini are visible and selectable; TripoSG is disabled in the manifest and absent from the UI routing table. Historical discovery workflow is manual-only. Prior geometry PASS evidence remains runs 47669915795 and 47670309430. Mini is community-hosted, as disclosed in UI. Native Hayuya remains preserved and hidden. No new inference is claimed for this UI change; local portable and texture validation remain pending. Older sections describe historical versions.
