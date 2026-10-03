from PIL import Image, ImageDraw

from threedh.input_quality import inspect_source


def test_high_resolution_centered_source_scores_well(tmp_path):
    path = tmp_path / "good.png"
    image = Image.new("RGB", (1024, 1024), (245, 245, 245))
    draw = ImageDraw.Draw(image)
    draw.rectangle((260, 170, 760, 900), fill=(80, 120, 170))
    for x in range(280, 740, 20):
        draw.line((x, 200, x, 850), fill=(20, 30, 40), width=2)
    image.save(path)

    report = inspect_source(path)
    assert report["score"] >= 70
    assert report["edge_touch_ratio"] < 0.12


def test_heavily_cropped_low_resolution_source_warns(tmp_path):
    path = tmp_path / "bad.png"
    image = Image.new("RGB", (240, 240), (240, 240, 240))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 239, 200), fill=(70, 70, 70))
    image.save(path)

    report = inspect_source(path)
    assert report["score"] < 70
    assert any("resolution" in warning for warning in report["warnings"])
