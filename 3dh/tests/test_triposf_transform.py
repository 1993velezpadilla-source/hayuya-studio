import numpy as np
import trimesh

from threedh.backends.triposf import _restore_source_space, _source_normalization


def test_triposf_inverse_normalization_restores_source_space(tmp_path):
    source = trimesh.creation.box(extents=[2.0, 4.0, 6.0])
    source.apply_translation([10.0, -2.0, 3.0])
    source_path = tmp_path / "source.obj"
    source.export(source_path)

    center, scale = _source_normalization(source_path)

    normalized = source.copy()
    normalized.apply_translation(-np.asarray(center))
    normalized.apply_scale(1.0 / scale)
    reconstructed = tmp_path / "reconstructed.obj"
    normalized.export(reconstructed)

    restored = tmp_path / "restored.obj"
    _restore_source_space(reconstructed, restored, center, scale)
    loaded = trimesh.load(restored, process=False, force="mesh")

    assert np.allclose(loaded.bounds, source.bounds, atol=1e-5)
    assert np.isclose(scale, 6.0)
    assert np.allclose(center, [10.0, -2.0, 3.0], atol=1e-5)
