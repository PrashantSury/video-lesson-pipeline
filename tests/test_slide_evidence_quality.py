"""Tests for slide correctness & QA quality fixes (review surfacing, label truncation, why_steps variants)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from vlp.config import DEFAULT_STYLE
from vlp.lessons.lesson import Lesson
from vlp.qa import review as review_mod
from vlp.render.compositor import Compositor
from vlp.render.layouts import _truncate_single_line
from vlp.render.text import FontBook


def _synthetic_lesson(tmp_path: Path, slide: dict[str, Any], *, language: str = "en") -> Lesson:
    path = tmp_path / "ex01.json"
    data = {
        "id": "ex01",
        "title": "Reading",
        "language": language,
        "header": {"primary": "Reading"},
        "thumb": {"primary": "Reading"},
        "youtube": {"title": "Reading", "intro": "Practice", "tags": []},
        "slides": [slide],
    }
    return Lesson(path, data)


def test_review_surfaces_evidence_draft_review_and_readability(tmp_path: Path) -> None:
    slide = {
        "id": "s04-mcq-1",
        "kind": "mcq",
        "q": "Which statement is wrong?",
        "options": ["Option A", "Option B", "Option C"],
        "answer": 2,
        "why": "The passage contradicts option B.",
        "say": ["@q Which statement is wrong?", "@o1 A.", "@o2 B.", "@o3 C.", "~1t", "@ans B.", "@why Contradicted."],
        "provenance": {
            "evidence_draft": {
                "provider": "gemini",
                "model": "gemini-flash-lite-latest",
                "line_ids": ["L2", "L3"],
                "visual_type": "evidence_with_distractor",
                "teaching_explanation": "Bird recovered before soaked dal was given.",
            },
            "evidence_review": "Evidence crop is cropped and unverified. Check it in Sources.",
            "evidence_readability": "Evidence text is estimated at 16.69 px. The evidence text target is 28 px.",
        },
    }
    lesson = _synthetic_lesson(tmp_path, slide)
    result = review_mod.review(lesson, DEFAULT_STYLE, tmp_path, "chai_hybrid", tmp_path)
    kinds = {item["kind"]: item["detail"] for item in result.items}
    assert "evidence_draft" in kinds
    assert "L2, L3" in kinds["evidence_draft"]
    assert "gemini" in kinds["evidence_draft"]
    assert "evidence_with_distractor" in kinds["evidence_draft"]
    assert "evidence_review" in kinds
    assert "unverified" in kinds["evidence_review"]
    assert any("16.69 px" in w for w in result.warnings)


def test_truncate_single_line_adds_ellipsis_at_word_boundary() -> None:
    book = FontBook(DEFAULT_STYLE, "chai_hybrid")
    font = book.get(26, True)
    long_text = "Why (2) is wrong — The sparrow had already recovered long before any soaked dal was offered"
    short = _truncate_single_line(font, long_text, 420)
    assert short.endswith("…")
    assert len(short) < len(long_text)
    assert _truncate_single_line(font, "Why (2) is wrong — Sand", 800) == "Why (2) is wrong — Sand"


def test_build_slide_checks_all_why_steps_variants_for_overflow(tmp_path: Path) -> None:
    long_text = "word " * 160
    slide = {
        "id": "q1",
        "kind": "mcq",
        "q": "Choose one?",
        "options": ["One", "Two"],
        "answer": 1,
        "why_steps": [
            {"cue": "why1", "kind": "right", "label": "Right", "text": "Short explanation."},
            {"cue": "why2", "kind": "wrong", "option": 2, "label": "Wrong", "text": long_text.strip()},
        ],
        "say": ["@q Choose one?", "@o1 One.", "@o2 Two.", "@ans One.", "@why1 Short.", "@why2 Long."],
    }
    lesson = _synthetic_lesson(tmp_path, slide)
    comp = Compositor(lesson, DEFAULT_STYLE, "chai_hybrid")
    timing = {
        "start": 0.0,
        "end": 6.0,
        "cues": {"q": 0.0, "o1": 0.5, "o2": 1.0, "ans": 2.0, "why1": 2.5, "why2": 3.5},
        "timers": [],
    }
    built = comp.build_slide(0, timing)
    banner = next(e for e in built.elements if e.name == "ans")
    explanation = next(e for e in built.elements if e.name == "why")
    assert banner.until_cue == explanation.cue == "why1"
    assert explanation.y + explanation.image(0).height <= 1024
    assert any("why_step 1" in str(o.get("where")) for o in comp.report.overflow)
