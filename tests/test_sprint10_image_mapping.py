"""Exact crop placement and regeneration. No source material or verification files required."""

from copy import deepcopy

import pytest
from PIL import Image

from vlp.figures import image_mapping as mapping
from vlp.lessons.lesson import Lesson, LessonError
from vlp.util import atomic_write_json, read_json, sha256_json

CROP = dict(
    id="bird", name="bird.png", path="sources/a.pdf", checksum="abc", page=4, verified=True, state="cropped", evidence="one"
)


def slide(cid="a", paragraph=1, **fields):
    return dict(
        content_id=cid,
        id="s01-kp",
        kind="text",
        body=[cid],
        provenance=dict(source_path=CROP["path"], checksum="abc", pdf_page=4, paragraph=paragraph, **fields),
    )


def lesson(*slides):
    return dict(meta={"generated_by": "exam_prep"}, slides=list(slides))


def apply(data, edit=None, crops=None):
    return mapping.apply_mapping(data, crops if crops is not None else [CROP], data["meta"].get("image_assignments", {}), edit)


@pytest.mark.parametrize("missing", ["path", "checksum", "page"])
def test_incomplete(missing):
    crop = CROP.copy()
    del crop[missing]
    assert mapping.match(crop, [slide()])[1] == "none"


@pytest.mark.parametrize(
    "changes", [{"source_path": "sources/b.pdf"}, {"checksum": "new"}, {"pdf_page": 5}, {"location_precision": "unresolved"}]
)
def test_wrong_source(changes):
    s = slide()
    s["provenance"].update(changes)
    assert mapping.match(CROP, [s])[1] == "none"


def test_strict_region_and_split():
    a, b = slide("parent:part-01", 1), slide("parent:part-02", 2)
    for s in (a, b):
        s.update(parent_content_id="parent", outline_slide_id="parent")
    assert mapping.match(CROP, [a, b])[1] == "ambiguous"
    assert mapping.match(dict(CROP, paragraph=2), [a, b])[:2] == (b["content_id"], "region")
    assert mapping.match(dict(CROP, paragraph=3), [a])[1] == "none"
    assert mapping.match(CROP, [a])[:2] == (a["content_id"], "page")


def test_no_incidental_placement():
    data = lesson(slide(), slide("b"))
    assert apply(data)["bird"]["warning"]
    assert all("figure" not in s for s in data["slides"])
    for section in ("hook", "quick_revision", "practice_mcqs"):
        assert mapping.match(CROP, [dict(slide(), section_id=section)])[1] == "none"


def test_manual_reload_move_remove_reset(project, monkeypatch):
    series = project.series("example")
    path = series.lesson_path("ex01")
    monkeypatch.setattr(mapping, "inventory", lambda *args: [dict(CROP, paragraph=1)])
    atomic_write_json(path, lesson(slide(), slide("b", 2)))

    def save(mode, target=""):
        mapping.update(series, "ex01", ("bird", mode, target), sha256_json(read_json(path)))
        return Lesson.load(path).slides

    for mode, target, expected in [("manual", "b", "b"), ("manual", "a", "a"), ("removed", "", None), ("auto", "", "a")]:
        slides = save(mode, target)
        assert [s["content_id"] for s in slides if "figure" in s] == ([expected] if expected else [])
    with pytest.raises(LessonError):
        save("manual", "s01-kp")
    with pytest.raises(LessonError):
        mapping.update(series, "ex01", ("bird", "auto", ""), "stale")


@pytest.mark.parametrize("mode", ["auto", "manual"])
def test_regeneration_and_drift(mode):
    old = lesson(slide())
    rows = apply(old, ("bird", mode, "a"))
    new = lesson(slide("b"), slide())
    new["slides"][0]["provenance"]["pdf_page"] = 7
    new["slides"][1].update(id="s05-kp", voice="new")
    new["theme"] = "new"
    mapping.apply_mapping(new, [CROP], rows)
    assert new["slides"][1]["figure"] == "bird.png"
    new["slides"].reverse()
    assert not apply(new)["bird"]["warning"]
    new["slides"][0]["body"] = ["different"]
    assert apply(new)["bird"]["warning"] == mapping.CHANGED
    new["slides"].pop(0)
    new["slides"][0]["provenance"]["pdf_page"] = 4
    assert apply(new)["bird"]["warning"] == mapping.CHANGED
    assert "figure" not in new["slides"][0]


