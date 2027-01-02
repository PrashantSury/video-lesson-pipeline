"""Runtime wiring of the six owner tasks into the Dashboard, generation and render paths."""

from __future__ import annotations

import json
import shutil
import threading
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from vlp.config import Project
from vlp.dashboard.app import create_server
from vlp.lessons.exam_lesson import build_exam_lesson, render_block_reason

REPO = Path(__file__).resolve().parents[1]


def _project(tmp_path: Path, *, with_series: bool) -> Project:
    (tmp_path / "config").mkdir()
    (tmp_path / "content" / "series").mkdir(parents=True)
    shutil.copytree(REPO / "sources", tmp_path / "sources")
    if with_series:
        shutil.copy(REPO / "content" / "series" / "class4-scholarship-marathi.yaml",
                    tmp_path / "content" / "series" / "class4-scholarship-marathi.yaml")
    return Project(tmp_path)


def _get(port: int, path: str) -> tuple[int, dict]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:  # type: ignore[attr-defined]
        return exc.code, json.loads(exc.read())


def test_dashboard_planner_creates_series_from_sources_and_returns_grouping(tmp_path: Path) -> None:
    import urllib.error  # noqa: F401

    project = _project(tmp_path, with_series=False)
    assert not list((tmp_path / "content" / "series").glob("*.yaml"))
    server = create_server(project, "", 0, ZoneInfo("Asia/Kolkata"))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        status, snap = _get(server.server_port, "/api/planner")
    finally:
        server.shutdown()
        server.server_close()
    assert status == 200, snap
    series = yaml.safe_load((tmp_path / "content" / "series" / f"{snap['series']}.yaml").read_text(encoding="utf-8"))
    st = [e for e in series["episodes"] if e.get("syllabus_objective_id")]
    assert len(st) == 28
    grouped = snap["grouped_videos"]
    assert grouped["hierarchy"] == ["msce-scholarship", "class-4", "paper-1", "marathi"]
    assert sum(len(u["subtopics"]) for u in grouped["syllabus_topics"]) == 28
    assert "source_files" in snap


def test_existing_class4_series_lists_28_subtopics_without_duplicate(tmp_path: Path) -> None:
    data = yaml.safe_load((REPO / "content" / "series" / "class4-scholarship-marathi.yaml").read_text(encoding="utf-8"))
    ids = [e["id"] for e in data["episodes"]]
    assert "lesson-0302" not in ids
    assert "st-2-1" in ids
    assert "lesson-0201" not in ids
    assert len(ids) == len(set(ids)) == 28
    assert len({e["syllabus_objective_id"] for e in data["episodes"]}) == 28
    assert len([e for e in data["episodes"] if e.get("syllabus_objective_id")]) == 28
    assert not any("सरावन" in str(e.get("topic")) for e in data["episodes"])


def test_generation_builds_syllabus_lesson_and_blocks_render_when_missing(unprepared_marathi_project: Project) -> None:
    project = unprepared_marathi_project
    series = project.series("class4-scholarship-marathi")
    result = build_exam_lesson(series, "st-2-2")
    assert result["syllabus_objective_id"] == "2.2"
    lesson = json.loads(series.lesson_path("st-2-2").read_text(encoding="utf-8"))
    assert lesson["meta"]["lesson_mode"] == "syllabus_concept"
    assert [s["stage"] for s in lesson["slides"]] == ["concept", "examples", "common_mistake"]
    assert lesson["meta"]["render_blocked"] is True
    assert "concept.explanation" in lesson["meta"]["missing_explanations"]
    assert render_block_reason(lesson)
    kinds = {i["kind"] for i in lesson["meta"]["source_inventory"]}
    assert {"syllabus", "textbook", "practice-papers", "previous-papers", "answer-keys", "teacher-template"} <= kinds
    assert render_block_reason({"meta": {"lesson_mode": "exam_prep"}}) is None


def test_teacher_template_lesson_is_valid_and_not_blocked(tmp_path: Path) -> None:
    from vlp.lessons.lesson import Lesson, validate

    project = _project(tmp_path, with_series=True)
    series = project.series("class4-scholarship-marathi")
    folder = series.subject_dir / "templates"
    folder.mkdir(parents=True, exist_ok=True)
    # Synthetic teacher template used only to check structure; not real teaching content.
    (folder / "st-2-2.syllabus-lesson.json").write_text(json.dumps({
        "concept": {"points": ["अ"], "explanation": "चाचणी स्पष्टीकरण"},
        "examples": {"items": ["अ - ब"], "explanation": "चाचणी उदाहरण"},
        "common_mistake": {"points": ["ब"], "explanation": "चाचणी चूक"},
        "mcqs": [{
            "q": "विरुद्धार्थी शब्द निवडा",
            "options": ["अ", "ब", "क", "ड"],
            "answer": 3,
            "paper_ref": "Synthetic Practice Paper Q1",
            "answer_verified": True,
            "verified_by": "teacher",
            "method": "चाचणी पद्धत",
            "why_right": "चाचणी कारण",
            "why_wrong": {"1": "चाचणी", "2": "चाचणी", "4": "चाचणी"},
        }],
    }, ensure_ascii=False), encoding="utf-8")
    result = build_exam_lesson(series, "st-2-2")
    assert result["render_blocked"] is False
    path = series.lesson_path("st-2-2")
    lesson = json.loads(path.read_text(encoding="utf-8"))
    mcq = lesson["slides"][3]
    assert mcq["options"] == ["अ", "ब", "क", "ड"]
    assert mcq["answer"] == 3
    assert render_block_reason(lesson) is None
    loaded = Lesson.load(path)
    errors = validate(loaded, {}, {"mr": "voice"})
    assert errors == [], errors
