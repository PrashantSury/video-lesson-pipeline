"""Integration tests for teaching-style delivery policy in visuals and audio."""

from __future__ import annotations

from typing import Any

from vlp.audio.audio import resolve_delivery_pacing
from vlp.lessons.teaching_styles import TEACHING_STYLES
from vlp.visuals.visual_asset_router import (
    SOURCE_CODE_DIAGRAM,
    SOURCE_CONTEXTUAL_LAYOUT,
    apply_visual_asset_selection,
)


def _policy(style_id: str) -> dict[str, Any]:
    return TEACHING_STYLES[style_id].delivery_policy.to_dict()


def test_visual_asset_plan_records_style_role_and_reveal_mode() -> None:
    whiteboard = {
        "id": "concept",
        "kind": "text",
        "section_id": "concept",
        "delivery_policy": _policy("whiteboard"),
    }
    quiz = {"id": "quiz", "kind": "mcq", "section_id": "mcq", "delivery_policy": _policy("quiz")}

    apply_visual_asset_selection(
        [whiteboard],
        template={},
        subject="mathematics",
        language="en",
    )
    apply_visual_asset_selection(
        [quiz],
        template={},
        subject="mathematics",
        language="en",
    )

    whiteboard_plan = whiteboard["visual_asset_plan"]
    quiz_plan = quiz["visual_asset_plan"]
    assert whiteboard_plan["visual_role"] == "diagram_lead"
    assert whiteboard_plan["reveal_mode"] == "step_by_step"
    assert "defer_visual_to_reveal" not in whiteboard_plan
    assert quiz_plan["visual_role"] == "minimal_prompt"
    assert quiz_plan["reveal_mode"] == "prompt_then_reveal"
    assert quiz_plan["defer_visual_to_reveal"] is True


def test_teacher_diagram_is_retained_and_wins_over_auto_number_system_diagram() -> None:
    slide = {"id": "concept", "kind": "text", "section_id": "concept"}
    template = {
        "concept": {
            "diagram": {
                "kind": "number_line",
                "title": "Teacher number line",
                "params": {"min_value": 0, "max_value": 10, "points": [{"value": 4}]},
            }
        },
        "examples": {"items": ["4527 = 4000 + 500 + 20 + 7"]},
    }

    apply_visual_asset_selection(
        [slide],
        template=template,
        subject="mathematics",
        language="en",
        concept_family="number_system",
        delivery_policy=_policy("whiteboard"),
    )

    plan = slide["visual_asset_plan"]
    assert plan["selected_source"] == SOURCE_CODE_DIAGRAM
    assert plan["diagram"]["kind"] == "number_line"


def test_minimal_prompt_defers_but_retains_a_verified_teacher_crop() -> None:
    slide = {"id": "quiz", "kind": "mcq", "section_id": "mcq"}
    template = {
        "textbook_crops": [{
            "asset_id": "teacher-crop",
            "source_id": "textbook.pdf",
            "page": 12,
            "state": "cropped",
            "verified": True,
            "rights_status": "permitted",
            "section_id": "mcq",
        }]
    }

    apply_visual_asset_selection(
        [slide],
        template=template,
        subject="mathematics",
        language="en",
        delivery_policy=_policy("quiz"),
    )

    plan = slide["visual_asset_plan"]
    assert plan["defer_visual_to_reveal"] is True
    assert plan["selected_source"] == "textbook_crop"
    assert plan["crop"]["asset_id"] == "teacher-crop"


def test_number_system_auto_diagram_remains_available_without_delivery_policy() -> None:
    slide = {"id": "concept", "kind": "text", "section_id": "concept"}
    template = {"examples": {"items": ["4527 = 4000 + 500 + 20 + 7"]}}

    apply_visual_asset_selection(
        [slide],
        template=template,
        subject="mathematics",
        language="en",
        concept_family="number_system",
    )

    plan = slide["visual_asset_plan"]
    assert plan["selected_source"] == SOURCE_CODE_DIAGRAM
    assert plan["diagram"]["kind"] == "place_value"
    assert plan["render_spec"]["number"] == 4527
    assert plan["selected_source"] != SOURCE_CONTEXTUAL_LAYOUT


def test_resolve_delivery_pacing_uses_style_values_and_safe_defaults() -> None:
    whiteboard = {"meta": {"delivery_policy": _policy("whiteboard")}}
    quiz = {"delivery_policy": _policy("quiz")}

    wb_pause, wb_rate = resolve_delivery_pacing(whiteboard, default_pause_sec=1.5, default_rate="+2%")
    quiz_pause, quiz_rate = resolve_delivery_pacing(quiz, default_pause_sec=1.5, default_rate="+2%")

    assert wb_pause == 3.0
    assert quiz_pause == 6.0
    assert (wb_pause, wb_rate) != (quiz_pause, quiz_rate)
    assert wb_rate == quiz_rate == "+2%"
    assert resolve_delivery_pacing({}, default_pause_sec=1.5, default_rate="-3%") == (1.5, "-3%")
