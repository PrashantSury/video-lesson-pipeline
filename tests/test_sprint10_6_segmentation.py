"""Sprint 10.6 acceptance tests: objective-based segmentation, zero omissions, and timed prompts."""

from __future__ import annotations

from vlp.lessons import teaching
from vlp.lessons.lesson_segmentation import (
    INTERACTIVITY_MODE,
    TARGET_MAX_SECONDS,
    estimate_slide_seconds,
    segment_lesson_slides,
)


def _spoken(n_words: int, *, timer: int = 0) -> list[dict]:
    phrase = " ".join(["word"] * n_words)
    say: list[dict] = [{"t": phrase}]
    if timer:
        say.append({"timer": timer})
    return say


def test_long_topic_splits_by_objective_with_zero_omissions_and_recap():
    """Acceptance: long topic (> 6 min) splits into multiple parts preserving every slide, prompt, and recap."""
    slides = [
        {"kind": "hook", "id": "hook", "title": "Fractions", "say": _spoken(20)},
        {
            "kind": "text", "id": "s1", "content_id": "c1", "objective_refs": ["obj-1"],
            "body": ["Intro to halves"], "say": _spoken(260),
        },
        {
            "kind": "steps", "id": "s2", "content_id": "c2", "objective_refs": ["obj-1"],
            "rows": [{"t": "Divide into 2 equal parts"}], "say": _spoken(200),
        },
        {
            "kind": "mcq", "id": "s3", "content_id": "c3", "objective_refs": ["obj-2"],
            "q": "What is half of 8?", "options": ["2", "4"], "answer": 2,
            "say": _spoken(260, timer=6),
        },
        {
            "kind": "recap", "id": "recap", "heading": "Summary",
            "points": ["Equal parts make fractions"], "say": _spoken(20),
        },
    ]
    lesson = {"id": "fractions", "title": "Fractions", "meta": {"generated_by": "exam_prep"}, "slides": slides}

    plan = segment_lesson_slides(lesson)
    assert plan["split"] is True
    assert plan["part_count"] == 2
    assert plan["interactivity_mode"] == INTERACTIVITY_MODE
    assert plan["total_estimated_seconds"] > TARGET_MAX_SECONDS

    # Every original teaching slide appears in exactly one output part (zero omissions).
    seen_cids = [
        s["content_id"]
        for part in plan["parts"]
        for s in part["slides"]
        if s.get("content_id")
    ]
    assert seen_cids == ["c1", "c2", "c3"]

    # Every part has hook intro, recap, layout classification, and objective coverage.
    assert plan["parts"][0]["meta"]["coverage_objectives"] == ["obj-1"]
    assert plan["parts"][1]["meta"]["coverage_objectives"] == ["obj-2"]
    for part in plan["parts"]:
        assert part["slides"][0]["kind"] == "hook"
        assert part["slides"][-1]["kind"] == "recap"
        assert part["meta"]["interactivity_mode"] == "timed_prompts_and_reveals"
    assert plan["parts"][0]["slides"][1]["layout_family"] == teaching.CLASSROOM
    assert plan["parts"][0]["slides"][2]["layout_family"] == teaching.BOARD
    assert plan["parts"][1]["slides"][1]["layout_family"] == teaching.CHALLENGE
    assert {"timer": 6} in plan["parts"][1]["slides"][1]["say"]


def test_short_complete_topic_is_not_padded():
    lesson = {
        "id": "poem",
        "title": "Short Poem",
        "slides": [
            {"kind": "hook", "id": "hook", "title": "Short Poem", "say": _spoken(10)},
            {"kind": "text", "id": "s1", "content_id": "p1", "body": ["Line one"], "say": _spoken(30)},
            {"kind": "recap", "id": "recap", "heading": "Recap", "points": ["Done"], "say": _spoken(10)},
        ],
    }
    plan = segment_lesson_slides(lesson)
    assert plan["split"] is False
    assert plan["part_count"] == 1
    assert plan["duration_exception"] == "short_complete"
    assert len(plan["parts"][0]["slides"]) == 3


def test_estimate_slide_seconds_counts_timers():
    without = estimate_slide_seconds({"kind": "mcq", "say": _spoken(21)})
    with_timer = estimate_slide_seconds({"kind": "mcq", "say": _spoken(21, timer=6)})
    assert round(with_timer - without, 2) == 6.0
