from PIL import Image, ImageDraw

from threedh.visual import histogram_similarity, silhouette_iou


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
