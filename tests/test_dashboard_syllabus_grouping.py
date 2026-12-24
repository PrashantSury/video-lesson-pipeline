"""Tests for Task 3: Dashboard grouping (exam > class > paper > subject > syllabus topic), source files, and auto series."""

from __future__ import annotations

import json
from pathlib import Path

from vlp.config import Project
from vlp.dashboard.planner import Plan
from vlp.dashboard.series_setup import ensure_series_from_sources


def _make_msce_project(tmp_path: Path) -> Project:
    (tmp_path / "config").mkdir()
    (tmp_path / "content" / "series").mkdir(parents=True)
    subject = tmp_path / "sources" / "msce-scholarship" / "class-4" / "paper-1" / "marathi"
    for sub in ("syllabus", "books", "previous-papers", "answer-keys", "practice-papers", "notes"):
        (subject / sub).mkdir(parents=True)
    (tmp_path / "sources" / "msce-scholarship" / "exam.yaml").write_text(
        "name: MSCE Scholarship\nmedium: marathi\n", encoding="utf-8"
    )
    (subject / "syllabus" / "pse-std4-marathi-medium-first-language-syllabus.pdf").write_bytes(b"%PDF-1.4\n")
    (subject / "previous-papers" / "2026-set-a.pdf").write_bytes(b"%PDF-1.4\n")
    return Project(tmp_path)


def test_ensure_series_from_sources_auto_creates_with_28_syllabus_subtopics(tmp_path: Path) -> None:
    project = _make_msce_project(tmp_path)

    key, created, _ = ensure_series_from_sources(
        project, "msce-scholarship", "class-4", "paper-1", "marathi"
    )
    assert created is True
    series = project.series(key)
    assert series.language == "mr"
    assert len(series.data["episodes"]) == 28
    assert any(ep["syllabus_objective_id"] == "2.2" for ep in series.data["episodes"])

    # Calling again reuses existing series without overwriting
    key2, created2, _ = ensure_series_from_sources(
        project, "msce-scholarship", "class-4", "paper-1", "marathi"
    )
    assert created2 is False
    assert key2 == key


def test_planner_groups_videos_by_hierarchy_shows_source_files_without_template_syllabus_json(
    tmp_path: Path,
) -> None:
    project = _make_msce_project(tmp_path)
    key, _, _ = ensure_series_from_sources(
        project, "msce-scholarship", "class-4", "paper-1", "marathi"
    )

    # Create a generated lesson JSON for sub-topic 2.2 WITHOUT templates/<series>.syllabus.json
    lesson_dir = tmp_path / "content" / "lessons" / key
    lesson_dir.mkdir(parents=True, exist_ok=True)
    (lesson_dir / "st-2-2.json").write_text(
        json.dumps(
            {
                "id": "st-2-2",
                "title": "विरुद्धार्थी शब्द",
                "language": "mr",
                "slides": [
                    {
                        "id": "s01",
                        "kind": "title",
                        "title": "विरुद्धार्थी शब्द",
                        "say": ["विरुद्धार्थी शब्द समजून घेऊया."],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    planner = Plan(project, key)
    snap = planner.snapshot()

    assert snap["syllabus_error"] == ""
    assert len(snap["syllabus"]) == 28

    grouped = snap["grouped_videos"]
    assert grouped["exam"] == "msce-scholarship"
    assert grouped["class"] == "class-4"
    assert grouped["paper"] == "paper-1"
    assert grouped["subject"] == "marathi"
    assert grouped["hierarchy"] == ["msce-scholarship", "class-4", "paper-1", "marathi"]

    # Source files are shown
    exam_file_names = {f["name"] for f in snap["source_files"]["exam_files"]}
    assert "pse-std4-marathi-medium-first-language-syllabus.pdf" in exam_file_names
    assert "2026-set-a.pdf" in exam_file_names

    # All 4 syllabus units appear, and 2.2 has its video mapped and NOT stuck at "Planned"
    unit_names = [u["unit"] for u in grouped["syllabus_topics"]]
    assert unit_names == ["आकलन", "शब्दसंपत्ती", "कार्यात्मक व्याकरण", "भाषाविषयक सामान्यज्ञान"]
    vocab_unit = next(u for u in grouped["syllabus_topics"] if u["unit"] == "शब्दसंपत्ती")
    st_2_2 = next(st for st in vocab_unit["subtopics"] if st["id"] == "2.2")
    assert st_2_2["objective"] == "विरुद्धार्थी शब्द"
    assert st_2_2["stage"] == "Generated"
    assert len(st_2_2["videos"]) == 1
    assert st_2_2["videos"][0]["episode"] == "st-2-2"
