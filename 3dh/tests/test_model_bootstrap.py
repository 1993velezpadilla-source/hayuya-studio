from threedh.model_bootstrap import expected_paths, status


def test_expected_model_paths_are_inside_vendor_root(tmp_path):
    paths = expected_paths(tmp_path)
    assert set(paths) == {"triposg", "triposplat", "triposf"}
    for family in paths.values():
        for path in family:
            assert str(path).startswith(str(tmp_path))


def test_model_status_fails_closed_when_weights_missing(tmp_path):
    report = status(tmp_path)
    assert not report["triposg"]["ok"]
    assert not report["triposplat"]["ok"]
    assert not report["triposf"]["ok"]
