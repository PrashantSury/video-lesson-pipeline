"""Regression tests for Phase 4 fixes: Marathi comma-grouped numbers and DeliveryPolicy timers."""

from __future__ import annotations

from typing import Any

from vlp.audio.marathi_numbers import spell_digits
from vlp.lessons import exam_lesson


def test_spell_digits_handles_devanagari_and_indian_comma_grouping() -> None:
    assert spell_digits("४,५२७") == "चार हजार पाचशे सत्तावीस"
    assert spell_digits("4,527") == "चार हजार पाचशे सत्तावीस"
    assert spell_digits("4,52,789") == "चार लाख बावन्न हजार सातशे एकोणनव्वद"
    assert spell_digits("4, 5, 7") == "चार, पाच, सात"


def _sample_template(*, mcq_thinking_seconds: int | None = None) -> dict[str, Any]:
    mcq: dict[str, Any] = {
        "q": "4527 या संख्येत 5 ची स्थानिक किंमत किती?",
        "options": ["5", "50", "500", "5000"],
        "answer": 3,
        "method": "5 शतक स्थानी आहे.",
        "why_right": "5 शतक स्थानी असल्याने 500.",
        "why_wrong": {"1": "दर्शनी किंमत.", "2": "दशक.", "4": "हजार."},
    }
    if mcq_thinking_seconds is not None:
        mcq["thinking_seconds"] = mcq_thinking_seconds
    return {
        "concept": {
            "heading": "स्थानिक किंमत",
            "points": ["अंकाच्या स्थानावरून किंमत ठरते."],
            "explanation": "स्थान बदलले की किंमत बदलते.",
        },
        "examples": {
            "heading": "उदाहरणे",
            "items": ["३,६१८ → 3000 + 600 + 10 + 8"],
            "explanation": "विस्तारित मांडणी.",
        },
        "common_mistake": {
            "heading": "सामान्य चूक",
            "points": ["दर्शनी व स्थानिक किंमत वेगळ्या आहेत."],
            "explanation": "गोंधळ टाळा.",
        },
        "practice": {"items": ["४,५२७ → 4000 + 500 + 20 + 7"]},
        "mcqs": [mcq],
    }


def _build(style: str, *, mcq_thinking_seconds: int | None = None) -> dict[str, Any]:
    return exam_lesson.build_syllabus_concept_lesson(
        _sample_template(mcq_thinking_seconds=mcq_thinking_seconds),
        syllabus_row={
            "id": "1.3",
            "objective": "स्थानिक किंमत",
            "concept_family": "number_system",
            "unit_weight": 16.0,
            "exam": "msce-scholarship",
            "class_level": "class-4",
        },
        source_inventory=[],
        language="mr",
        subject="maths",
        teaching_style=style,
    )


def test_lesson_timers_follow_delivery_policy_and_preserve_override() -> None:
    wb = _build("whiteboard")
    qz = _build("quiz")

    wb_mcq = next(s for s in wb["slides"] if s["kind"] == "mcq")
    qz_mcq = next(s for s in qz["slides"] if s["kind"] == "mcq")
    wb_prac = next(s for s in wb["slides"] if s["stage"] == "practice")
    qz_prac = next(s for s in qz["slides"] if s["stage"] == "practice")

    assert wb_mcq["thinking_seconds"] == 3
    assert {"timer": 3} in wb_mcq["say"]
    assert {"timer": 3} in wb_prac["say"]

    assert qz_mcq["thinking_seconds"] == 6
    assert {"timer": 6} in qz_mcq["say"]
    assert {"timer": 6} in qz_prac["say"]

    # Spoken comma-grouped number must NOT split on comma.
    joined_prac_say = " ".join(x for x in wb_prac["say"] if isinstance(x, str))
    assert "चार हजार पाचशे सत्तावीस" in joined_prac_say
    assert "चार,पाचशे" not in joined_prac_say

    # Explicit per-MCQ thinking_seconds override still wins.
    ov = _build("whiteboard", mcq_thinking_seconds=9)
    ov_mcq = next(s for s in ov["slides"] if s["kind"] == "mcq")
    assert ov_mcq["thinking_seconds"] == 9
    assert {"timer": 9} in ov_mcq["say"]
