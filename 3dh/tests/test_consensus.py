import numpy as np

from threedh.consensus import backend_family, signature_iou


def test_backend_family_keeps_triposg_views_together():
    assert backend_family("triposg-v2") == "triposg"
    assert backend_family("triposg-v2+triposf") == "triposg"
    assert backend_family("trellis+triposf") == "trellis"


def test_signature_iou_identical_and_disjoint():
    a = np.zeros((4, 4, 4), dtype=bool)
    b = np.zeros_like(a)
    a[0, 0, 0] = True
    b[0, 0, 0] = True
    assert signature_iou(a, b) == 1.0

    b[:] = False
    b[3, 3, 3] = True
    assert signature_iou(a, b) == 0.0
