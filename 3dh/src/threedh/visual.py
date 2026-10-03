from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from threedh.matching import assign_source_groups, multiview_consistency
from threedh.models import Candidate, GenerationRequest


def _tight_binary(mask: np.ndarray, size: int = 224) -> np.ndarray:
    mask = np.asarray(mask, dtype=bool)
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return np.zeros((size, size), dtype=bool)
    crop = mask[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    h, w = crop.shape
    scale = min((size - 16) / max(w, 1), (size - 16) / max(h, 1))
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    resized = Image.fromarray((crop * 255).astype(np.uint8)).resize(
        (nw, nh), Image.Resampling.NEAREST
    )
    canvas = np.zeros((size, size), dtype=bool)
    x0, y0 = (size - nw) // 2, (size - nh) // 2
    canvas[y0 : y0 + nh, x0 : x0 + nw] = np.asarray(resized) > 127
    return canvas


def _foreground_mask(image: Image.Image) -> np.ndarray:
    rgba = np.asarray(image.convert("RGBA"))
    alpha = rgba[..., 3]
    if alpha.min() < 250 and alpha.max() > 5:
        return alpha > 24

    rgb = rgba[..., :3].astype(np.int16)
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]], axis=0)
    bg = np.median(border, axis=0)
    distance = np.linalg.norm(rgb - bg, axis=2)
    border_distance = np.linalg.norm(border - bg, axis=1)
    threshold = max(18.0, float(np.percentile(border_distance, 95)) * 2.5)
    mask = distance > threshold
    if mask.mean() < 0.01 or mask.mean() > 0.98:
        return np.ones(mask.shape, dtype=bool)
    return mask


def silhouette_iou(a: Image.Image, b: Image.Image) -> float:
    ma = _tight_binary(_foreground_mask(a))
    mb = _tight_binary(_foreground_mask(b))
    union = np.logical_or(ma, mb).sum()
    if union == 0:
        return 0.0
    return float(np.logical_and(ma, mb).sum() / union)


def _foreground_hist(image: Image.Image, bins: int = 16) -> np.ndarray:
    rgb = np.asarray(image.convert("RGB"))
    mask = _foreground_mask(image)
    pixels = rgb[mask]
    if len(pixels) < 32:
        return np.zeros(bins * 3, dtype=np.float32)
    hist = []
    for channel in range(3):
        h, _ = np.histogram(
            pixels[:, channel], bins=bins, range=(0, 256), density=False
        )
        h = h.astype(np.float32)
        h /= max(float(h.sum()), 1.0)
        hist.append(h)
    return np.concatenate(hist)


def histogram_similarity(a: Image.Image, b: Image.Image) -> float:
    ha, hb = _foreground_hist(a), _foreground_hist(b)
    denom = float(np.linalg.norm(ha) * np.linalg.norm(hb))
    if denom <= 1e-12:
        return 0.0
    return float(np.clip(np.dot(ha, hb) / denom, 0.0, 1.0))


def _rgba_data(path: Path) -> tuple[np.ndarray, np.ndarray]:
    rgba = np.asarray(Image.open(path).convert("RGBA"), dtype=np.float32) / 255.0
    return rgba[..., :3], rgba[..., 3] > 0.08


def _adjacent_jump_fraction(
    values: np.ndarray,
    mask: np.ndarray,
    threshold: float,
) -> float:
    fractions = []
    for axis in (0, 1):
        if axis == 0:
            a, b = values[:-1], values[1:]
            valid = mask[:-1] & mask[1:]
        else:
            a, b = values[:, :-1], values[:, 1:]
            valid = mask[:, :-1] & mask[:, 1:]
        if not np.any(valid):
            continue
        delta = np.linalg.norm(a - b, axis=-1) if values.ndim == 3 else np.abs(a - b)
        fractions.append(float(np.mean(delta[valid] > threshold)))
    return float(np.mean(fractions)) if fractions else 1.0


