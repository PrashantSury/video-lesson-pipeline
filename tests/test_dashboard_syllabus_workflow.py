"""Syllabus sub-topic workflow from the Dashboard: build, default template, missing parts, sources and pages."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from vlp.config import Project
from vlp.dashboard.planner import Plan, PlanError

REPO = Path(__file__).resolve().parents[1]
SERIES = "class4-scholarship-marathi"


@pytest.fixture()
def project(tmp_path: Path) -> Project:
    for name in ("content", "config", "sources"):
        if (REPO / name).is_dir():
            shutil.copytree(REPO / name, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__"))
    lessons = tmp_path / "content" / "lessons" / SERIES
    if lessons.exists():
        shutil.rmtree(lessons)
    proj = Project(tmp_path)
    templates = proj.series(SERIES).subject_dir / "templates"
    if templates.exists():
        shutil.rmtree(templates)
    prepared = proj.series(SERIES).subject_dir / "prepared"
    if prepared.exists():
        shutil.rmtree(prepared)
    return proj


def _snapshot(project: Project) -> dict:
    return Plan(project, SERIES).snapshot()


def test_planner_shows_syllabus_status_sources_and_default_template(project: Project, monkeypatch: pytest.MonkeyPatch) -> None:
    import pymupdf

    from vlp.sources import source_pages

    syl_pdf = project.series(SERIES).subject_dir / "syllabus" / "pse-std4-marathi-medium-first-language-syllabus.pdf"
    syl_pdf.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    doc.new_page()
    doc.save(syl_pdf)
    doc.close()
    monkeypatch.setattr(source_pages, "pdf_page_texts", lambda pdf, root, **kw: ["विरुद्धार्थी शब्द"])
    snap = _snapshot(project)
    rows = {r["episode"]: r for r in snap["rows"]}
    info = rows["st-2-2"]["syllabus_lesson"]
    assert info["lesson_built"] is False
    assert info["build_label"] == "Build syllabus lesson"
    assert info["can_build"] is True
    assert info["can_make_video"] is False
    kinds = {s["kind"]: s for s in info["sources"]}
    assert kinds["syllabus"]["status"] == "FOUND" and kinds["syllabus"]["page"] == "1"
    assert "practice-papers" in info["missing_sources"]
    assert "teacher-template" in info["missing_sources"]
    assert "concept.explanation" in info["missing_parts"]
    assert snap["default_missing_template"]["path"] == "src/vlp/assets/templates/syllabus-lesson.default.json"
    assert snap["default_missing_template"]["content"]["template_kind"] == "default"
    # Looking at the Planner writes no lesson.
    assert not project.series(SERIES).lesson_path("st-2-2").exists()


def test_make_videos_refuses_syllabus_subtopic_while_explanations_missing(project: Project) -> None:
    plan = Plan(project, SERIES)
    reason = plan.readiness("st-2-3")
    assert reason is not None and "Build syllabus lesson" in reason
    series = project.series(SERIES)
    from vlp.lessons import exam_lesson

    exam_lesson.build_exam_lesson(series, "st-2-2")
    plan = Plan(project, SERIES)
    reason = plan.readiness("st-2-2")
    assert reason is not None and "Rendering is blocked" in reason
    with pytest.raises(PlanError, match="Nothing was started"):
        plan.change({"action": "run_selected", "rev": plan.rev, "episodes": json.dumps(["st-2-2"]), "voice": "silent"})
    check = Plan(project, SERIES).check("st-2-2")
    assert check["ok"] is False
    assert any("MISSING teacher explanation" in p for p in check["problems"])
    info = {r["episode"]: r for r in Plan(project, SERIES).snapshot()["rows"]}["st-2-2"]["syllabus_lesson"]
    assert info["lesson_built"] is True and info["build_label"] == "Rebuild syllabus lesson"


def test_dashboard_javascript_has_syllabus_buttons_and_default_template() -> None:
    js = (REPO / "src" / "vlp" / "dashboard" / "static" / "js" / "planner.js").read_text(encoding="utf-8")
    assert "Build syllabus lesson" in js
    assert "Rebuild syllabus lesson" in js
    assert "Default template for anything missing" in js
    assert "Missing lesson parts: " in js
    assert "if (syl && syl.can_build)" in js
    assert 'startGeneration([row.episode], "textbook", syl.build_action || "script")' in js
    assert 'action: "run_selected"' in js
