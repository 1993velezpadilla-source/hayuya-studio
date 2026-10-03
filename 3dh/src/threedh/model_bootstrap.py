from __future__ import annotations

import shutil
from pathlib import Path


TRIPOSF_1024_FILE = "vae/pretrained_TripoSFVAE_256i1024o.safetensors"


def _require_hf():
    try:
        from huggingface_hub import hf_hub_download, snapshot_download
    except ImportError as exc:
        raise RuntimeError(
            "huggingface_hub is required for model bootstrap; "
            "install 3DH normally or pip install huggingface_hub"
        ) from exc
    return hf_hub_download, snapshot_download


def install_triposg(vendor_root: Path) -> Path:
    _, snapshot_download = _require_hf()
    root = Path(vendor_root) / "TripoSG" / "pretrained_weights" / "TripoSG"
    root.mkdir(parents=True, exist_ok=True)
    snapshot_download(repo_id="VAST-AI/TripoSG", local_dir=str(root))
    return root


def install_triposplat(vendor_root: Path) -> Path:
    _, snapshot_download = _require_hf()
    root = Path(vendor_root) / "TripoSplat" / "ckpts"
    root.mkdir(parents=True, exist_ok=True)
    snapshot_download(repo_id="VAST-AI/TripoSplat", local_dir=str(root))
    return root


def install_triposf(vendor_root: Path) -> Path:
    hf_hub_download, _ = _require_hf()
    root = Path(vendor_root) / "TripoSF"
    target = root / "ckpts" / "pretrained_TripoSFVAE_256i1024o.safetensors"
    target.parent.mkdir(parents=True, exist_ok=True)
    cached = Path(
        hf_hub_download(
            repo_id="VAST-AI/TripoSF",
            filename=TRIPOSF_1024_FILE,
        )
    )
    if not target.is_file() or target.stat().st_size != cached.stat().st_size:
        shutil.copy2(cached, target)
    return target


def expected_paths(vendor_root: Path) -> dict[str, list[Path]]:
    root = Path(vendor_root)
    return {
        "triposg": [
            root / "TripoSG" / "pretrained_weights" / "TripoSG" / "model_index.json",
        ],
        "triposplat": [
            root / "TripoSplat" / "ckpts" / "diffusion_models" / "triposplat_fp16.safetensors",
            root / "TripoSplat" / "ckpts" / "vae" / "triposplat_vae_decoder_fp16.safetensors",
            root / "TripoSplat" / "ckpts" / "clip_vision" / "dino_v3_vit_h.safetensors",
            root / "TripoSplat" / "ckpts" / "vae" / "flux2-vae.safetensors",
            root / "TripoSplat" / "ckpts" / "background_removal" / "birefnet.safetensors",
        ],
        "triposf": [
            root / "TripoSF" / "ckpts" / "pretrained_TripoSFVAE_256i1024o.safetensors",
        ],
    }


def _path_valid(path: Path) -> bool:
    if not path.is_file():
        return False
    if path.suffix.lower() == ".json":
        return path.stat().st_size > 16
    return path.stat().st_size > 1024


def status(vendor_root: Path) -> dict[str, dict]:
    report = {}
    for name, paths in expected_paths(vendor_root).items():
        present = [_path_valid(path) for path in paths]
        report[name] = {
            "ok": all(present),
            "paths": [str(p) for p in paths],
            "present": present,
            "sizes": [
                path.stat().st_size if path.is_file() else 0
                for path in paths
            ],
        }
    return report
