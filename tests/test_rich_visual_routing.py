"""Tests for rich multi-slide number_system diagrams and non-duplicate examples callouts."""

from __future__ import annotations

from pathlib import Path

from vlp.config import Project
from vlp.lessons import exam_lesson
from vlp.lessons.lesson import Lesson
from vlp.render.compositor import Compositor


def test_number_system_generates_multi_slide_diagrams_and_no_duplicate_callout(tmp_path: Path) -> None:
    tpl = {
        "concept": {
            "heading": "पाच अंकांपर्यंतच्या संख्यांचे वाचन व लेखन",
            "points": ["अंक उजवीकडून डावीकडे गटात मोजावेत."],
            "explanation": "दशहजार आणि हजार एकत्र वाचा.",
        },
        "examples": {
            "heading": "उदाहरणे",
            "items": ["४५,२३१ ही संख्या अक्षरात लिहून दाखवा.", "पंचेचाळीस हजार दोनशे एकतीस असा गट करा."],
            "explanation": "हजार व शतक गट वेगळे केल्यास वाचन सोपे होते.",
        },
        "common_mistake": {
            "heading": "सामान्य चूक",
            "points": ["5 ची स्थानिक किंमत 5 नव्हे तर 500 आहे."],
            "explanation": "दर्शनी व स्थानिक किंमत वेगळ्या ठेवा.",
        },
        "mcqs": [],
    }
    data = exam_lesson.build_syllabus_concept_lesson(
        tpl,
        syllabus_row={
            "id": "1.2",
            "objective": "पाच अंकांपर्यंतच्या संख्यांचे वाचन व लेखन",
            "concept_family": "number_system",
            "unit_weight": 16.0,
            "exam": "msce-scholarship",
            "class_level": "class-4",
        },
        source_inventory=[],
        language="mr",
        subject="maths",
    )
    by_stage = {s["stage"]: s for s in data["slides"]}
    assert by_stage["concept"]["visual_asset_plan"]["selected_source"] == "code_diagram"
    assert by_stage["concept"]["visual_asset_plan"]["diagram"]["kind"] == "place_value"
    assert by_stage["examples"]["visual_asset_plan"]["selected_source"] == "code_diagram"
    assert by_stage["examples"]["visual_asset_plan"]["diagram"]["kind"] == "timeline"
    assert by_stage["common_mistake"]["visual_asset_plan"]["selected_source"] == "code_diagram"
    assert by_stage["common_mistake"]["visual_asset_plan"]["diagram"]["kind"] == "language_structure"

    # Callout on examples must not copy bullet #1 verbatim
    ex_callout = by_stage["examples"]["visual_intent"]["callout"]["body"]
    ex_first = by_stage["examples"]["body"][0]
    assert ex_callout != ex_first

    data.setdefault("labels", {}).setdefault("kinds", {})
    comp = Compositor(Lesson(tmp_path / "rich.json", data), Project.find().style(), "chai_hybrid")
    for idx in range(3):
        built0 = comp.build_slide(idx, {"start": 0, "end": 10, "cues": {}, "timers": []})
        cues = {el.cue: 0.0 for el in built0.elements if el.cue}
        built = comp.build_slide(idx, {"start": 0, "end": 10, "cues": cues, "timers": []})
        comp.frame(built, 6.0)
    assert not comp.report.overflow
    assert not comp.report.missing_glyphs
