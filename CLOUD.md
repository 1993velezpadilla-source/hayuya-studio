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
