import pytest

from vlp.delivery import publish
from vlp.lessons.lesson import Lesson, LessonError
from vlp.manifest import EpisodeState
from vlp.pipeline import Pipeline
from vlp.util import atomic_write_json, read_json


@pytest.fixture
def cited(visual):
    v = visual
    assert v.run("crop", "--all") == 0
    side = v.png.with_suffix(".provenance.json")
    info = read_json(side)
    slides = []
    for page, printed in [(1, "8"), (2, "9"), (3, None), (4, None), (6, "iv"), (7, None)]:
        name = f"p{page}.png"
        v.png.with_name(name).write_bytes(v.png.read_bytes())
        atomic_write_json(
            v.png.with_name(name).with_suffix(".provenance.json"),
            dict(
                info,
                book_title="Example" if page != 7 else "Unused",
                page=page,
                printed_page=printed,
                source_url="file:///private/book.pdf",
                publisher=r"C:\private\source",
                edition="First",
            ),
        )
        if page != 7:
            slides.append(dict(id=f"s{page}", kind="text", heading="Read", figure=name, say=["Ready."]))
    slides.append(dict(slides[0], id="repeat"))
    v.save()
    v.series.data.pop("description_footer", None)
    v.series.data["rights"] = dict(licence_no="ABC/010")
    lesson = Lesson(v.lesson, dict(id="ex01", title="Demo", language="en", slides=slides, youtube=dict(title="Demo")))
    atomic_write_json(v.lesson, lesson.data)
    return v, lesson, dict(slides=[{} for _ in slides])


def test_sources(cited):
    v, lesson, timeline = cited
    before = v.lesson.read_bytes()
    description = publish.metadata(lesson, timeline, v.series.data, None, sources_root=v.root)["description"]
    assert description == "Figure sources:\nExample, First, page 8-9, iv, PDF page 3-4\nABC/010"
    assert lesson.data["youtube"] == dict(title="Demo") and v.lesson.read_bytes() == before
    lesson.data["youtube"]["intro"] = "\u0905" * 1660
    with pytest.raises(LessonError, match="5000"):
        publish.metadata(lesson, timeline, v.series.data, None)
    note = "   Handwritten\n  "
    lesson.data["youtube"] = dict(title="Demo", sources_note=note)
    assert publish.metadata(lesson, timeline, v.series.data, None)["description"] == note
    assert not publish.generated_note(lesson, v.series.data)


def test_preview_and_fingerprint(cited, monkeypatch):
    v, lesson, timeline = cited
    pipe = Pipeline(v.series)
    pipe.script("ex01", provider="manual")
    monkeypatch.setattr(Pipeline, "_layout_errors", lambda *_: [])
    preview = Pipeline(v.series, dry_run=True)
    report = preview.review("ex01")
    assert "ABC/010" in report["needs_review"][0]["detail"]
    assert report["sources_note"] == pipe.review("ex01")["sources_note"]

    def prepare():
        meta = publish.metadata(lesson, timeline, v.series.data, None, sources_root=v.root)
        atomic_write_json(v.out / "metadata.json", meta)
        return meta

    meta = prepare()
    assert meta["description"] == report["sources_note"]
    assert preview._prepared_metadata("ex01") == pipe._prepared_metadata("ex01") == meta
    before = pipe._plan("ex01")
    old = pipe.bundle_sha256("ex01")
    v.series.data["rights"]["licence_no"] = "NEW"
    assert before["hashes"] == pipe._plan("ex01")["hashes"]
    assert before["key"] != pipe._plan("ex01")["key"]
    prepare()
    assert pipe.bundle_sha256("ex01") != old
    detached = EpisodeState(pipe.store, "ex01", dict(state="approved", approval={}, hashes=dict(bundle=old)))
    pipe._sync_bundle(detached)
    assert detached.state == "rendered" and "approval" not in detached.data


def test_untitled_source(visual):
    v = visual
    assert v.run("crop", "--all") == 0
    lesson = Lesson(v.lesson, dict(youtube={}, slides=[dict(kind="text", figure="piece.png")]))
    assert publish.generated_note(lesson, {}, v.root) == "Figure sources:\nPDF page 1"
    v.source.write_bytes(b"changed")
    assert not publish.generated_note(lesson, {}, v.root)