def test_layout_verification_and_removal():
    data = lesson(slide())
    rows = apply(data, crops=[CROP, dict(CROP, id="second", name="second.png")])
    assert all("fits one" in r["warning"] for r in rows.values())
    assert "figure" not in data["slides"][0]
    assert "verify" in apply(data, crops=[dict(CROP, verified=False)])["bird"]["warning"]
    assert "figure" not in data["slides"][0]
    apply(data)
    apply(data, crops=[])
    assert data == lesson(slide())


def test_planner_and_png_digest(project, monkeypatch):
    series = project.series("example")
    monkeypatch.setattr(mapping, "inventory", lambda *args: [CROP])
    assert mapping.panel(series, "ex01", lesson(slide(), slide("b")))["image_warning"]
    data = lesson(slide())
    assert not mapping.panel(series, "ex01", data)["image_warning"]
    obj = Lesson(series.lesson_path("ex01"), data)
    png = obj.path.with_suffix(".assets") / "bird.png"
    png.parent.mkdir(exist_ok=True)
    Image.new("RGB", (60, 60), "red").save(png)
    before = obj.sha256()
    Image.new("RGB", (60, 60), "blue").save(png)
    assert obj.sha256() != before


def test_mcq_and_legacy():
    q = dict(slide(), kind="mcq", options=["one", "two"], answer=2, say=["@q question", "@o1 one", "@o2 two", "~5t", "@ans two"])
    original = deepcopy(q)
    data = lesson(q)
    apply(data)
    assert q == original
    apply(data, ("bird", "manual", "a"))
    assert q == dict(original, figure="bird.png", mapped_crop="bird")
    legacy = lesson({"kind": "text", "figure": "original.png"})
    before = deepcopy(legacy)
    apply(legacy)
    assert legacy["slides"] == before["slides"]


def test_stale_evidence_blocks_render(project, monkeypatch):
    series = project.series("example")
    data = lesson(slide())
    apply(data)
    obj = Lesson(series.lesson_path("ex01"), data)
    monkeypatch.setattr(mapping, "inventory", lambda *args: [CROP])
    mapping.check_current(series, "ex01", obj)
    monkeypatch.setattr(mapping, "inventory", lambda *args: [dict(CROP, state="stale")])
    with pytest.raises(LessonError, match="assignments"):
        mapping.check_current(series, "ex01", obj)
    assert obj.slides[0]["figure"] == "bird.png"


def test_replaced_document_requires_review_even_if_target_survives():
    data = lesson(slide())
    apply(data)
    data["slides"][0]["provenance"]["checksum"] = "new"
    assert apply(data, crops=[dict(CROP, checksum="new")])["bird"]["warning"] == mapping.CHANGED
    assert "figure" not in data["slides"][0]


def test_real_directive_and_draft_preview(project):
    from argparse import Namespace

    from vlp.figures import crop, figures
    from vlp.util import sha256_file

    pdf = pytest.importorskip("pymupdf")
    series = project.series("example")
    path = series.lesson_path("ex01")
    source = series.sources_root / "a.pdf"
    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((50, 70), "A small bird")
        doc.save(source)
    data = read_json(path)
    data["meta"] = {"generated_by": "exam_prep"}
    target = slide()
    target.update(heading="Bird", say=["@b1 A small bird"])
    target["provenance"].update(
        source_path=source.relative_to(project.root).as_posix(), checksum=sha256_file(source), pdf_page=1
    )
    data["slides"] = [target]
    atomic_write_json(path, data)
    directive = dict(
        id="bird",
        name="bird.png",
        source="a.pdf",
        slide="s01-kp",
        page=1,
        paragraph=1,
        bbox=[25, 30, 200, 120],
        role="illustration",
        purpose="explanation",
    )
    figures.save(path.with_suffix(".figures.json"), series.sources_root, [directive])
    args = Namespace(episode="ex01", pad=4, dpi=300, ocr_lang=None, no_trim=True, dry_run=False, force=False, directive="bird")
    crop.prepare(series, args, directive)
    original = path.read_bytes()
    default = mapping.placement(series, "ex01", "bird")
    assert default.startswith(b"\x89PNG")
    themed = mapping.placement(series, "ex01", "bird", "lilac_notes")
    assert themed.startswith(b"\x89PNG") and themed != default
    assert path.read_bytes() == original
    assert mapping.refresh(series, "ex01", data, data)
    row = data["meta"]["image_assignments"]["bird"]
    assert row["method"] == "region" and row["warning"] == mapping.VERIFY
    assert "figure" not in data["slides"][0]
    assert not mapping.refresh(series, "ex01", data, data)
    source.write_bytes(b"changed")
    assert mapping.refresh(series, "ex01", data, data)
    assert "missing or changed" in data["meta"]["image_assignments"]["bird"]["warning"]


