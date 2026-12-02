# Competitor contract research — 2026-12-02

Direct browser access remained blocked by DNS for all four public sites. Official public documentation was retrieved through web search, and four small local OpenAPI subsets were authored from documented fields. These are NOT vendor-issued schemas, captured JavaScript, observed traffic, or recovered server implementations. REA 6.10.1 inspect-api-contract exited 0 for each subset; this validates analysis of the local representations, not the remote services.

| Provider | Public source | REA parent evidence ID |
|---|---|---|
| Tripo | https://developers.tripo3d.ai/en/docs/generation-image-to-model/standard | ev_4e043e9403e5991c24d35904f6f76b1bc0e9e24b82a94f68614cd07fdc2288c5 |
| Meshy | https://docs.meshy.ai/en/api/image-to-3d | ev_80a7649185b6a55e8a3e0cc130d8fa8ccd3765f738e66985771287209c828e1d |
| Rodin | https://docs.hyper3d.ai/en/api-specification/rodin-gen2-5 | ev_4f4b0526a790c9c783c721e8a2beb7574da6f45972cb39a88a887f7f320be2d7 |
| Hi3D | https://docs.hi3d.ai/en/api/api-reference/list/create-task | ev_0c601cbbd95d48916d4be8161038627e6d7f72f2fed319c526ed3f5949bb5694 |

## HAYUYA implementation

Independent production_plan.mjs preserves source geometry, separates geometry/texture seeds, specifies a triangle budget, requests per-map resolution and requires geometry/decoded-texture/UV/visual QA. Local Node self-test passed 13 assertions; REA analyze-javascript-application exited 0. Git blob d5ce2a2ba8e4e0efc23a4cdda73ebb32c1021282 matches the local tested file. Commit 762c6070016b16181b79681c35fb8459c946d86e.

This is a planner, not a stage executor; 8192 is a request target not a demonstrated output. Earlier structural gate accepts only 2048/4096 and needs extension before 8192 can be certified. No private access, provider calls, model generation, engine weights retrieval, or commercial quality equivalence established. Public research model candidate: https://github.com/VAST-AI-Research/TripoSG — separate from Tripo's commercial backend. Full evidence files exist locally in contracts_round2; only their identifiers are recorded here.
