"""Tests for the frozen DeliveryPolicy contract on TeachingStyle."""

from __future__ import annotations

from vlp.lessons.teaching_styles import (
    TEACHING_STYLES,
    DeliveryPolicy,
    list_teaching_styles,
    recommend_teaching_style,
    resolve_teaching_style,
)


def test_every_teaching_style_exposes_delivery_policy() -> None:
    expected_keys = {
        "thinking_pause_sec",
        "speech_rate_offset",
        "reveal_mode",
        "visual_role",
        "required_qa_checks",
    }
    for sid, style in TEACHING_STYLES.items():
        assert isinstance(style.delivery_policy, DeliveryPolicy), sid
        payload = style.to_dict()["delivery_policy"]
        assert set(payload.keys()) == expected_keys
        assert payload["thinking_pause_sec"] > 0

    listed = list_teaching_styles()
    assert listed
    assert all("delivery_policy" in item for item in listed)


def test_whiteboard_and_quiz_have_distinct_delivery_policies() -> None:
    wb = TEACHING_STYLES["whiteboard"].delivery_policy
    qz = TEACHING_STYLES["quiz"].delivery_policy
    assert qz.thinking_pause_sec > wb.thinking_pause_sec
    assert wb.visual_role == "diagram_lead"
    assert qz.visual_role == "minimal_prompt"
    assert wb.reveal_mode == "step_by_step"
    assert qz.reveal_mode == "prompt_then_reveal"


def test_recommend_and_resolve_accept_exam_and_class_with_fallback() -> None:
    rec = recommend_teaching_style(
        subject="maths",
        concept_family="number_system",
        language="mr",
        exam="msce-scholarship",
        class_level="class-4",
    )
    assert rec["recommended_style"] == "whiteboard"
    assert rec["exam"] == "msce-scholarship"
    assert rec["class_level"] == "class-4"
    assert rec["delivery_policy"]["visual_role"] == "diagram_lead"

    style_obj, meta = resolve_teaching_style("quiz", subject="maths", exam="msce-scholarship", class_level="class-4")
    assert style_obj.style_id == "quiz"
    assert meta["auto_selected"] is False
    assert meta["delivery_policy"]["thinking_pause_sec"] == 6.0
