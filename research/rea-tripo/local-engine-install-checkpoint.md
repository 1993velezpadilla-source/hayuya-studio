# Local engine installation checkpoint — 2026-12-02

Shared local workspace: `/mnt/data/rea_restore/engines`, alongside `kindria-rea-portable/bin/rea` (6.10.1).

## Verified source staging and REA inspection

| Public engine | Staged source | Upstream Git blob SHA | REA evidence ID | Code objects |
|---|---|---|---|---|
| TripoSG | `scripts/inference_triposg.py` | 8076876cdc7400a1a06fcc12467452dae0153d4c | ev_8ca4c6bdbe3cd980d87af2c3c8c45bedc2ce78cf96783c909ef58edcbbebd69b | 5 |
| Hunyuan3D-2.1 | `demo.py` | cdb0a0ae5d7092272ee38a7cfe7888d4fd184b3d | ev_3cdaa4f6b5fe81338ba6343b84dafdcaf30e6628834df217d0ca6ae3552e1622 | 1 |

Both original source copies matched upstream Git blobs, compiled locally to CPython 3.13 pyc and `rea inspect-python-pyc` exited 0 for each. REA inspects metadata/marshal objects, not neural inference or runtime behavior. Full local evidence in `engines/evidence`.

## Actual installation attempts

Shallow git clones of `VAST-AI-Research/TripoSG`, `Tencent-Hunyuan/Hunyuan3D-2.1`, and `Tencent-Hunyuan/Hunyuan3D-Omni` each exited 128 (`Could not resolve host: github.com`). Hugging Face DNS resolution also failed. PyTorch 2.10.0+cpu, CUDA unavailable, zero GPU devices; triposg, hy3dshape, hy3dpaint, diffusers, transformers not installed. No weights acquired, no full installation, no model render or runtime inference capture. Commercial H3.1 and Hunyuan3D 3.1 are remote references, not local installables obtained in this session.

## Commercial project gate

Omni license has geographic restrictions (EU, UK, South Korea excluded) and prohibits use of its works or outputs to improve other AI models. Hunyuan3D-2.1 texture pipeline source header refers to a non-commercial license; exact applicable terms for each component and weight release require verification before game use. TripoSG code MIT does not itself establish licensing of all weights/dependencies. No vendor code or output merged into HAYUYA, no private access or license circumvention.

## Next real benchmark acceptance

Authorized GPU host with network access, verified model revisions and rights, both public engines fully installed beside REA, identical owned reference PNG, fixed seed, preserve raw GLB and textures, capture actual runtime and evaluate both outputs. Do not certify a synthetic or procedural stand-in as a neural render.