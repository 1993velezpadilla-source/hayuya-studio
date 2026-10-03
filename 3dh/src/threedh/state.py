from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from threedh.models import Candidate, GenerationRequest, MeshMetrics

PIPELINE_STATE_VERSION = "3dh-0.5.0"


def _sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


class CandidateStore:
    """Crash-safe candidate checkpoints keyed by exact inputs + engine parameters."""

    def __init__(self, root: Path, request: GenerationRequest):
        self.root = Path(root) / "state"
        self.root.mkdir(parents=True, exist_ok=True)
        self.request_fingerprint = self._request_fingerprint(request)

    @staticmethod
    def _request_fingerprint(request: GenerationRequest) -> str:
        h = hashlib.sha256()
        h.update(PIPELINE_STATE_VERSION.encode("ascii"))
        for image in request.images:
            path = Path(image).resolve()
            h.update(str(path.name).encode("utf-8"))
            h.update(_sha256_file(path).encode("ascii"))
        payload = {
            "target_faces": request.target_faces,
            "texture_size": request.texture_size,
            "refine_resolution": request.refine_resolution,
            "enable_gaussian_oracle": request.enable_gaussian_oracle,
        }
        h.update(json.dumps(payload, sort_keys=True).encode("utf-8"))
        return h.hexdigest()

    def key(self, stage: str, backend: str, seed: int, extra: str = "") -> str:
        raw = f"{self.request_fingerprint}|{stage}|{backend}|{seed}|{extra}"
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
        safe_backend = "".join(c if c.isalnum() or c in "-_" else "-" for c in backend)
        return f"{stage}-{safe_backend}-s{seed}-{digest}"

    def save(self, key: str, candidate: Candidate) -> Path:
        path = self.root / f"{key}.json"
        tmp = path.with_suffix(".json.tmp")
        payload = {
            "schema": 1,
            "request_fingerprint": self.request_fingerprint,
            "candidate": {
                "backend": candidate.backend,
                "seed": candidate.seed,
                "mesh_path": str(candidate.mesh_path.resolve()),
                "metrics": asdict(candidate.metrics),
                "score": candidate.score,
                "stage": candidate.stage,
                "metadata": candidate.metadata,
                "warnings": candidate.warnings,
            },
        }
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(path)
        return path

    def load(self, key: str) -> Candidate | None:
        path = self.root / f"{key}.json"
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if payload.get("request_fingerprint") != self.request_fingerprint:
                return None
            data = payload["candidate"]
            mesh_path = Path(data["mesh_path"])
            if not mesh_path.is_file():
                return None
            return Candidate(
                backend=data["backend"],
                seed=int(data["seed"]),
                mesh_path=mesh_path,
                metrics=MeshMetrics(**data.get("metrics", {})),
                score=float(data.get("score", 0.0)),
                stage=data.get("stage", "base"),
                metadata=dict(data.get("metadata", {})),
                warnings=list(data.get("warnings", [])),
            )
        except Exception:
            return None

    @staticmethod
    def mesh_fingerprint(candidate: Candidate) -> str:
        return _sha256_file(candidate.mesh_path)
