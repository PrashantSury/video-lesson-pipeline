"""Tests for series-agnostic number_system place_value diagrams, 6-digit rendering, and warnings."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from vlp.config import Project
from vlp.lessons import exam_lesson
from vlp.lessons.lesson import Lesson
from vlp.render.asset_plan import apply_visual_asset_plan
from vlp.render.compositor import Compositor
from vlp.render.layouts import Element
from vlp.visuals.visual_asset_router import auto_concept_diagrams


def _make_template(items: list[str], *, diagram: dict[str, Any] | None = None) -> dict[str, Any]:
    concept: dict[str, Any] = {
        "heading": "स्थानिक किंमत",
        "points": ["प्रत्येक अंकाचे स्थान वेगळे असते."],
        "explanation": "अंकांच्या स्थानावरून किंमत ठरते.",
    }
    if diagram is not None:
        concept["diagram"] = diagram
    return {
        "concept": concept,
        "examples": {
            "heading": "उदाहरणे",
            "items": items,
            "explanation": "उदाहरणावरून समजून घ्या.",
        },
        "common_mistake": {
            "heading": "सामान्य चूक",
            "points": ["दर्शनी व स्थानिक किंमत यातील फरक लक्षात ठेवा."],
            "explanation": "चूक टाळा.",
        },
        "mcqs": [],
    }


def _build_lesson(
    items: list[str],
    *,
    language: str = "mr",
    subject: str = "maths",
    concept_family: str = "number_system",
    diagram: dict[str, Any] | None = None,
    diagrams_map: dict[str, Any] | None = None,
) -> dict[str, Any]:
    tpl = _make_template(items, diagram=diagram)
    if diagrams_map is not None:
        tpl["diagrams"] = diagrams_map
    return exam_lesson.build_syllabus_concept_lesson(
        tpl,
        syllabus_row={
            "id": "1.3",
            "objective": "Place value and expanded form",
            "concept_family": concept_family,
            "unit_weight": 16.0,
        },
        source_inventory=[],
        language=language,
        subject=subject,
    )


def test_number_system_auto_selects_place_value_mr_ascii_and_devanagari() -> None:
    lesson_ascii = _build_lesson(["1. 4527 = 4000 + 500 + 20 + 7"], language="mr")
    slide_ascii = next(s for s in lesson_ascii["slides"] if s["id"] == "s01-concept")
    plan_ascii = slide_ascii["visual_asset_plan"]
    assert plan_ascii["selected_source"] == "code_diagram"
    assert plan_ascii["diagram"]["kind"] == "place_value"
    assert plan_ascii["render_spec"]["number"] == 4527
    assert plan_ascii["render_spec"]["language"] == "mr"
    assert not any(f["code"] == "missing_math_diagram" for f in lesson_ascii["meta"]["educational_qa_findings"])

    lesson_dev = _build_lesson(["(2) ४,५२७ ची विस्तारित मांडणी करा."], language="mr")
    slide_dev = next(s for s in lesson_dev["slides"] if s["id"] == "s01-concept")
    assert slide_dev["visual_asset_plan"]["selected_source"] == "code_diagram"
    assert slide_dev["visual_asset_plan"]["render_spec"]["number"] == 4527


def test_number_system_auto_selects_place_value_en_future_series() -> None:
    lesson = _build_lesson(["2. Expand 3,814 into place values."], language="en", subject="mathematics")
    slide = next(s for s in lesson["slides"] if s["id"] == "s01-concept")
    plan = slide["visual_asset_plan"]
    assert plan["selected_source"] == "code_diagram"
    assert plan["render_spec"]["number"] == 3814
    assert plan["render_spec"]["language"] == "en"
    assert "Place Value: 3814" in plan["render_spec"]["title"]


def test_number_system_no_suitable_number_emits_no_diagram_and_review_warning() -> None:
    for items in ([], ["MISSING"], ["1. एकक म्हणजे काय?"], ["2) केवळ शब्द उदाहरण"]):
        assert auto_concept_diagrams(
            concept_family="number_system",
            template=_make_template(items),
            language="mr",
        ) == {}

    lesson = _build_lesson(["1. एकक म्हणजे काय?"], language="mr", subject="maths")
    slide = next(s for s in lesson["slides"] if s["id"] == "s01-concept")
    assert slide["visual_asset_plan"]["selected_source"] == "contextual_layout"
    findings = lesson["meta"]["educational_qa_findings"]
    missing = [f for f in findings if f["code"] == "missing_math_diagram"]
    assert len(missing) == 1
    assert missing[0]["severity"] == "review"


def test_teacher_supplied_diagram_overrides_auto_number_system() -> None:
    teacher_spec = {
        "kind": "number_line",
        "title": "संख्या रेषा",
        "params": {"min_value": 0, "max_value": 100, "points": [{"value": 25}, {"value": 75}]},
    }
    lesson = _build_lesson(
        ["4527 = 4000 + 500 + 20 + 7"],
        language="mr",
        diagram=teacher_spec,
    )
    slide = next(s for s in lesson["slides"] if s["id"] == "s01-concept")
    assert slide["visual_asset_plan"]["selected_source"] == "code_diagram"
    assert slide["visual_asset_plan"]["diagram"]["kind"] == "number_line"


@pytest.mark.parametrize("lang", ["mr", "en"])
def test_place_value_six_digit_boundary_renders_without_overflow(tmp_path: Path, lang: str) -> None:
    data = _build_lesson(["4,52,789"], language=lang, subject="maths")
    data.setdefault("labels", {}).setdefault("kinds", {})
    compositor = Compositor(Lesson(tmp_path / f"pv6-{lang}.json", data), Project.find().style(), "chai_hybrid")
    scene = compositor.build_slide(0, {"start": 0, "end": 6, "cues": {"b1": 0}, "timers": []})
    names = {el.name for el in scene.elements}
    assert "v2-diagram" in names or "vap-code-diagram" in names
    assert not compositor.report.overflow


def test_asset_plan_logs_warning_when_diagram_dropped_for_fit(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    data = _build_lesson(["4527"], language="mr", subject="maths")
    data.setdefault("labels", {}).setdefault("kinds", {})
    compositor = Compositor(Lesson(tmp_path / "fit.json", data), Project.find().style(), "chai_hybrid")
    slide = {
        "id": "s01-concept",
        "visual_asset_plan": {
            "selected_source": "code_diagram",
            "render_spec": {"kind": "place_value", "number": 4527, "language": "mr"},
        },
    }
    blocker_img = Image.new("RGBA", (1500, 500), (0, 0, 0, 0))
    blocker = Element("body-blocker", None, 100.0, 300.0, lambda _v: blocker_img, anim=False)

    with caplog.at_level(logging.WARNING, logger="vlp.render.asset_plan"):
        out = apply_visual_asset_plan(slide, [blocker], compositor.ctx, tmp_path / "fit.json")

    assert out == [blocker]
    assert any("does not fit" in rec.message and "s01-concept" in rec.message for rec in caplog.records)
