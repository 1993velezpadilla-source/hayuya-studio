from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image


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


def _sharpness_score(rgb: np.ndarray) -> float:
    gray = (
        0.2126 * rgb[..., 0]
        + 0.7152 * rgb[..., 1]
        + 0.0722 * rgb[..., 2]
    ).astype(np.float32)
    gx = np.abs(np.diff(gray, axis=1))
    gy = np.abs(np.diff(gray, axis=0))
    edge_energy = 0.5 * (
        float(np.percentile(gx, 90)) + float(np.percentile(gy, 90))
    )
    return float(np.clip(edge_energy / 24.0, 0.0, 1.0))


def inspect_source(path: Path) -> dict:
    image = Image.open(path).convert("RGBA")
    rgba = np.asarray(image)
    rgb = rgba[..., :3].astype(np.float32)
    mask = _foreground_mask(image)
    h, w = mask.shape
    megapixels = (w * h) / 1_000_000.0
    occupancy = float(mask.mean())

    edge_band = max(1, round(min(w, h) * 0.012))
    edge_pixels = np.concatenate(
        [
            mask[:edge_band].ravel(),
            mask[-edge_band:].ravel(),
            mask[:, :edge_band].ravel(),
            mask[:, -edge_band:].ravel(),
        ]
    )
    edge_touch = float(edge_pixels.mean())

    foreground_rgb = rgb[mask] if np.any(mask) else rgb.reshape(-1, 3)
    luminance = (
        0.2126 * foreground_rgb[:, 0]
        + 0.7152 * foreground_rgb[:, 1]
        + 0.0722 * foreground_rgb[:, 2]
    )
    shadow_clip = float(np.mean(luminance < 5.0))
    highlight_clip = float(np.mean(luminance > 250.0))
    sharpness = _sharpness_score(rgb)

    score = 100.0
    warnings: list[str] = []

    if min(w, h) < 384:
        score -= 20.0
        warnings.append("low source resolution")
    elif min(w, h) < 720:
        score -= 8.0
        warnings.append("moderate source resolution")

    if occupancy < 0.08:
        score -= 25.0
        warnings.append("subject occupies very little of the image")
    elif occupancy < 0.18:
        score -= 10.0
        warnings.append("subject is small in frame")
    elif occupancy > 0.92:
        score -= 8.0
        warnings.append("foreground segmentation fills nearly the whole image")

    if edge_touch > 0.35:
        score -= 25.0
        warnings.append("subject appears heavily cropped at image edges")
    elif edge_touch > 0.12:
        score -= 10.0
        warnings.append("subject touches image edges")

    if sharpness < 0.10:
        score -= 20.0
        warnings.append("source appears very soft or blurred")
    elif sharpness < 0.20:
        score -= 8.0
        warnings.append("source may be soft")

    if shadow_clip > 0.30:
        score -= 10.0
        warnings.append("foreground has heavy shadow clipping")
    if highlight_clip > 0.30:
        score -= 10.0
        warnings.append("foreground has heavy highlight clipping")

    return {
        "path": str(path),
        "width": w,
        "height": h,
        "megapixels": round(megapixels, 3),
        "foreground_occupancy": round(occupancy, 5),
        "edge_touch_ratio": round(edge_touch, 5),
        "sharpness": round(sharpness, 5),
        "shadow_clip_ratio": round(shadow_clip, 5),
        "highlight_clip_ratio": round(highlight_clip, 5),
        "score": round(max(0.0, score), 3),
        "warnings": warnings,
    }


def inspect_sources(paths: list[Path]) -> list[dict]:
    return [inspect_source(Path(path)) for path in paths]
