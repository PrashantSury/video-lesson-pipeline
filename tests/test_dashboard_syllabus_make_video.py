"""Planner syllabus card: Make video is offered only when a run can really start the lesson."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from vlp.config import Project
from vlp.dashboard.planner import Plan, PlanError
from vlp.lessons.exam_lesson import build_exam_lesson
from vlp.lessons.lesson import Lesson
from vlp.manifest import StateStore

REPO = Path(__file__).resolve().parents[1]
SERIES = "class4-scholarship-marathi"

TEACHER_TEMPLATE = {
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
}


@pytest.fixture()
def project(tmp_path: Path) -> Project:
    for name in ("content", "config", "sources"):
        if (REPO / name).is_dir():
            shutil.copytree(REPO / name, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__"))
    lessons = tmp_path / "content" / "lessons" / SERIES
    if lessons.exists():
        shutil.rmtree(lessons)
    project = Project(tmp_path)
    series = project.series(SERIES)
    folder = series.subject_dir / "templates"
    folder.mkdir(parents=True, exist_ok=True)
    # Synthetic teacher template used only to build a lesson that is not render-blocked.
    (folder / "st-2-2.syllabus-lesson.json").write_text(
        json.dumps(TEACHER_TEMPLATE, ensure_ascii=False), encoding="utf-8")
    assert build_exam_lesson(series, "st-2-2")["render_blocked"] is False
    return project


def _row(project: Project, episode: str = "st-2-2") -> dict:
    return {r["episode"]: r for r in Plan(project, SERIES).snapshot()["rows"]}[episode]


def _grouped_video(project: Project, episode: str = "st-2-2") -> dict:
    grouped = Plan(project, SERIES).snapshot()["grouped_videos"]
    for unit in grouped["syllabus_topics"]:
        for sub in unit["subtopics"]:
            for video in sub["videos"]:
                if video["episode"] == episode:
                    return video
    raise AssertionError(f"{episode} not in grouped videos")


def _set_state(project: Project, state: str) -> None:
    series = project.series(SERIES)
    sha = Lesson.load(series.lesson_path("st-2-2")).sha256()
    with StateStore(series.out_dir).open() as store:
        ep = store.episode("st-2-2")
        ep.data["state"] = state
        ep.data["render_provenance"] = {"tts_provider": "edge", "tts_providers": ["edge"], "preview_only": False}
        ep.data.setdefault("hashes", {})["lesson"] = sha


def test_built_ready_syllabus_lesson_still_offers_make_video(project: Project) -> None:
    row = _row(project)
    assert row["can_run"] is True
    info = row["syllabus_lesson"]
    assert info["lesson_built"] is True
    assert info["can_make_video"] is True
    assert info["video_reason"] == ""


def test_qa_passed_syllabus_video_disables_make_video_and_says_why(project: Project) -> None:
    _set_state(project, "qa_passed")
    row = _row(project)
    assert row["status"] == "qa_passed"
    assert row["display_status"] == "Needs approval"
    assert row["can_run"] is False
    info = row["syllabus_lesson"]
    assert info["lesson_built"] is True
    assert info["can_make_video"] is False
    assert info["video_reason"] == "Already passed QA with a real voice. It is waiting for your review."
    # The "Videos by syllabus" card reads the same row.
    assert _grouped_video(project)["syllabus_lesson"]["can_make_video"] is False
    plan = Plan(project, SERIES)
    with pytest.raises(PlanError, match="Nothing was started"):
        plan.change({"action": "run_selected", "rev": plan.rev, "episodes": json.dumps(["st-2-2"]), "voice": "edge"})


def test_approved_syllabus_video_keeps_its_existing_reason(project: Project) -> None:
    _set_state(project, "approved")
    row = _row(project)
    assert row["can_run"] is False
    info = row["syllabus_lesson"]
    assert info["can_make_video"] is False
    assert info["video_reason"] == "This lesson is approved or uploaded and is kept as it is."


def test_unbuilt_syllabus_lesson_keeps_build_first_reason(project: Project) -> None:
    row = _row(project, "st-2-3")
    info = row["syllabus_lesson"]
    assert info["lesson_built"] is False
    assert info["can_make_video"] is False
    assert info["video_reason"] == "Build the syllabus lesson first."
