from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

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
    resized = Image.fromarray((crop * 255).astype(np.uint8)).resize((nw, nh), Image.Resampling.NEAREST)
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
        h, _ = np.histogram(pixels[:, channel], bins=bins, range=(0, 256), density=False)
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


class VisualJudge:
    """Generic render-to-reference judge with no human/object-class assumptions."""

    def __init__(self, blender: str | None = None, views: int = 24, render_size: int = 384):
        self.blender = blender or shutil.which("blender")
        self.views = views
        self.render_size = render_size

    def available(self) -> bool:
        return bool(self.blender)

    def score(self, candidate: Candidate, request: GenerationRequest, work_dir: Path) -> float | None:
        if not self.available():
            return None
        render_dir = work_dir / "renders" / f"{candidate.backend.replace('+', '-')}-s{candidate.seed}-{candidate.stage}"
        render_dir.mkdir(parents=True, exist_ok=True)
        runner = Path(__file__).resolve().parent / "runners" / "blender_turntable.py"
        cmd = [
            str(self.blender),
            "--background",
            "--factory-startup",
            "--python",
            str(runner),
            "--",
            "--mesh",
            str(candidate.mesh_path.resolve()),
            "--out",
            str(render_dir.resolve()),
            "--views",
            str(self.views),
            "--size",
            str(self.render_size),
        ]
        proc = subprocess.run(
            cmd,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
            timeout=20 * 60,
        )
        if proc.returncode != 0:
            candidate.warnings.append("visual judge render failed")
            candidate.metadata["visual_render_log_tail"] = proc.stdout[-1600:]
            return None

        renders = [Image.open(p).convert("RGBA") for p in sorted(render_dir.glob("view-*.png"))]
        if not renders:
            return None
        refs = [Image.open(p).convert("RGBA") for p in request.images]
        per_ref: list[dict[str, float | int]] = []
        for ref in refs:
            best = (-1.0, 0.0, 0.0, 0)
            for index, rendered in enumerate(renders):
                sil = silhouette_iou(ref, rendered)
                color = histogram_similarity(ref, rendered)
                combined = 0.78 * sil + 0.22 * color
                if combined > best[0]:
                    best = (combined, sil, color, index)
            per_ref.append({"combined": best[0], "silhouette": best[1], "color": best[2], "view": best[3]})

        values = np.array([float(x["combined"]) for x in per_ref], dtype=np.float32)
        mean = float(values.mean())
        floor = float(values.min())
        visual = 100.0 * (0.75 * mean + 0.25 * floor)
        candidate.metadata["visual_score"] = round(visual, 3)
        candidate.metadata["visual_matches"] = per_ref
        if visual < 38.0:
            candidate.warnings.append("low render-to-reference similarity")
        return visual


def apply_visual_score(candidate: Candidate, visual_score: float | None) -> Candidate:
    if visual_score is None:
        return candidate
    mesh_score = candidate.score
    candidate.metadata["mesh_score"] = round(mesh_score, 3)
    candidate.score = 0.62 * mesh_score + 0.38 * visual_score
    return candidate
