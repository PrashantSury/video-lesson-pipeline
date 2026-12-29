"""Sprint 10.7 acceptance tests: keyed MCQ, disputed question, drawing rubric without invented options."""

from __future__ import annotations

import pytest

from vlp.lessons.practice import PracticeItem, practice_coverage, select_practice


def test_compare_keyed_mcq_disputed_question_and_drawing_rubric():
    """Acceptance: compare keyed MCQ, disputed question, and drawing rubric with zero invented options."""
    mcq = PracticeItem(
        id="q-2026-01",
        fmt="mcq",
        topic="fractions",
        prompt="Which fraction equals one half?",
        source_kind="previous_year",
        answer_status="verified_key",
        answer=2,
        explanation="2 divided by 4 equals 1/2.",
        options=("1/3", "2/4", "3/5", "2/3"),
        difficulty="easy",
        weightage=5.0,
        exam_year=2026,
        provenance={"source": "msce/paper-1/2026-A.pdf", "page": 3},
    )
    disputed = PracticeItem(
        id="q-2026-02",
        fmt="mcq",
        topic="fractions",
        prompt="Ambiguous shaded-region question.",
        source_kind="previous_year",
        answer_status="disputed",
        answer=None,
        options=("A", "B", "C", "D"),
        exam_year=2026,
    )
    drawing = PracticeItem(
        id="draw-2026-01",
        fmt="drawing",
        topic="nature_composition",
        prompt="Draw a morning village scene with balanced foreground and background.",
        source_kind="previous_year",
        answer_status="rubric",
        rubric=("Proportion & composition", "Neat line work", "Appropriate colour harmony"),
        rubric_authority="needs_review",
        exam_year=2026,
    )
    math_sol = PracticeItem(
        id="math-01",
        fmt="math_solution",
        topic="geometry",
        prompt="Find the perimeter of a rectangle 6 cm by 4 cm.",
        source_kind="practice_set",
        answer_status="model_answer",
        answer="2 * (6 + 4) = 20 cm",
        rubric_authority="exam_authority",
        difficulty="medium",
    )

    rec_mcq = mcq.to_record()
    assert rec_mcq["answer_withheld"] is False
    assert rec_mcq["answer"] == 2
    assert rec_mcq["needs_review"] is False
    assert len(rec_mcq["options"]) == 4

    rec_disp = disputed.to_record()
    assert rec_disp["answer_withheld"] is True
    assert rec_disp["answer"] is None
    assert rec_disp["needs_review"] is True

    rec_draw = drawing.to_record()
    assert rec_draw["options"] == []  # zero invented options
    assert rec_draw["answer_withheld"] is False
    assert rec_draw["rubric_authority"] == "needs_review"
    assert rec_draw["needs_review"] is True
    assert len(rec_draw["rubric"]) == 3

    rec_math = math_sol.to_record()
    assert rec_math["options"] == []
    assert rec_math["needs_review"] is False

    cov = practice_coverage([mcq, disputed, drawing, math_sol])
    assert cov["total"] == 4
    assert cov["verified"] == 1
    assert cov["disputed"] == 1
    assert cov["needs_review"] == 2
    assert cov["by_format"] == {"mcq": 2, "drawing": 1, "math_solution": 1}

    only_answerable = select_practice([mcq, disputed, drawing, math_sol], include_withheld=False)
    assert {i.id for i in only_answerable} == {"q-2026-01", "draw-2026-01", "math-01"}


def test_validation_rejects_invented_options_and_leaked_disputed_answers():
    bad_drawing = PracticeItem(
        id="d1", fmt="drawing", topic="art", prompt="Draw a leaf.",
        answer_status="rubric", rubric=("Lines",), options=("A", "B"),
    )
    with pytest.raises(ValueError, match="must not include invented MCQ options"):
        bad_drawing.to_record()

    bad_disputed = PracticeItem(
        id="q1", fmt="mcq", topic="maths", prompt="2+2?",
        answer_status="disputed", answer=4, options=("2", "4"),
    )
    with pytest.raises(ValueError, match="must withhold its answer"):
        bad_disputed.to_record()

    bad_mcq = PracticeItem(
        id="q2", fmt="mcq", topic="maths", prompt="2+2?",
        answer_status="missing", options=("4",),
    )
    with pytest.raises(ValueError, match="at least 2 real options"):
        bad_mcq.to_record()
