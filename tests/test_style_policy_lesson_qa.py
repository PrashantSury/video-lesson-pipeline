from unittest.mock import patch

import pytest

from vlp.lessons import teaching_styles
from vlp.lessons.exam_lesson import build_syllabus_concept_lesson
from vlp.qa.educational_qa import check_lesson_structure_and_explanations, evaluate_educational_qa


def build(style, row=None, template=None, series=None):
    return build_syllabus_concept_lesson(
        template or {}, syllabus_row={"id": "1", "objective": "Place value", **(row or {})},
        source_inventory=[], teaching_style=style, language="en", series_data=series,
    )


def test_policy_on_every_slide():
    policies = []
    for style in ("whiteboard", "quiz"):
        lesson = build(style)
        policy = lesson["meta"]["delivery_policy"]
        assert policy == teaching_styles.resolve_teaching_style(style)[0].delivery_policy.to_dict()
        assert lesson["slides"]
        assert all(s["delivery_policy"] == policy for s in lesson["slides"])
        policies.append(policy)
    assert policies[0] != policies[1]


@pytest.mark.parametrize("row,template,series,expected", [
    ({}, {}, {}, ("", "")),
    ({"exam": " MSCE ", "class_level": 4}, {"exam": "other"}, {}, ("MSCE", "4")),
    ({"exam": " "}, {"meta": {"exam": "NMMS"}}, {"class": 8}, ("NMMS", "8")),
    ({}, {"class": 7}, {"sources": {"exam": "MSCE", "class": 4}}, ("MSCE", "7")),
])
def test_context(row, template, series, expected):
    with patch.object(teaching_styles, "resolve_teaching_style", wraps=teaching_styles.resolve_teaching_style) as spy:
        build("auto", row, template, series)
    args = spy.call_args.kwargs
    assert (args["exam"], args["class_level"]) == expected


CHECKS = ("worked_example", "common_mistake", "mcq_walkthrough", "thinking_pause", "visual_anchor")


@pytest.mark.parametrize("pause", [None, 0, -1])
def test_reviews_do_not_block(pause):
    policy = {"required_qa_checks": CHECKS}
    if pause is not None:
        policy["thinking_pause_sec"] = pause
    lesson = {"meta": {"teaching_style": "quiz", "delivery_policy": policy}, "slides": []}
    findings = check_lesson_structure_and_explanations(lesson)
    assert {f.code for f in findings} == {"missing_" + check for check in CHECKS}
    assert all(f.severity == "review" for f in findings)
    report = evaluate_educational_qa(lesson=lesson)
    assert report.release_allowed and not report.blocking
    assert all(f in report.review for f in findings)


@pytest.mark.parametrize("source", ["code_diagram", "textbook_crop"])
def test_satisfied_checks_preserve_legacy_findings(source):
    lesson = {"slides": [
        {"stage": "examples", "visual_asset_plan": {"selected_source": source}},
        {"section_id": "common_mistake"}, {"kind": "mcq", "why": "MISSING"},
    ]}
    legacy = check_lesson_structure_and_explanations(lesson)
    assert legacy and all(f.severity == "blocking" for f in legacy)
    lesson["meta"] = {"delivery_policy": {"required_qa_checks": list(CHECKS), "thinking_pause_sec": 3}}
    assert check_lesson_structure_and_explanations(lesson) == legacy
