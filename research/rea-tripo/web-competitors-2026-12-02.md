# HAYUYA — REA-only public web competitor pass

2026-12-02. REA executable verified at version 6.10.1. No alternate reverse-engineering tool, login, API calls, paid generation, or access-control bypass used. Chromium is the browser selected by REA.

| Candidate | Public URL selected | REA launch | REA connect |
|---|---|---|---|
| Tripo Studio | https://studio.tripo3d.ai/ | Chromium sandbox startup failure | Navigation failed before initial capture |
| Meshy | https://www.meshy.ai/ | Same | Same |
| Hyper3D / Rodin | https://hyper3d.ai/ | Same | Same |
| Hitem3D | https://www.hitem3d.ai/ | Same | Same |

All eight capture invocations exited 1. The connect runs used the existing CDP browser on loopback, not a new unprotected browser. Each reported zero retained events and no completed steps. REA target listing subsequently observed Hitem3D URL; this is not proof of page content. `analyze-web-bundle` for Tripo after the browser navigated away and for Hitem3D returned `target_unavailable` / `target_not_allowed`. No successful bundle capture, source recovery, quality comparison, or model generation. Prior Tripo public SDK excerpt analysis is separate evidence and is not evidence of server implementation.

Next acceptance criterion: successful REA capture of a public page on a network-enabled authorized browser, then compare observed generation UI, reference input, geometry controls, texture controls and exports. Client-side behavior is not the neural backend. No HAYUYA core changes in this checkpoint.