def render_geometry_stability(render_dir: Path) -> tuple[float, dict] | None:
    normals = sorted(render_dir.glob("normal-*.png"))
    depths = sorted(render_dir.glob("depth-*.png"))
    if not normals or len(normals) != len(depths):
        return None

    occupancies = []
    normal_jumps = []
    depth_jumps = []
    for normal_path, depth_path in zip(normals, depths):
        normal_rgb, normal_mask = _rgba_data(normal_path)
        depth_rgb, depth_mask = _rgba_data(depth_path)
        mask = normal_mask & depth_mask
        occupancies.append(float(mask.mean()))

        normal_jumps.append(
            _adjacent_jump_fraction(normal_rgb, mask, threshold=0.58)
        )
        depth_scalar = depth_rgb.mean(axis=2)
        depth_jumps.append(
            _adjacent_jump_fraction(depth_scalar, mask, threshold=0.30)
        )

    occupancy = np.asarray(occupancies, dtype=np.float32)
    median_occ = float(np.median(occupancy))
    floor_occ = float(np.min(occupancy))
    coverage_ratio = floor_occ / max(median_occ, 1e-6)
    coverage_score = float(np.clip(coverage_ratio / 0.18, 0.0, 1.0))

    normal_jump = float(np.mean(normal_jumps))
    depth_jump = float(np.mean(depth_jumps))
    normal_score = float(np.clip(1.0 - normal_jump / 0.16, 0.0, 1.0))
    depth_score = float(np.clip(1.0 - depth_jump / 0.13, 0.0, 1.0))

    score = 100.0 * (
        0.30 * coverage_score
        + 0.38 * normal_score
        + 0.32 * depth_score
    )
    metrics = {
        "views": len(normals),
        "occupancy_median": round(median_occ, 5),
        "occupancy_floor": round(floor_occ, 5),
        "coverage_ratio": round(coverage_ratio, 5),
        "severe_normal_jump_fraction": round(normal_jump, 5),
        "severe_depth_jump_fraction": round(depth_jump, 5),
        "score": round(score, 3),
    }
    return score, metrics


