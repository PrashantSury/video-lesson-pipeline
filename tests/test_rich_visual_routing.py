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
    assert by_stage["common_mistake"]["visual_asset_plan"]["diagram"]["kind"] == "timeline"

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


def test_objective_repair_keeps_authored_fields_and_uses_distinct_practice() -> None:
    from typing import Any

    from vlp.lessons.lesson_prep import refine_objective
    from vlp.qa.educational_qa import duplicate_teaching_stages

    record: dict[str, Any] = {
        "template": {"concept": {"points": ["Teacher correction"]}},
        "field_statuses": {"concept.points": "TEACHER_SUPPLIED"},
        "syllabus_row": {"objective": "मोठ्यात मोठी व लहानात लहान संख्या"},
    }
    refine_objective(record, "maths", "mr")
    tpl = record["template"]
    assert tpl["concept"]["points"] == ["Teacher correction"]
    assert "२०६८" in tpl["examples"]["items"][1]
    assert not set(tpl["practice"]["items"]).intersection(tpl["examples"]["items"])
    lesson = {"slides": [{"stage": "examples", "body": tpl["examples"]["items"]}]}
    peer = {"slides": [{"stage": "examples", "body": [*tpl["examples"]["items"], "."]}]}
    assert duplicate_teaching_stages(lesson, peer) == ["examples"]
    assert not duplicate_teaching_stages(lesson, {"slides": []})


def test_iq_fallback_diagrams_and_answer_reveals() -> None:
    from typing import Any

    from vlp.lessons.lesson_prep import refine_objective

    for family, title in (("series_completion", "संख्यामालिका"), ("classification_odd_one_out", "आकृत्या"),
                          ("comprehension_following_instructions", "जोडाक्षरे")):
        record: dict[str, Any] = {"template": {}, "concept_family": family, "syllabus_row": {"objective": title}}
        refine_objective(record, "iq", "mr")
        tpl = record["template"]
        assert tpl["examples"]["diagram"]["params"]
        prompt, answer = tpl["practice"]["items"][0].split("→")
        assert answer and all(not example.startswith(prompt) for example in tpl["examples"]["items"])


def test_english_voices_and_legacy_scaffolding() -> None:
    import re

    from vlp.audio.tts import voice_for

    for grade in (4, 7):
        series = Project.find().series(f"msce-scholarship-class-{grade}-paper-2-english")
        assert series.language == "en"
        assert voice_for(series.style()["voices"], series.language, {}).voice
        data = exam_lesson.build_syllabus_concept_lesson(
            {"concept": {"points": ["Letters have names."], "explanation": "Listen to the first sound."},
             "examples": {"items": ["प्रश्न/उदाहरण → पायरी/पुरावा → उत्तर: Sun starts with S."],
                          "explanation": "Say sun."},
             "common_mistake": {"points": ["Name and sound differ."], "explanation": "Listen again."}},
            syllabus_row={"id": "a", "objective": "Letter sounds"}, series_data=series.data,
            language="en", subject="english", source_inventory=[],
        )
        examples = next(s for s in data["slides"] if s["stage"] == "examples")
        assert examples["body"] == ["Sun starts with S."]
        assert not re.search("[ऀ-ॿ]", str(examples["say"]))
