"""Tests for IQ/Arithmetic notebook panel auto-routing and role-based voice prosody."""

from __future__ import annotations

from vlp.audio.audio import build_voice_prosody
from vlp.lessons import exam_lesson
from vlp.visuals.visual_asset_router import auto_notebook_panels


def _tpl(items: list[str]) -> dict[str, object]:
    return {
        "concept": {"heading": "मालिका", "points": ["फरक शोधा."], "explanation": "दोन लगतच्या संख्यांतील फरक पहा."},
        "examples": {"heading": "उदाहरणे", "items": items, "explanation": "नियम ओळखा."},
        "common_mistake": {"heading": "चूक", "points": ["फरक चुकवू नका."], "explanation": "तपासा."},
        "mcqs": [],
    }


def test_auto_routes_diff_table_and_answer_hero_for_iq_series() -> None:
    tpl = _tpl(["150, 125, 102, 81, 62, ?", "62 - 17 = 45"])
    panels = auto_notebook_panels(concept_family="iq_series", template=tpl, language="mr")
    assert panels["concept"]["kind"] == "diff_table"
    assert panels["concept"]["terms"] == ["150", "125", "102", "81", "62", "?"]
    assert panels["concept"]["diffs"] == ["-25", "-23", "-21", "-19"]
    assert panels["examples"]["kind"] == "answer_hero"
    assert panels["examples"]["answer"] == "45"

    lesson = exam_lesson.build_syllabus_concept_lesson(
        tpl,
        syllabus_row={"id": "2.1", "objective": "संख्या मालिका", "concept_family": "iq_series", "unit_weight": 10.0},
        source_inventory=[],
        language="mr",
        subject="iq",
    )
    by_stage = {s["stage"]: s for s in lesson["slides"]}
    assert by_stage["concept"]["visual_asset_plan"]["selected_source"] == "code_diagram"
    assert by_stage["concept"]["visual_asset_plan"]["render_spec"]["kind"] == "diff_table"
    assert by_stage["examples"]["visual_asset_plan"]["render_spec"]["kind"] == "answer_hero"


def test_auto_routes_corner_grid_for_factor_pairs() -> None:
    tpl = _tpl(["2 × 9, 9 × 2, 3 × 6, 6 × 3"])
    panels = auto_notebook_panels(concept_family="factors", template=tpl, language="mr")
    assert panels["concept"]["kind"] == "corner_grid"
    assert panels["concept"]["center"] == "18 ="
    assert len(panels["concept"]["items"]) == 4


def test_no_invented_panels_when_examples_lack_patterns() -> None:
    assert auto_notebook_panels(concept_family="iq_series", template=_tpl(["MISSING"]), language="mr") == {}
    assert auto_notebook_panels(concept_family="arithmetic", template=_tpl(["सामान्य सूचना"]), language="mr") == {}


def test_build_voice_prosody_varies_by_role_and_composes_policy() -> None:
    q_rate, q_pitch = build_voice_prosody("q", base_rate="+10%", base_pitch="+0Hz")
    ex_rate, ex_pitch = build_voice_prosody("ex", base_rate="+10%", base_pitch="+0Hz")
    ans_rate, ans_pitch = build_voice_prosody(
        "ans",
        base_rate="+10%",
        base_pitch="+0Hz",
        delivery_policy={"speech_rate_offset": "-5%"},
    )
    assert q_rate == "+11%" and q_pitch == "+2Hz"
    assert ex_rate == "+7%" and ex_pitch == "+0Hz"
    assert ans_rate == "+3%" and ans_pitch == "+3Hz"
