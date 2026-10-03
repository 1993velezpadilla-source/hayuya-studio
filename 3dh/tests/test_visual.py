from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from threedh.visual import (
    histogram_similarity,
    render_geometry_stability,
    silhouette_iou,
)


def make_shape(kind: str, color=(180, 80, 40, 255)):
    im = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if kind == "rect":
        d.rectangle((50, 35, 150, 165), fill=color)
    else:
        d.ellipse((50, 35, 150, 165), fill=color)
    return im


def test_silhouette_normalizes_translation_and_scale():
    a = make_shape("rect")
    b = Image.new("RGBA", (320, 180), (0, 0, 0, 0))
    ImageDraw.Draw(b).rectangle((190, 20, 290, 150), fill=(180, 80, 40, 255))
    assert silhouette_iou(a, b) > 0.95


def test_silhouette_distinguishes_shape():
    assert silhouette_iou(make_shape("rect"), make_shape("ellipse")) < 0.9


def test_histogram_similarity_rewards_matching_foreground_color():
    a = make_shape("rect", (180, 80, 40, 255))
    b = make_shape("rect", (180, 80, 40, 255))
    c = make_shape("rect", (20, 180, 200, 255))
    assert histogram_similarity(a, b) > histogram_similarity(a, c)


def _save_analysis_pair(root: Path, index: int, noisy: bool):
    size = 96
    rgba_n = np.zeros((size, size, 4), dtype=np.uint8)
    rgba_d = np.zeros((size, size, 4), dtype=np.uint8)
    sl = np.s_[16:80, 20:76]
    rgba_n[sl][..., 3] = 255
    rgba_d[sl][..., 3] = 255

    if noisy:
        yy, xx = np.indices((64, 56))
        checker = ((xx + yy) % 2) * 255
        rgba_n[sl][..., 0] = checker
        rgba_n[sl][..., 1] = 255 - checker
        rgba_n[sl][..., 2] = checker
        rgba_d[sl][..., :3] = checker[..., None]
    else:
        rgba_n[sl][..., :3] = np.array([128, 128, 255], dtype=np.uint8)
        grad = np.linspace(180, 120, 56, dtype=np.uint8)[None, :]
        rgba_d[sl][..., :3] = np.repeat(grad, 64, axis=0)[..., None]

    Image.fromarray(rgba_n, "RGBA").save(root / f"normal-{index:03d}.png")
    Image.fromarray(rgba_d, "RGBA").save(root / f"depth-{index:03d}.png")


def test_geometry_stability_prefers_coherent_depth_and_normals(tmp_path):
    stable = tmp_path / "stable"
    noisy = tmp_path / "noisy"
    stable.mkdir()
    noisy.mkdir()
    for i in range(4):
        _save_analysis_pair(stable, i, noisy=False)
        _save_analysis_pair(noisy, i, noisy=True)

    stable_result = render_geometry_stability(stable)
    noisy_result = render_geometry_stability(noisy)

    assert stable_result is not None
    assert noisy_result is not None
    assert stable_result[0] > 85
    assert stable_result[0] > noisy_result[0] + 30


def test_visual_judge_camera_plan_scales_with_quality_mode():
    from threedh.visual import VisualJudge

    q_az, q_el = VisualJudge.camera_plan("quality")
    b_az, b_el = VisualJudge.camera_plan("balanced")
    f_az, f_el = VisualJudge.camera_plan("fast")
    assert q_az * len(q_el) == 48
    assert b_az * len(b_el) == 24
    assert f_az * len(f_el) == 12
    assert min(q_el) < 0 < max(q_el)
