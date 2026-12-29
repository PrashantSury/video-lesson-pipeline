"""One shared default template for anything missing in a syllabus sub-topic lesson."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from vlp.config import Project
from vlp.lessons import exam_lesson
from vlp.lessons.exam_lesson import build_exam_lesson, render_block_reason
from vlp.pipeline import Pipeline

REPO = Path(__file__).resolve().parents[1]
SERIES = "class4-scholarship-marathi"


def _project(tmp_path: Path) -> Project:
    (tmp_path / "config").mkdir()
    (tmp_path / "content" / "series").mkdir(parents=True)
    # Copy only the source layout and its configuration, never local teacher material.
    for config in (REPO / "sources" / "msce-scholarship").rglob("*.yaml"):
        if config.name in {"exam.yaml", "class.yaml", "paper.yaml"}:
            target = tmp_path / config.relative_to(REPO)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(config, target)
    shutil.copy(REPO / "content" / "series" / f"{SERIES}.yaml", tmp_path / "content" / "series" / f"{SERIES}.yaml")
    return Project(tmp_path)


def _lesson(project: Project, episode: str) -> dict:
    return json.loads(project.series(SERIES).lesson_path(episode).read_text(encoding="utf-8"))


def _teacher_template(project: Project, episode: str, data: dict) -> None:
    folder = project.series(SERIES).subject_dir / "templates"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{episode}.syllabus-lesson.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_default_template_exists_and_holds_only_missing_markers() -> None:
    path = exam_lesson.default_template_path()
    assert path.is_file()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["template_kind"] == "default"
    assert {s["kind"] for s in data["sources"]} == {
        "syllabus", "textbook", "practice-papers", "previous-papers", "answer-keys", "notes", "teacher-template"}
    assert all(s["status"] == "MISSING" for s in data["sources"])
    lesson = data["lesson"]
    assert lesson["concept"]["explanation"] == "MISSING"
    assert lesson["examples"]["explanation"] == "MISSING"
    assert lesson["common_mistake"]["explanation"] == "MISSING"
    mcq = lesson["mcqs"][0]
    assert mcq["answer"] == "MISSING" and mcq["method"] == "MISSING" and mcq["why_right"] == "MISSING"


def test_cli_uses_default_template_when_nothing_is_written(tmp_path: Path) -> None:
    project = _project(tmp_path)
    Pipeline(project.series(SERIES)).script("st-2-2", None, offline=True)
    lesson = _lesson(project, "st-2-2")
    meta = lesson["meta"]
    assert meta["lesson_mode"] == "syllabus_concept"
    assert meta["default_template"] == "src/vlp/assets/templates/syllabus-lesson.default.json"
    assert meta["authoring_mode"] == "default_template"
    assert {"concept.explanation", "examples.items", "examples.explanation",
            "common_mistake.explanation", "mcqs"} <= set(meta["fields_from_default_template"])
    assert meta["render_blocked"] is True
    assert render_block_reason(lesson)
    assert [s["stage"] for s in lesson["slides"]] == ["concept", "examples", "common_mistake"]
    for slide in lesson["slides"]:
        assert slide["explanation"] == "MISSING"


def _write_pdf_with_text(path: Path, text: str) -> None:
    import pymupdf

    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    doc.save(path)
    doc.close()


def test_default_template_covers_missing_sources_and_keeps_found_sources(tmp_path: Path, monkeypatch) -> None:
    from vlp.sources import source_pages

    project = _project(tmp_path)
    series = project.series(SERIES)
    syl_pdf = series.subject_dir / "syllabus" / "pse-std4-marathi-medium-first-language-syllabus.pdf"
    prev_pdf = series.subject_dir / "previous-papers" / "sample-prev.pdf"
    tb_pdf = series.sources_root / "boards" / "balbharati" / "class-4" / "marathi" / "marathi" / "401060001.pdf"
    ak_json = series.subject_dir / "answer-keys" / "2026-A.json"
    _write_pdf_with_text(syl_pdf, "syllabus page")
    _write_pdf_with_text(prev_pdf, "previous paper")
    _write_pdf_with_text(tb_pdf, "textbook")
    ak_json.parent.mkdir(parents=True, exist_ok=True)
    ak_json.write_text(json.dumps({"answers": {"8": 3}}), encoding="utf-8")

    def fake_texts(pdf: Path, cache_root: Path, *, ocr_lang: str = "mar") -> list[str]:
        if pdf.name == syl_pdf.name:
            return ["2. विरुद्धार्थी शब्द"]
        if pdf.name == prev_pdf.name:
            return ["page1", "page2", "08. विरुद्धार्थी शब्द जोडी निवडा"]
        if pdf.name == tb_pdf.name:
            return ["विरुद्धार्थी शब्द"]
        return []

    monkeypatch.setattr(source_pages, "pdf_page_texts", fake_texts)
    build_exam_lesson(series, "st-2-2")
    lesson = _lesson(project, "st-2-2")
    inv = {i["kind"]: i for i in lesson["meta"]["source_inventory"]}
    assert inv["practice-papers"]["status"] == "MISSING"
    assert inv["practice-papers"]["file"] == "MISSING"
    assert inv["practice-papers"]["from_default_template"] is True
    assert inv["teacher-template"]["status"] == "MISSING"
    assert inv["teacher-template"]["from_default_template"] is True
    for kind in ("syllabus", "textbook", "previous-papers", "answer-keys"):
        assert inv[kind]["status"] == "FOUND", kind
        assert "from_default_template" not in inv[kind]
    assert inv["syllabus"]["page"] == "1"
    assert inv["previous-papers"]["page"] == "3"
    assert "practice-papers" in lesson["meta"]["sources_from_default_template"]


def test_subtopic_template_wins_and_default_fills_only_missing_fields(tmp_path: Path) -> None:
    project = _project(tmp_path)
    # Synthetic partial template used only to check precedence; not real teaching content.
    _teacher_template(project, "st-2-2", {
        "concept": {"points": ["अ"], "explanation": "चाचणी स्पष्टीकरण"},
        "mcqs": [{
            "q": "चाचणी प्रश्न",
            "options": ["अ", "ब", "क", "ड"],
            "answer": 3,
            "why_right": "चाचणी कारण",
            "why_wrong": {"1": "चाचणी"},
        }],
    })
    build_exam_lesson(project.series(SERIES), "st-2-2")
    lesson = _lesson(project, "st-2-2")
    meta = lesson["meta"]
    assert meta["authoring_mode"] == "teacher_template"
    # Teaching styles add optional practice/revision slides after the four core stages,
    # so pick the core slides by id instead of assuming the lesson has exactly four slides.
    by_id = {slide["id"]: slide for slide in lesson["slides"]}
    assert [slide["id"] for slide in lesson["slides"][:4]] == [
        "s01-concept", "s02-examples", "s03-common-mistake", "s04-mcq-1"]
    concept, mcq = by_id["s01-concept"], by_id["s04-mcq-1"]
    assert concept["explanation"] == "चाचणी स्पष्टीकरण"
    assert concept["points"] == ["अ"]
    assert "concept.explanation" not in meta["fields_from_default_template"]
    assert "concept.points" not in meta["fields_from_default_template"]
    assert mcq["options"] == ["अ", "ब", "क", "ड"]
    assert mcq["answer"] == 3
    assert mcq["why_right"] == "चाचणी कारण"
    assert mcq["method"] == "MISSING"
    assert mcq["why_wrong"] == {"1": "चाचणी", "2": "MISSING", "4": "MISSING"}
    assert "mcqs[1].method" in meta["fields_from_default_template"]
    assert "mcqs[1].why_wrong.2" in meta["fields_from_default_template"]
    assert "mcqs[1].why_wrong.1" not in meta["fields_from_default_template"]
    assert "mcqs[1].answer" not in meta["fields_from_default_template"]
    assert meta["render_blocked"] is True
    inv = {i["kind"]: i for i in meta["source_inventory"]}
    assert inv["teacher-template"]["status"] == "FOUND"


def test_complete_subtopic_template_is_not_changed_by_default(tmp_path: Path) -> None:
    project = _project(tmp_path)
    _teacher_template(project, "st-2-2", {
        "concept": {"points": ["अ"], "explanation": "चाचणी स्पष्टीकरण"},
        "examples": {"items": ["अ - ब"], "explanation": "चाचणी उदाहरण"},
        "common_mistake": {"points": ["ब"], "explanation": "चाचणी चूक"},
        "mcqs": [{
            "q": "चाचणी प्रश्न", "options": ["अ", "ब", "क", "ड"], "answer": 3,
            "paper_ref": "Synthetic Paper Q1", "answer_verified": True, "verified_by": "teacher",
            "method": "चाचणी पद्धत", "why_right": "चाचणी कारण",
            "why_wrong": {"1": "चाचणी", "2": "चाचणी", "4": "चाचणी"},
        }],
    })
    result = build_exam_lesson(project.series(SERIES), "st-2-2")
    lesson = _lesson(project, "st-2-2")
    assert result["render_blocked"] is False
    assert lesson["meta"]["fields_from_default_template"] == []
    assert render_block_reason(lesson) is None
    assert lesson["slides"][3]["answer"] == 3


def test_subject_shared_default_template_is_used(tmp_path: Path) -> None:
    project = _project(tmp_path)
    series = project.series(SERIES)
    shared = exam_lesson.subject_default_template_path(series)
    shared.parent.mkdir(parents=True, exist_ok=True)
    shared.write_text(exam_lesson.packaged_default_template_path().read_text(encoding="utf-8"), encoding="utf-8")
    build_exam_lesson(series, "st-2-2")
    lesson = _lesson(project, "st-2-2")
    meta = lesson["meta"]
    assert meta["default_template"] == "sources/msce-scholarship/class-4/paper-1/marathi/templates/syllabus-lesson.default.json"
    assert meta["authoring_mode"] == "default_template"
    inv = {i["kind"]: i for i in meta["source_inventory"]}
    assert "notes" in inv
    assert meta["render_blocked"] is True