def test_cache_scope_for_manual_move(project):
    from vlp.pipeline import Pipeline

    series = project.series("example")
    path = series.lesson_path("ex01")
    data = read_json(path)
    data["slides"] = [slide("a"), dict(slide("b"), id="s02-kp"), dict(slide("c"), id="s03-kp")]
    png = path.with_suffix(".assets") / "bird.png"
    png.parent.mkdir(exist_ok=True)
    Image.new("RGB", (120, 60), "red").save(png)
    pipe = Pipeline(series, tts_provider="silent")

    def plan(target):
        apply(data, ("bird", "manual", target))
        atomic_write_json(path, data)
        return pipe._plan("ex01")

    before = plan("a")
    after = plan("b")
    assert before["key"] != after["key"]
    assert [a != b for a, b in zip(before["hashes"], after["hashes"], strict=True)] == [True, True, False]


@pytest.mark.parametrize("protected", ["approved", "uploaded", "imported", "authored"])
def test_protected_lessons_are_read_only(project, monkeypatch, protected):
    from vlp.lessons import exam_lesson

    series = project.series("example")
    path = series.lesson_path("ex01")
    data = lesson(slide())
    if protected == "authored":
        data["meta"]["generated_by"] = "human"
    else:
        monkeypatch.setattr(exam_lesson, "_approved_or_protected", lambda *args: protected)
    atomic_write_json(path, data)
    before = path.read_bytes()
    monkeypatch.setattr(mapping, "inventory", lambda *args: [CROP])
    with pytest.raises(LessonError, match="protected"):
        mapping.update(series, "ex01", ("bird", "manual", "a"), sha256_json(data))
    assert path.read_bytes() == before


def test_exact_region_can_disambiguate_secondary_provenance():
    s = slide()
    s["sources"] = [dict(s["provenance"], region="table-a")]
    other = slide("b")
    assert mapping.match(dict(CROP, region="table-a"), [s, other])[:2] == ("a", "region")
    assert mapping.match(dict(CROP, region="table-b"), [s])[1] == "none"


def test_unmatched_stays_off_unrelated_slide_until_manual_choice():
    data = lesson(slide())
    crop = dict(CROP, page=9)
    assert apply(data, crops=[crop])["bird"]["method"] == "none"
    assert "figure" not in data["slides"][0]
    assert apply(data, ("bird", "manual", "a"), [crop])["bird"]["method"] == "manual"
    assert data["slides"][0]["figure"] == "bird.png"
    assert apply(data, ("bird", "auto", "a"), [crop])["bird"]["method"] == "none"
    assert "figure" not in data["slides"][0]


def test_verified_evidence_crop_follows_existing_mapping_and_removal():
    question = slide(q="What bends?", options=["The leaf", "The branch"], answer=1)
    question["kind"] = "mcq"
    data = lesson(question)
    crop = dict(CROP, paragraph=1, figure_layout="evidence", line_ids=["line-01", "line-02"])
    assert not apply(data, crops=[crop])["bird"]["warning"]
    assert question["figure_layout"] == "evidence"
    assert question["figure_marks"] == [{"cue": "ans", "line": "line-01"}, {"cue": "ans", "line": "line-02"}]
    apply(data, edit=("bird", "removed", ""), crops=[crop])
    assert not {"figure", "figure_marks", "figure_layout"} & question.keys()
