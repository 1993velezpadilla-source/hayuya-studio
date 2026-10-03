from __future__ import annotations

import json
import shutil
from dataclasses import asdict
from pathlib import Path

from threedh.backends.base import GeometryBackend, RefinerBackend
from threedh.backends.trellis import TrellisBackend
from threedh.backends.triposf import TripoSFRefiner
from threedh.backends.triposg import TripoSGBackend
from threedh.models import Candidate, GenerationRequest, GenerationResult
from threedh.quality import evaluate
from threedh.visual import VisualJudge, apply_visual_score


class ThreeDHEngine:
    """Candidate -> visual judge -> retry -> high-resolution refine -> re-judge."""

    def __init__(
        self,
        vendor_root: Path,
        generators: list[GeometryBackend] | None = None,
        refiner: RefinerBackend | None = None,
        visual_judge: VisualJudge | None = None,
    ) -> None:
        self.vendor_root = Path(vendor_root)
        self.generators = generators or [
            TrellisBackend(self.vendor_root),
            TripoSGBackend(self.vendor_root),
        ]
        self.refiner = refiner or TripoSFRefiner(self.vendor_root)
        self.visual_judge = visual_judge or VisualJudge()

    def _available_generators(self, request: GenerationRequest) -> list[GeometryBackend]:
        expanded: list[GeometryBackend] = []
        for backend in self.generators:
            if (
                isinstance(backend, TripoSGBackend)
                and backend.image_index is None
                and len(request.images) > 1
            ):
                for index in range(len(request.images)):
                    lane = TripoSGBackend(self.vendor_root, image_index=index)
                    if lane.available():
                        expanded.append(lane)
            elif backend.available():
                expanded.append(backend)
        return expanded

    def generate(self, request: GenerationRequest) -> GenerationResult:
        request.validate()
        out = request.output_dir.resolve()
        work = out / "work"
        work.mkdir(parents=True, exist_ok=True)

        candidates: list[Candidate] = []
        failures: list[dict[str, str | int]] = []
        available = self._available_generators(request)
        if not available:
            raise RuntimeError(
                f"No 3DH generators installed under {self.vendor_root}. "
                "Run scripts/bootstrap_upstreams.py first."
            )

        seeds = request.seeds
        if request.mode == "fast":
            seeds = seeds[:1]
            available = available[:1]
        elif request.mode == "balanced":
            seeds = seeds[:2]

        for backend in available:
            for seed in seeds:
                try:
                    candidate = backend.generate(request, seed, work)
                    candidate = evaluate(candidate, request.target_faces)
                    visual = (
                        self.visual_judge.score(candidate, request, work)
                        if self.visual_judge.available()
                        else None
                    )
                    candidates.append(apply_visual_score(candidate, visual))
                except Exception as exc:
                    failures.append({"backend": backend.name, "seed": seed, "error": str(exc)})

        if not candidates:
            raise RuntimeError(f"All 3DH candidate generators failed: {failures}")

        candidates.sort(key=lambda c: c.score, reverse=True)
        selected = candidates[0]

        if request.enable_refine and self.refiner and self.refiner.available():
            for base in candidates[: min(3, len(candidates))]:
                try:
                    refined = self.refiner.refine(base, request, work)
                    refined = evaluate(refined, request.target_faces)
                    visual = (
                        self.visual_judge.score(refined, request, work)
                        if self.visual_judge.available()
                        else None
                    )
                    refined = apply_visual_score(refined, visual)
                    refined.metadata["parent_score"] = base.score
                    candidates.append(refined)
                    if refined.score >= max(55.0, base.score - 6.0):
                        selected = refined
                        break
                except Exception as exc:
                    failures.append({"backend": self.refiner.name, "seed": base.seed, "error": str(exc)})

        final_dir = out / "final"
        final_dir.mkdir(parents=True, exist_ok=True)
        suffix = selected.mesh_path.suffix.lower() or ".glb"
        final_mesh = final_dir / f"3dh-master{suffix}"
        shutil.copy2(selected.mesh_path, final_mesh)

        manifest = out / "3dh-manifest.json"
        manifest.write_text(
            json.dumps(
                {
                    "engine": "3DH",
                    "version": "0.2.0",
                    "policy": "generic input-adaptive pipeline; no photo-specific silhouette/body constants",
                    "selected": self._candidate_dict(selected),
                    "candidates": [self._candidate_dict(c) for c in candidates],
                    "failures": failures,
                    "inputs": [str(p) for p in request.images],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return GenerationResult(
            final_mesh=final_mesh,
            selected=selected,
            candidates=candidates,
            manifest=manifest,
        )

    @staticmethod
    def _candidate_dict(c: Candidate) -> dict:
        return {
            "backend": c.backend,
            "seed": c.seed,
            "mesh_path": str(c.mesh_path),
            "stage": c.stage,
            "score": round(c.score, 3),
            "metrics": asdict(c.metrics),
            "metadata": c.metadata,
            "warnings": c.warnings,
        }
