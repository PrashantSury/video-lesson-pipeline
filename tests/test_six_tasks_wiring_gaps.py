"""Wiring gaps found in the review of the six owner tasks."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from vlp.config import Project
from vlp.dashboard import generation_worker
from vlp.dashboard.generation_jobs import GenerationStore
from vlp.dashboard.lesson_form import manual_scaffold_slides
from vlp.dashboard.planner import Plan, PlannerPage
from vlp.pipeline import Pipeline

REPO = Path(__file__).resolve().parents[1]
SERIES = "class4-scholarship-marathi"


def _project(tmp_path: Path, *, textbook: bool = False) -> Project:
    (tmp_path / "config").mkdir()
    (tmp_path / "content" / "series").mkdir(parents=True)
    shutil.copytree(REPO / "sources", tmp_path / "sources")
    shutil.copy(REPO / "content" / "series" / f"{SERIES}.yaml", tmp_path / "content" / "series" / f"{SERIES}.yaml")
    if not textbook:
        books = tmp_path / "sources" / "boards"
        for pdf in books.rglob("*.pdf"):
            pdf.unlink()
    return Project(tmp_path)


def _lesson(project: Project, episode: str) -> dict:
    return json.loads(project.series(SERIES).lesson_path(episode).read_text(encoding="utf-8"))


def _manual_draft(project: Project, episode: str) -> None:
    path = project.series(SERIES).lesson_path(episode)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "id": episode, "title": "t", "language": "mr", "youtube": {"title": "t", "intro": "TODO"},
        "meta": {"status": "draft", "generated_by": "manual"}, "slides": manual_scaffold_slides("t"),
    }, ensure_ascii=False), encoding="utf-8")


def test_cli_script_builds_syllabus_lesson_not_empty_manual_draft(unprepared_marathi_project: Project) -> None:
    project = unprepared_marathi_project
    message = Pipeline(project.series(SERIES)).script("st-2-2", None, offline=True)
    lesson = _lesson(project, "st-2-2")
    assert lesson["meta"]["lesson_mode"] == "syllabus_concept"
    assert [s["stage"] for s in lesson["slides"]][:3] == ["concept", "examples", "common_mistake"]
    assert lesson["meta"]["render_blocked"] is True
    assert "MISSING teacher explanation" in message


def test_cli_script_replaces_untouched_manual_draft_for_subtopic(tmp_path: Path) -> None:
    project = _project(tmp_path)
    _manual_draft(project, "st-2-2")
    Pipeline(project.series(SERIES)).script("st-2-2", "manual", offline=True)
    assert _lesson(project, "st-2-2")["meta"]["lesson_mode"] == "syllabus_concept"


@pytest.mark.parametrize("provider", ["manual", "template", "textbook"])
def test_dashboard_generation_uses_syllabus_builder_without_textbook(tmp_path: Path, provider: str) -> None:
    from vlp.lessons import textbook_lesson

    project = _project(tmp_path)
    series = project.series(SERIES)
    assert not textbook_lesson.has_textbook(series)
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    job = store.create(SERIES, ["st-2-3"], provider, "script")
    generation_worker.process(project, job["id"])
    lesson = _lesson(project, "st-2-3")
    assert lesson["meta"]["lesson_mode"] == "syllabus_concept"
    assert lesson["meta"]["generated_by"] == "syllabus_concept"


def test_dashboard_generation_replaces_untouched_manual_draft(tmp_path: Path) -> None:
    project = _project(tmp_path)
    _manual_draft(project, "st-2-4")
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    job = store.create(SERIES, ["st-2-4"], "manual", "script")
    generation_worker.process(project, job["id"])
    assert _lesson(project, "st-2-4")["meta"]["lesson_mode"] == "syllabus_concept"


def _rows(project: Project) -> list[dict]:
    snap = Plan(project, SERIES).snapshot(PlannerPage.parse({"size": ["100"]}))
    return snap["rows"], snap


def test_planner_labels_blocked_subtopics_and_lists_subtopics_first(unprepared_marathi_project: Project) -> None:
    import pymupdf

    project = unprepared_marathi_project
    book = project.root / "sources/boards/balbharati/class-4/marathi/marathi/401060001.pdf"
    book.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), "Synthetic textbook without teacher explanations.")
        doc.save(book)
    Pipeline(project.series(SERIES)).script("st-2-2", None, offline=True)
    rows, snap = _rows(project)
    by_id = {r["episode"]: r for r in rows}
    assert by_id["st-2-2"]["display_status"] == "Needs teacher explanation"
    for r in rows:
        if r["episode"].startswith("st-"):
            assert r["display_status"] != "Ready (from textbook)"
            assert r["display_status"] != "Ready to render"
    ids = [r["episode"] for r in sorted(rows, key=lambda r: r["position"])]
    assert ids[0] == "st-1-1"
    assert ids[-1] == "st-4"
    assert len(set(ids)) == len(ids) == 28
    weights = {u["unit"]: u["unit_weight"] for u in snap["grouped_videos"]["syllabus_topics"]}
    assert weights == {"आकलन": 24.0, "शब्दसंपत्ती": 40.0, "कार्यात्मक व्याकरण": 32.0,
                       "भाषाविषयक सामान्यज्ञान": 4.0}


def test_series_sync_keeps_syllabus_subtopics_first(unprepared_marathi_project: Project) -> None:
    from vlp.dashboard.series_setup import sync_series_syllabus_episodes

    project = unprepared_marathi_project
    path = project.root / "content" / "series" / f"{SERIES}.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    syl = [e for e in data["episodes"] if e.get("syllabus_objective_id")]
    other = [{"id": "lesson-01", "topic": "Extra reading"}]
    data["episodes"] = other + syl
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    sync_series_syllabus_episodes(project, SERIES, prune_non_syllabus=False)
    ids = [e["id"] for e in yaml.safe_load(path.read_text(encoding="utf-8"))["episodes"]]
    assert ids[0] == "st-1-1"
    assert ids.index("st-4") < ids.index("lesson-01")
    sync_series_syllabus_episodes(project, SERIES)
    current = yaml.safe_load(path.read_text(encoding="utf-8"))["episodes"]
    assert [e["id"] for e in current] == [e["id"] for e in syl]


@pytest.mark.skipif(
    not (REPO / "sources/msce-scholarship/class-4/paper-1/marathi/syllabus/"
         "pse-std4-marathi-medium-first-language-syllabus.pdf").is_file(),
    reason="source PDFs are not on this machine",
)
def test_source_list_records_real_pages_for_2_2(tmp_path: Path) -> None:
    from vlp.lessons.exam_lesson import build_exam_lesson

    project = _project(tmp_path, textbook=True)
    build_exam_lesson(project.series(SERIES), "st-2-2")
    inv = {i["kind"]: i for i in _lesson(project, "st-2-2")["meta"]["source_inventory"]}
    assert inv["syllabus"]["page"] == "1"
    assert inv["previous-papers"]["page"] == "3"
    if inv["textbook"]["status"] == "FOUND":
        assert "16" in inv["textbook"]["page"].split(", ")
    assert inv["practice-papers"]["page"] == "MISSING"
