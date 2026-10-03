from __future__ import annotations

import json
import shutil
from dataclasses import asdict
from pathlib import Path

from threedh.appearance import (
    BlenderAppearanceTransfer,
    appearance_regression_reason,
    has_surface_appearance,
)
from threedh.backends.base import GeometryBackend, RefinerBackend
from threedh.backends.trellis import TrellisBackend
from threedh.backends.triposf import TripoSFRefiner
from threedh.backends.triposg import TripoSGBackend
from threedh.input_quality import inspect_sources
from threedh.consensus import annotate_cross_engine_consensus
from threedh.models import Candidate, GenerationRequest, GenerationResult
from threedh.oracle import TripoSplatOracle, apply_oracle_score
from threedh.quality import evaluate
from threedh.report import write_diagnostic_report
from threedh.state import CandidateStore
from threedh.visual import VisualJudge, apply_visual_score


class ThreeDHEngine:
    """Hypotheses -> visual/3D judges -> refine -> PBR preserve -> master."""

    def __init__(
        self,
        vendor_root: Path,
        generators: list[GeometryBackend] | None = None,
        refiner: RefinerBackend | None = None,
        visual_judge: VisualJudge | None = None,
        appearance_transfer: BlenderAppearanceTransfer | None = None,
        gaussian_oracle: TripoSplatOracle | None = None,
    ) -> None:
        self.vendor_root = Path(vendor_root)
        self.generators = (
            generators
            if generators is not None
            else [TrellisBackend(self.vendor_root), TripoSGBackend(self.vendor_root)]
        )
        self.refiner = refiner if refiner is not None else TripoSFRefiner(self.vendor_root)
        self.visual_judge = visual_judge if visual_judge is not None else VisualJudge()
        self.appearance_transfer = (
            appearance_transfer
            if appearance_transfer is not None
            else BlenderAppearanceTransfer()
        )
        self.gaussian_oracle = (
            gaussian_oracle
            if gaussian_oracle is not None
            else TripoSplatOracle(self.vendor_root)
        )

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

    def _judge(
        self,
        candidate: Candidate,
        request: GenerationRequest,
        work: Path,
        oracle_paths: list[Path] | None = None,
    ) -> Candidate:
        candidate = evaluate(candidate, request.target_faces)
        visual = (
            self.visual_judge.score(candidate, request, work)
            if self.visual_judge.available()
            else None
        )
        candidate = apply_visual_score(candidate, visual)
        if oracle_paths:
            try:
                oracle_score = self.gaussian_oracle.score(candidate, oracle_paths)
                candidate = apply_oracle_score(candidate, oracle_score)
            except Exception as exc:
                candidate.warnings.append(f"gaussian oracle scoring failed: {exc}")
        return candidate

    @staticmethod
    def _mark_resumed(candidate: Candidate) -> Candidate:
        candidate.metadata = {**candidate.metadata, "resumed_from_checkpoint": True}
        return candidate

    def _prepare_oracle(
        self,
        request: GenerationRequest,
        work: Path,
        failures: list[dict[str, str | int]],
    ) -> list[Path]:
        if (
            not request.enable_gaussian_oracle
            or request.mode == "fast"
            or not self.gaussian_oracle.available()
        ):
            return []

        max_views = 1 if request.mode == "balanced" else None
        try:
            return self.gaussian_oracle.generate(
                request,
                work,
                max_views=max_views,
                num_gaussians=131072,
                seed=19,
            )
        except Exception as exc:
            failures.append(
                {
                    "backend": "triposplat-oracle",
                    "seed": 19,
                    "error": str(exc),
                }
            )
            return []

    def generate(self, request: GenerationRequest) -> GenerationResult:
        request.validate()
        source_quality = inspect_sources(request.images)
        out = request.output_dir.resolve()
        work = out / "work"
        work.mkdir(parents=True, exist_ok=True)
        store = CandidateStore(work, request)

        candidates: list[Candidate] = []
        failures: list[dict[str, str | int]] = []
        oracle_paths = self._prepare_oracle(request, work, failures)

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
                key = store.key("base", backend.name, seed)
                cached = store.load(key) if request.resume else None
                if cached is not None:
                    candidates.append(self._mark_resumed(cached))
                    continue
                try:
                    candidate = self._judge(
                        backend.generate(request, seed, work),
                        request,
                        work,
                        oracle_paths,
                    )
                    candidate.metadata["source_quality"] = source_quality
                    store.save(key, candidate)
                    candidates.append(candidate)
                except Exception as exc:
                    failures.append(
                        {"backend": backend.name, "seed": seed, "error": str(exc)}
                    )

        if not candidates:
            raise RuntimeError(f"All 3DH candidate generators failed: {failures}")

        annotate_cross_engine_consensus(candidates)
        candidates.sort(key=lambda c: c.score, reverse=True)
        selected = candidates[0]

        if request.enable_refine and self.refiner and self.refiner.available():
            for base in candidates[: min(3, len(candidates))]:
                base_fp = store.mesh_fingerprint(base)[:20]
                extra = f"{base.backend}|{base_fp}"
                final_key = store.key(
                    "refined-final", self.refiner.name, base.seed, extra
                )
                cached_final = store.load(final_key) if request.resume else None

                if cached_final is not None:
                    refined = self._mark_resumed(cached_final)
                    candidates.append(refined)
                    if not refined.metadata.get("selection_blocked_reason") and (
                        refined.score >= max(55.0, base.score - 6.0)
                    ):
                        selected = refined
                        break
                    continue

                try:
                    raw_key = store.key(
                        "refined-raw", self.refiner.name, base.seed, extra
                    )
                    refined = store.load(raw_key) if request.resume else None
                    if refined is None:
                        refined = self.refiner.refine(base, request, work)
                        refined = evaluate(refined, request.target_faces)
                        store.save(raw_key, refined)
                    else:
                        refined = self._mark_resumed(refined)

                    if has_surface_appearance(base):
                        if self.appearance_transfer.available():
                            try:
                                refined = self.appearance_transfer.transfer(
                                    base, refined, request, work
                                )
                                refined = evaluate(refined, request.target_faces)
                            except Exception as exc:
                                failures.append(
                                    {
                                        "backend": "appearance-transfer",
                                        "seed": base.seed,
                                        "error": str(exc),
                                    }
                                )

                        regression = appearance_regression_reason(base, refined)
                        if regression is not None:
                            refined.metadata["selection_blocked_reason"] = regression
                            refined.warnings.append(
                                "refinement kept for inspection but blocked from final "
                                f"selection because parent appearance/PBR regressed: {regression}"
                            )

                    refined = self._judge(
                        refined,
                        request,
                        work,
                        oracle_paths,
                    )
                    refined.metadata["parent_score"] = base.score
                    refined.metadata["source_quality"] = source_quality
                    store.save(final_key, refined)
                    candidates.append(refined)

                    if refined.metadata.get("selection_blocked_reason"):
                        continue
                    if refined.score >= max(55.0, base.score - 6.0):
                        selected = refined
                        break
                except Exception as exc:
                    failures.append(
                        {
                            "backend": self.refiner.name,
                            "seed": base.seed,
                            "error": str(exc),
                        }
                    )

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
                    "version": "0.6.0",
                    "policy": (
                        "generic input-adaptive pipeline; full-resolution master; "
                        "content-addressed resume; independent Gaussian oracle; "
                        "no photo-specific silhouette/body constants"
                    ),
                    "resume_enabled": request.resume,
                    "gaussian_oracle_enabled": request.enable_gaussian_oracle,
                    "gaussian_oracle_assets": [str(p) for p in oracle_paths],
                    "selected": self._candidate_dict(selected),
                    "candidates": [self._candidate_dict(c) for c in candidates],
                    "failures": failures,
                    "inputs": [str(p) for p in request.images],
                    "source_quality": source_quality,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        write_diagnostic_report(
            out,
            selected,
            candidates,
            failures,
            source_quality=source_quality,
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
