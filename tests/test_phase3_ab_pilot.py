"""Phase 3 A/B pilot regression test verifying visual build, Devanagari safety, and policy separation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from vlp.audio.audio import resolve_delivery_pacing
from vlp.config import Project
from vlp.lessons import exam_lesson
from vlp.lessons.lesson import Lesson
from vlp.render.compositor import Compositor


def _pilot_template() -> dict[str, Any]:
    return {
        "id": "p3-msce4-place-value",
        "title": "दर्शनी किंमत, स्थानिक किंमत व विस्तारित मांडणी",
        "concept_family": "number_system",
        "concept": {
            "heading": "दर्शनी किंमत, स्थानिक किंमत व विस्तारित मांडणी",
            "points": [
                "दर्शनी किंमत म्हणजे तो अंक स्वतः असतो.",
                "स्थानिक किंमत अंकाच्या स्थानावरून ठरते.",
            ],
            "explanation": "स्थान बदलले की स्थानिक किंमत बदलते.",
        },
        "examples": {
            "heading": "उदाहरणे",
            "items": [
                "1. ४,५२७ = 4000 + 500 + 20 + 7",
                "2. ४२ मध्ये 4 दशक = 40, २४ मध्ये 4 एकक = 4",
            ],
            "explanation": "प्रत्येक अंकाचे स्थान पहा.",
        },
        "common_mistake": {
            "heading": "सामान्य चूक",
            "points": ["4527 मध्ये 5 ची स्थानिक किंमत 5 नव्हे तर 500 आहे."],
            "explanation": "दर्शनी व स्थानिक किंमत यात गोंधळ करू नका.",
        },
        "mcqs": [
            {
                "q": "4527 या संख्येत 5 या अंकाची स्थानिक किंमत किती?",
                "options": ["5", "50", "500", "5000"],
                "answer": 3,
                "method": "5 शतक स्थानी आहे, म्हणून 5 × 100 = 500.",
                "why_right": "5 शतक स्थानी असल्याने स्थानिक किंमत 500.",
                "why_wrong": {"1": "दर्शनी किंमत आहे.", "2": "दशक आहे.", "4": "हजार आहे."},
                "needs_review": True,
            }
        ],
    }


def _build(style: str) -> dict[str, Any]:
    return exam_lesson.build_syllabus_concept_lesson(
        _pilot_template(),
        syllabus_row={
            "id": "1.3",
            "objective": "दर्शनी किंमत, स्थानिक किंमत व विस्तारित मांडणी",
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


def test_phase3_ab_pilot_variants_render_cleanly_and_differ(tmp_path: Path) -> None:
    wb = _build("whiteboard")
    qz = _build("quiz")

    assert wb["meta"]["teaching_style_stage_order"] != qz["meta"]["teaching_style_stage_order"]
    assert resolve_delivery_pacing(wb) == (3.0, "+0%")
    assert resolve_delivery_pacing(qz) == (6.0, "+0%")

    for name, data in (("whiteboard", wb), ("quiz", qz)):
        data.setdefault("labels", {}).setdefault("kinds", {})
        comp = Compositor(Lesson(tmp_path / f"{name}.json", data), Project.find().style(), "chai_hybrid")
        for i in range(len(data["slides"])):
            built0 = comp.build_slide(i, {"start": 0, "end": 10, "cues": {}, "timers": []})
            cues = {el.cue: 0.0 for el in built0.elements if el.cue}
            built = comp.build_slide(i, {"start": 0, "end": 10, "cues": cues, "timers": []})
            comp.frame(built, 6.0)
        assert not comp.report.overflow, name
        assert not comp.report.missing_glyphs, name
