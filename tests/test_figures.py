import pytest

from vlp import figures
from vlp.lesson import LessonError

D = dict(id="part", slide="read", source="books/a.pdf", page=1, name="a.png", role="poem", purpose="reading", bbox=[0, 1, 20, 40])


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("id", "A"),
        ("slide", "../x"),
        ("source", "../a.pdf"),
        ("source", "/a.pdf"),
        ("source", r"C:\a.pdf"),
        ("name", "../a.png"),
        ("name", "CON.png"),
        ("role", "x"),
        ("purpose", "x"),
        ("figure_layout", "x"),
        ("page", True),
        ("page", 0),
        ("printed_page", 3),
        ("bbox", [1, 2]),
        ("bbox", [1, 2, 1, 4]),
        ("bbox", [0, 1, 2, float("inf")]),
        ("bbox", None),
        ("anchor_from", "hello"),
        ("anchor_to", "x"),
        ("occurrence", 1),
        ("occurrence", 0),
        ("status", "ok"),
        ("verification", {}),
        ("verified", True),
        ("notes", 42),
    ],
)
def test_bad(tmp_path, key, value):
    with pytest.raises(LessonError, match=key):
        figures.save(tmp_path / "d", tmp_path, [{**D, key: value}])


def test_schema(tmp_path):
    p = tmp_path / "d"
    assert figures.load(p, tmp_path) == []
    other = dict(D, id="b", name="b.png", bbox=None, anchor_from="start", anchor_to="stop", occurrence=2)
    figures.save(p, tmp_path, [D, other])
    assert figures.load(p, tmp_path) == [D, other]
    for bad in (dict(other, name="A.png"), dict(other, id="part")):
        with pytest.raises(LessonError, match="duplicate"):
            figures.save(p, tmp_path, [D, bad])
    for bad_data in ({}, {"version": 2}, {"version": 1, "figures": {}}, {"verified": False}):
        with pytest.raises(LessonError):
            figures.validate(bad_data, tmp_path)


def test_link(tmp_path):
    try:
        (tmp_path / "books").symlink_to(tmp_path.parent, target_is_directory=True)
    except OSError:
        pytest.skip("no symlink privilege")
    with pytest.raises(LessonError, match="source"):
        figures.validate_crop(D, tmp_path)
