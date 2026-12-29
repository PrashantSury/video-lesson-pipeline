"""Tests for Task 2: one video per official syllabus sub-topic, OCR fixes, and duplicate removal."""

from __future__ import annotations

from pathlib import Path

import yaml

from vlp.config import Project, Series
from vlp.sources import syllabus
from vlp.sources.textbook import Chapter, apply_ocr_corrections, deduplicate_chapters, deduplicate_episode_entries, repair_text


def test_msce_class4_marathi_has_all_28_official_subtopics_and_weights() -> None:
    rows = syllabus.official_syllabus_rows("msce-scholarship", "class-4", "paper-1", "marathi")
    assert len(rows) == 28

    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids)), "Every syllabus sub-topic must appear exactly once"

    # Verify all 4 unit weights sum to 100%
    unit_weights = {r["topic"]: r["unit_weight"] for r in rows}
    assert unit_weights == {
        "आकलन": 24.0,
        "शब्दसंपत्ती": 40.0,
        "कार्यात्मक व्याकरण": 32.0,
        "भाषाविषयक सामान्यज्ञान": 4.0,
    }
    assert sum(unit_weights.values()) == 100.0

    # Grammar (32%) has all 10 sub-topics (3.1 .. 3.10)
    grammar_ids = [r["id"] for r in rows if r["topic"] == "कार्यात्मक व्याकरण"]
    assert grammar_ids == [f"3.{i}" for i in range(1, 11)]

    # Sub-topic 2.2 is विरुद्धार्थी शब्द
    st_2_2 = next(r for r in rows if r["id"] == "2.2")
    assert st_2_2["objective"] == "विरुद्धार्थी शब्द"
    assert st_2_2["textbook_role"] == "examples_only"


def test_msce_class4_maths_has_all_33_official_subtopics_and_weights() -> None:
    rows = syllabus.official_syllabus_rows("msce-scholarship", "class-4", "paper-1", "maths")
    assert len(rows) == 33

    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids)), "Every Maths syllabus sub-topic must appear exactly once"

    unit_weights = {r["topic"]: r["unit_weight"] for r in rows}
    assert unit_weights == {
        "संख्याज्ञान": 16.0,
        "संख्यांवरील क्रिया": 20.0,
        "अपूर्णांक": 12.0,
        "मापन / महत्त्वमापन": 20.0,
        "आकृतिबंध": 8.0,
        "भूमिती": 18.0,
        "चित्रालेख": 6.0,
    }
    assert sum(unit_weights.values()) == 100.0

    geom_ids = [r["id"] for r in rows if r["topic"] == "भूमिती"]
    assert geom_ids == [f"6.{i}" for i in range(1, 10)]

    episodes = syllabus.syllabus_episodes_for_scope("msce-scholarship", "class-4", "paper-1", "maths")
    assert len(episodes) == 33
    assert all(ep["textbook_role"] == "examples_only" for ep in episodes)
    st_3_1 = next(ep for ep in episodes if ep["syllabus_objective_id"] == "3.1")
    assert st_3_1["id"] == "st-3-1"
    assert "अपूर्णांक" in st_3_1["subtopic"]


def test_syllabus_episodes_for_scope_creates_one_video_per_subtopic() -> None:
    episodes = syllabus.syllabus_episodes_for_scope("msce-scholarship", "class-4", "paper-1", "marathi")
    assert len(episodes) == 28
    assert len({ep["id"] for ep in episodes}) == 28
    assert all(ep["textbook_role"] == "examples_only" for ep in episodes)
    st_2_2 = next(ep for ep in episodes if ep["syllabus_objective_id"] == "2.2")
    assert st_2_2["subtopic"] == "विरुद्धार्थी शब्द"


def test_curriculum_does_not_require_template_syllabus_json(tmp_path: Path) -> None:
    """When templates/<series>.syllabus.json is absent, curriculum reads official syllabus from sources/."""
    (tmp_path / "config").mkdir()
    (tmp_path / "content" / "series").mkdir(parents=True)
    (tmp_path / "sources" / "msce-scholarship" / "class-4" / "paper-1" / "marathi" / "syllabus").mkdir(parents=True)

    episodes = syllabus.syllabus_episodes_for_scope("msce-scholarship", "class-4", "paper-1", "marathi")
    series_path = tmp_path / "content" / "series" / "msce-c4-marathi.yaml"
    series_path.write_text(
        yaml.safe_dump(
            {
                "name": "msce-c4-marathi",
                "language": "mr",
                "sources": {
                    "exam": "msce-scholarship",
                    "class": "class-4",
                    "paper": "paper-1",
                    "subject": "marathi",
                },
                "episodes": episodes,
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    project = Project(tmp_path)
    series = Series.load(project, series_path)
    rows = syllabus.curriculum(series)
    assert len(rows) == 28
    assert all(ep["id"] in rows[i]["lessons"] for i, ep in enumerate(episodes))


def test_ocr_corrections_and_duplicate_lesson_0201_0302_removed() -> None:
    fixed, log = apply_ocr_corrections("सरावन मईन्यात पाऊस पडतो.")
    assert fixed == "श्रावण महिन्यात पाऊस पडतो."
    assert any(item["from"] == "सरावन मईन्यात" and item["to"] == "श्रावण महिन्यात" for item in log)
    assert repair_text("सरावन मईन्यात") == "श्रावण महिन्यात"

    # Duplicate chapters (lesson-0201 and lesson-0302 both सरावन मईन्यात)
    chapters = [
        Chapter(number=201, title="सरावन मईन्यात", page=15, end=18),
        Chapter(number=301, title="कौतुकाची थाप", page=25, end=29),
        Chapter(number=302, title="सरावन मईन्यात", page=15, end=18),
    ]
    kept, dropped = deduplicate_chapters(chapters)
    assert len(kept) == 2
    assert kept[0].title == "श्रावण महिन्यात"
    assert len(dropped) == 1
    assert dropped[0]["dropped_number"] == 302

    # Duplicate episode entries
    ep_entries = [
        {"id": "lesson-0201", "topic": "सरावन मईन्यात"},
        {"id": "lesson-0301", "topic": "कौतुकाची थाप"},
        {"id": "lesson-0302", "topic": "सरावन मईन्यात"},
    ]
    kept_eps, dropped_eps = deduplicate_episode_entries(ep_entries)
    assert [e["id"] for e in kept_eps] == ["lesson-0201", "lesson-0301"]
    assert kept_eps[0]["topic"] == "श्रावण महिन्यात"
    assert len(dropped_eps) == 1
    assert dropped_eps[0]["dropped_id"] == "lesson-0302"
