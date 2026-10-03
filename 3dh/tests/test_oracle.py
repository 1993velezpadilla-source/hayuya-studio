import numpy as np

from threedh.oracle import occupancy_iou


def cube_points(n=18):
    xs = np.linspace(-0.5, 0.5, n)
    xx, yy, zz = np.meshgrid(xs, xs, xs, indexing="ij")
    return np.stack([xx.ravel(), yy.ravel(), zz.ravel()], axis=1)


def flat_points(n=64):
    xs = np.linspace(-0.5, 0.5, n)
    xx, yy = np.meshgrid(xs, xs, indexing="ij")
    zz = np.zeros_like(xx)
    return np.stack([xx.ravel(), yy.ravel(), zz.ravel()], axis=1)


def test_oracle_occupancy_identical_shape_scores_high():
    points = cube_points()
    assert occupancy_iou(points, points.copy()) > 0.99


def test_oracle_occupancy_rejects_flattened_shape():
    cube = cube_points()
    flat = flat_points()
    assert occupancy_iou(cube, flat) < 0.45
