"""Synthetic truth-preservation and render-fit checks for the Phase 2 style pair."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from vlp.audio.audio import resolve_delivery_pacing
from vlp.config import Project
from vlp.lessons.exam_lesson import build_syllabus_concept_lesson
from vlp.lessons.lesson import Lesson
from vlp.lessons.teaching_styles import TEACHING_STYLES
from vlp.render.compositor import Compositor


def _pilot_template() -> dict[str, Any]:
    return {
        "id": "synthetic-msce4-place-value-pilot",
        "title": "स्थानिक किंमत — कृत्रिम चाचणी",
        "concept_family": "number_system",
        "concept_complexity": "low",
        "concept": {
            "heading": "४,५२७ मधील स्थानिक किंमत",
            "points": [
                "४,५२७ मध्ये ४ हजारांच्या स्थानी आहे.",
                "५ शेकड्यांच्या स्थानी आहे.",
            ],
            "explanation": "५ शेकड्यांच्या स्थानी असल्यामुळे त्याची स्थानिक किंमत ५०० आहे.",
        },
        "examples": {
            "heading": "विस्तारित मांडणी",
            "items": ["४,५२७ = ४,००० + ५०० + २० + ७"],
            "explanation": "प्रत्येक अंकाचे स्थान पाहून त्याची किंमत लिहा.",
        },
        "common_mistake": {
            "heading": "दर्शनी आणि स्थानिक किंमत",
            "points": ["५ ची दर्शनी किंमत ५; स्थानिक किंमत ५००."],
            "explanation": "अंक बदलत नाही; त्याचे स्थान त्याची किंमत ठरवते.",
        },
        "mcqs": [
            {
                "q": "४,५२७ मध्ये ५ या अंकाची स्थानिक किंमत कोणती?",
                "options": ["५", "५०", "५००", "५,०००"],
                "answer": 3,
                "paper_ref": "SYNTHETIC-TEST-ONLY",
                "method": "५ हा शेकड्यांच्या स्थानी आहे.",
                "why_right": "५ शेकडे म्हणजे ५००.",
                "why_wrong": {
                    "1": "५ ही दर्शनी किंमत आहे.",
                    "2": "५० ही ५ दहाच्या स्थानी असण्याची किंमत आहे.",
                    "4": "५,००० ही ५ हजारांच्या स्थानी असण्याची किंमत आहे.",
                },
            },
            {
                "q": "४,५२७ ची योग्य विस्तारित मांडणी कोणती?",
                "options": [
                    "४,००० + ५०० + २० + ७",
                    "४,००० + ५० + २० + ७",
                    "४,००० + ५०० + २ + ७",
                    "४,००० + ५०० + २० + ७०",
                ],
                "answer": 1,
                "paper_ref": "SYNTHETIC-TEST-ONLY",
                "method": "हजार, शेकडे, दशके आणि एकक वेगवेगळे लिहा.",
                "why_right": "४,००० + ५०० + २० + ७ यांची बेरीज ४,५२७ आहे.",
                "why_wrong": {
                    "2": "५० ही शेकड्यांची किंमत नाही.",
                    "3": "२ ही दहाच्या स्थानी असलेली किंमत नाही.",
                    "4": "७ ही एककाची किंमत आहे, ७० नाही.",
                },
            },
        ],
    }


def _build(style_id: str) -> dict[str, Any]:
    return build_syllabus_concept_lesson(
        deepcopy(_pilot_template()),
        syllabus_row={
            "id": "synthetic-1.3",
            "objective": "चार अंकी संख्यांची स्थानिक किंमत",
            "topic": "संख्या",
            "unit_weight": 16.0,
            "concept_family": "number_system",
            "exam": "msce-scholarship",
            "class_level": "class-4",
        },
        source_inventory=[],
        language="mr",
        subject="mathematics",
        teaching_style=style_id,
    )


_TRUTH_FIELDS: dict[str, tuple[str, ...]] = {
    "concept": ("heading", "points", "body", "explanation"),
    "examples": ("heading", "points", "body", "explanation"),
    "common_mistake": ("heading", "points", "body", "explanation", "common_mistake"),
    "mcq": ("q", "options", "answer", "method", "why_right", "why_wrong"),
}


def _core_truth(lesson: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    truth: dict[str, list[dict[str, Any]]] = {}
    for slide in lesson["slides"]:
        stage = str(slide.get("stage") or "")
        fields = _TRUTH_FIELDS.get(stage)
        if fields is None:
            continue
        truth.setdefault(stage, []).append({key: slide[key] for key in fields if key in slide})
    return truth


def _render_and_assert_clean(data: dict[str, Any], path: Path) -> None:
    lesson = Lesson(path, data)
    compositor = Compositor(lesson, Project.find().style(), "chai_hybrid")
    timing = {"start": 0.0, "end": 10.0, "cues": {}, "timers": []}
    for index in range(len(lesson.slides)):
        built = compositor.build_slide(index, timing)
        frame = compositor.frame(built, 1.0)
        assert frame.size == (compositor.W, compositor.H)
    assert compositor.report.overflow == []
    assert compositor.report.missing_glyphs == {}


def test_whiteboard_and_quiz_keep_identical_truth_and_render_cleanly(tmp_path: Path) -> None:
    whiteboard = _build("whiteboard")
    quiz = _build("quiz")

    assert _core_truth(whiteboard) == _core_truth(quiz)
    assert [s["thinking_seconds"] for s in whiteboard["slides"] if s["kind"] == "mcq"] == [3, 3]
    assert [s["thinking_seconds"] for s in quiz["slides"] if s["kind"] == "mcq"] == [6, 6]
    assert [item["q"] for item in _core_truth(whiteboard)["mcq"]] == [
        item["q"] for item in _pilot_template()["mcqs"]
    ]
    assert [item["options"] for item in _core_truth(whiteboard)["mcq"]] == [
        item["options"] for item in _pilot_template()["mcqs"]
    ]

    whiteboard_concept = next(slide for slide in whiteboard["slides"] if slide["stage"] == "concept")
    quiz_concept = next(slide for slide in quiz["slides"] if slide["stage"] == "concept")
    whiteboard_diagram = whiteboard_concept["visual_asset_plan"]
    quiz_diagram = quiz_concept["visual_asset_plan"]
    for plan in (whiteboard_diagram, quiz_diagram):
        assert plan["selected_source"] == "code_diagram"
        assert plan["diagram"]["kind"] == "place_value"
        assert plan["render_spec"]["number"] == 4527
    assert whiteboard_diagram["diagram"] == quiz_diagram["diagram"]
    assert whiteboard_diagram["render_spec"] == quiz_diagram["render_spec"]

    whiteboard_meta = whiteboard["meta"]
    quiz_meta = quiz["meta"]
    assert whiteboard_meta["teaching_style_stage_order"] == list(TEACHING_STYLES["whiteboard"].stage_order)
    assert quiz_meta["teaching_style_stage_order"] == list(TEACHING_STYLES["quiz"].stage_order)
    assert whiteboard_meta["teaching_style_stage_order"] != quiz_meta["teaching_style_stage_order"]
    assert whiteboard_meta["delivery_policy"]["thinking_pause_sec"] == 3.0
    assert quiz_meta["delivery_policy"]["thinking_pause_sec"] == 6.0
    assert whiteboard_meta["delivery_policy"]["visual_role"] == "diagram_lead"
    assert quiz_meta["delivery_policy"]["visual_role"] == "minimal_prompt"
    assert whiteboard_meta["delivery_policy"]["reveal_mode"] == "step_by_step"
    assert quiz_meta["delivery_policy"]["reveal_mode"] == "prompt_then_reveal"

    whiteboard_pacing = resolve_delivery_pacing(whiteboard)
    quiz_pacing = resolve_delivery_pacing(quiz)
    assert whiteboard_pacing[0] == 3.0
    assert quiz_pacing[0] == 6.0
    assert whiteboard_pacing != quiz_pacing

    assert whiteboard["meta"]["render_blocked"] is True
    assert quiz["meta"]["render_blocked"] is True
    assert all(
        slide["answer_verification"]["status"] == "unverified"
        for lesson_data in (whiteboard, quiz)
        for slide in lesson_data["slides"]
        if slide["stage"] == "mcq"
    )
    _render_and_assert_clean(whiteboard, tmp_path / "whiteboard.json")
    _render_and_assert_clean(quiz, tmp_path / "quiz.json")
