import pytest

from vlp.figures import figures
from vlp.lessons.lesson import LessonError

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


def test_planner(project, monkeypatch):
    from types import SimpleNamespace

    from vlp.pipeline import Pipeline
    from vlp.util import atomic_write_json, sha256_file, sha256_json

    series = project.series("example")
    lesson = series.lesson_path("ex01")
    pipe = Pipeline(series)
    result = {"markdown": "old format"}
    monkeypatch.setattr("vlp.pipeline.get_provider", lambda *_: SimpleNamespace(generate=lambda *_: result))

    def plan():
        pipe.script("ex01", provider="openai", plan_only=True, offline=True)
        return figures.load(lesson.with_suffix(".figures.json"), series.sources_root)

    assert plan() == []
    result.update(markdown="[Slide 1] id=read", figures=[D])
    assert plan() == [D]
    root = series.sources_root
    assert figures.status(lesson, root, D) == "pending"
    pdf = root / D["source"]
    png = lesson.with_suffix(".assets") / D["name"]
    for f in (pdf, png):
        f.parent.mkdir(exist_ok=True, parents=True)
        f.write_bytes(b"test")
    params = dict(dpi=300, padding=12, no_trim=False, ocr_lang=None)
    atomic_write_json(
        png.with_suffix(".provenance.json"),
        dict(
            **params,
            schema_version=1,
            crop_params_hash=figures.crop_hash(D, params),
            directive_id="part",
            directive_hash=sha256_json(D),
            png_sha256=sha256_file(png),
            source_sha256=sha256_file(pdf),
        ),
    )
    assert figures.status(lesson, root, plan()[0]) == "cropped"
    result["figures"] = [dict(D, page=2)]
    assert figures.status(lesson, root, plan()[0]) == "stale"
    for key in ("status", "verified", "verification"):
        result["figures"] = [dict(D, **{key: True})]
        with pytest.raises(LessonError, match=key):
            plan()
    assert png.read_bytes() == b"test"
