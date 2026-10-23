# HAYUYA ↔ Tripo Benchmark Lab

This lab compares HAYUYA-generated assets with Tripo outputs obtained through Tripo's **official API/CLI and the account's real entitlements**.

It does not alter subscription flags, bypass export restrictions, extract credentials, or download assets the service has not authorized.

## Benchmark passes

- `h31-max`: H3.1 geometry Ultra, 2M face limit, PBR, latest texture model, `texture_quality=extreme` (8K).
- `h31-max-autofix`: same maximum pass with official input auto-fix and image-aligned orientation.
- `h31-ultra`: detailed geometry + detailed textures.
- `h31-parts`: separate structure pass; texture/PBR are disabled because Tripo documents these options as incompatible with Generate Parts.
- `h31-smart-lowpoly`: clean lower-poly comparison.

The fixed default seed is 1337 so reruns can separate parameter changes from random geometry changes.

## Output evidence

Each authorized generation preserves:
- exact request parameters;
- task creation/result metadata;
- credits consumed as reported by the official task;
- every output URL that the task authorizes, downloaded immediately before temporary URLs expire;
- GLB audit JSON/text;
- optional HAYUYA-vs-Tripo metric comparison.

The GLB auditor measures mesh/primitive counts, estimated triangles, summed vertex counts, materials, UV sets, normals/tangents, PBR texture slots, embedded texture dimensions, skins/joints, morph targets, animations, cameras and glTF extensions.

## GitHub Actions

Workflow: `.github/workflows/hayuya-tripo-benchmark.yml`.

For unattended runs, add a repository Actions secret named `TRIPO_API_KEY` from the official Tripo developer console. Never commit or paste the key into chat.

The workflow intentionally stops before generation if the secret or input is missing, so it cannot accidentally spend credits.

## Agent/device-code alternative

Tripo's official CLI supports device-code login. On a trusted machine:

~~~bash
npm install -g tripo-cli
tripo login
tripo doctor
~~~

The human approves the one-time code in Tripo's browser page. No password/API key needs to be shared with the agent. After login the CLI can run `tripo make`, wait for completion and download the authorized model/preview/task metadata.

## Reference-image rule

For the Stained Shade apples-to-apples experiment, do not silently substitute a different concept image. The recovered Stained Shade master build sheet is a valid master reference, but the repository should label it separately until the exact historical Tripo input file is positively identified.