class VisualJudge:
    """Generic render-to-reference + rendered geometry stability judge."""

    def __init__(self, blender: str | None = None, render_size: int = 384):
        self.blender = blender or shutil.which("blender")
        self.render_size = render_size

    @staticmethod
    def camera_plan(mode: str) -> tuple[int, tuple[float, ...]]:
        if mode == "quality":
            return 16, (-30.0, 0.0, 30.0)
        if mode == "balanced":
            return 12, (-20.0, 20.0)
        return 12, (0.0,)

    def available(self) -> bool:
        return bool(self.blender)

    def score(
        self,
        candidate: Candidate,
        request: GenerationRequest,
        work_dir: Path,
    ) -> float | None:
        if not self.available():
            return None
        azimuth_views, elevations = self.camera_plan(request.mode)
        lattice_tag = (
            f"a{azimuth_views}-e"
            + "_".join(str(int(value)) for value in elevations)
            + f"-r{self.render_size}"
        )
        render_dir = (
            work_dir
            / "renders"
            / (
                f"{candidate.backend.replace('+', '-')}-s{candidate.seed}-"
                f"{candidate.stage}-{lattice_tag}"
            )
        )
        render_dir.mkdir(parents=True, exist_ok=True)
        for pattern in ("view-*.png", "normal-*.png", "depth-*.png"):
            for stale in render_dir.glob(pattern):
                stale.unlink(missing_ok=True)
        (render_dir / "views.json").unlink(missing_ok=True)
        runner = Path(__file__).resolve().parent / "runners" / "blender_turntable.py"
        cmd = [
            str(self.blender),
            "--background",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            str(runner),
            "--",
            "--mesh",
            str(candidate.mesh_path.resolve()),
            "--out",
            str(render_dir.resolve()),
            "--azimuth-views",
            str(azimuth_views),
            "--elevations",
            ",".join(str(value) for value in elevations),
            "--size",
            str(self.render_size),
            "--analysis-passes",
        ]
        proc = subprocess.run(
            cmd,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
            timeout=30 * 60,
        )
        if proc.returncode != 0:
            candidate.warnings.append("visual judge render failed")
            candidate.metadata["visual_render_log_tail"] = proc.stdout[-1600:]
            return None

        candidate.metadata["render_dir"] = str(render_dir)
        renders = [
            Image.open(p).convert("RGBA")
            for p in sorted(render_dir.glob("view-*.png"))
        ]
        if not renders:
            return None

        view_metadata = None
        views_json = render_dir / "views.json"
        if views_json.is_file():
            try:
                import json

                view_payload = json.loads(views_json.read_text(encoding="utf-8"))
                view_metadata = list(view_payload.get("views") or [])
                if len(view_metadata) != len(renders):
                    candidate.warnings.append(
                        "render camera metadata count does not match rendered image count"
                    )
                    view_metadata = None
                else:
                    candidate.metadata["camera_lattice"] = {
                        "azimuth_views": view_payload.get("azimuth_views"),
                        "elevations_deg": view_payload.get("elevations_deg"),
                        "total_views": view_payload.get("total_views"),
                    }
            except Exception as exc:
                candidate.warnings.append(f"camera metadata read failed: {exc}")

        geometry = render_geometry_stability(render_dir)
        if geometry is not None:
            geometry_score, geometry_metrics = geometry
            candidate.metadata["render_geometry_score"] = round(geometry_score, 3)
            candidate.metadata["render_geometry_metrics"] = geometry_metrics
            if geometry_score < 45.0:
                candidate.warnings.append("low rendered depth/normal geometry stability")

        refs = [Image.open(p).convert("RGBA") for p in request.images]
        ref_count = len(refs)
        render_count = len(renders)
        if ref_count > render_count:
            candidate.warnings.append(
                "more source images than rendered judge views; multi-view assignment unavailable"
            )
            return None

        score_matrix = np.zeros((ref_count, render_count), dtype=np.float32)
        sil_matrix = np.zeros_like(score_matrix)
        color_matrix = np.zeros_like(score_matrix)

        for ri, ref in enumerate(refs):
            for vi, rendered in enumerate(renders):
                sil = silhouette_iou(ref, rendered)
                color = histogram_similarity(ref, rendered)
                combined = 0.78 * sil + 0.22 * color
                sil_matrix[ri, vi] = sil
                color_matrix[ri, vi] = color
                score_matrix[ri, vi] = combined

        source_pair_similarity = np.eye(ref_count, dtype=np.float32)
        for i in range(ref_count):
            for j in range(i + 1, ref_count):
                sil = silhouette_iou(refs[i], refs[j])
                color = histogram_similarity(refs[i], refs[j])
                similarity = 0.78 * sil + 0.22 * color
                source_pair_similarity[i, j] = similarity
                source_pair_similarity[j, i] = similarity

        assigned_views, source_groups = assign_source_groups(
            score_matrix,
            source_pair_similarity,
        )
        per_ref: list[dict[str, float | int]] = []
        for ri, view in enumerate(assigned_views):
            item = {
                "combined": float(score_matrix[ri, view]),
                "silhouette": float(sil_matrix[ri, view]),
                "color": float(color_matrix[ri, view]),
                "view": int(view),
            }
            if view_metadata is not None:
                camera = view_metadata[int(view)]
                item["azimuth_degrees"] = float(camera["azimuth_deg"])
                item["elevation_degrees"] = float(camera["elevation_deg"])
                item["angle_degrees"] = float(camera["azimuth_deg"])
            else:
                item["angle_degrees"] = round(
                    360.0 * float(view) / render_count, 3
                )
            per_ref.append(item)

        multiview_score, multiview_metrics = multiview_consistency(
            source_pair_similarity,
            assigned_views,
            render_count,
            view_metadata=view_metadata,
        )

        values = np.array(
            [float(x["combined"]) for x in per_ref], dtype=np.float32
        )
        mean = float(values.mean())
        floor = float(values.min())
        image_match_score = 100.0 * (0.75 * mean + 0.25 * floor)
        visual = (
            image_match_score
            if ref_count <= 1
            else 0.82 * image_match_score + 0.18 * multiview_score
        )

        candidate.metadata["visual_score"] = round(visual, 3)
        candidate.metadata["visual_image_match_score"] = round(image_match_score, 3)
        candidate.metadata["visual_source_count"] = ref_count
        candidate.metadata["visual_matches"] = per_ref
        candidate.metadata["source_duplicate_groups"] = source_groups
        candidate.metadata["unique_source_observations"] = len(source_groups)
        candidate.metadata["multiview_consistency_score"] = round(
            multiview_score, 3
        )
        candidate.metadata["multiview_consistency_metrics"] = multiview_metrics

        if visual < 38.0:
            candidate.warnings.append("low render-to-reference similarity")
        if ref_count > 1 and multiview_score < 45.0:
            candidate.warnings.append(
                "multi-view source images collapse onto implausibly similar render angles"
            )
        return visual


def apply_visual_score(candidate: Candidate, visual_score: float | None) -> Candidate:
    geometry_score = candidate.metadata.get("render_geometry_score")
    mesh_score = candidate.score
    candidate.metadata["mesh_score"] = round(mesh_score, 3)

    if visual_score is not None and geometry_score is not None:
        candidate.score = (
            0.50 * mesh_score
            + 0.36 * float(visual_score)
            + 0.14 * float(geometry_score)
        )
    elif visual_score is not None:
        candidate.score = 0.62 * mesh_score + 0.38 * float(visual_score)
    elif geometry_score is not None:
        candidate.score = 0.82 * mesh_score + 0.18 * float(geometry_score)
    return candidate
