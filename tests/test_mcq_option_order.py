"""Regression tests for Task 1: preserve printed MCQ option order and remove 1,2,3,4 rotation."""

from __future__ import annotations

from pathlib import Path

from vlp.lessons import exam_lesson, exam_outline, exam_profiles
from vlp.lessons.exam_outline import Chapter, VerifiedQuestion, build_outline, order_generated_options

SOURCES_ROOT = Path(__file__).resolve().parents[1] / "sources"


def _sample_chapter() -> Chapter:
    text = (
        "३. शब्दसंग्रह\n"
        "आनंद आणि सूर्य आणि पाणी यांवर आधारित पाठ आहे.\n"
        "शब्दार्थ\n"
        "आनंद – हर्ष.\n"
        "सूर्य – रवी.\n"
        "पाणी – जल.\n"
        "घर – सदन.\n"
        "झाड – वृक्ष.\n"
        "फूल – सुमन.\n"
        "नदी – सरिता.\n"
        "पक्षी – खग.\n"
    )
    return Chapter(
        lesson_id="lesson-test-01",
        title="शब्दसंग्रह",
        pages=[(1, text)],
        printed_offset=0,
        language="marathi",
        source_document_id="doc-test",
        source_path="sources/msce-scholarship/class-4/paper-1/marathi/books/test.pdf",
        source_checksum="abc123",
    )


def test_verified_past_paper_mcqs_preserve_printed_option_order_and_narration() -> None:
    """Printed past-paper options must keep exact order and answer mapping without rotation."""
    exam = exam_profiles.load_exam_profile(SOURCES_ROOT, "msce-scholarship", "class-4")
    subject = exam_profiles.load_subject_profile(SOURCES_ROOT, "marathi", language="marathi")
    chapter = _sample_chapter()

    verified = [
        VerifiedQuestion(
            key="2024-set-a",
            q=1,
            prompt="आनंद आणि हर्ष यांचा समानार्थी शब्दसंग्रह कोणता?",
            options=["दुःख", "राग", "हर्ष", "भीती"],
            answer=[3],
            source="answer-keys/2024.yaml",
            question_source="previous-papers/2024.pdf",
        ),
        VerifiedQuestion(
            key="2024-set-a",
            q=2,
            prompt="सूर्य आणि रवी यांचा समानार्थी शब्दसंग्रह कोणता?",
            options=["चंद्र", "तारा", "रवी", "आकाश"],
            answer=[3],
            source="answer-keys/2024.yaml",
            question_source="previous-papers/2024.pdf",
        ),
        VerifiedQuestion(
            key="2024-set-a",
            q=3,
            prompt="पाणी आणि जल यांचा समानार्थी शब्दसंग्रह कोणता?",
            options=["अग्नी", "वारा", "जल", "माती"],
            answer=[3],
            source="answer-keys/2024.yaml",
            question_source="previous-papers/2024.pdf",
        ),
    ]

    outline = build_outline(chapter, exam, subject, "marathi", verified=verified)
    mcq_section = next(s for s in outline.sections if s.id == "practice_mcqs")
    official_items = [it for it in mcq_section.items if it.extra.get("origin") == "answer key"]
    assert len(official_items) == 2

    for item, orig in zip(official_items, verified[:2], strict=True):
        rendered_opts = [ln.split(") ", 1)[1] for ln in item.lines[1:]]
        assert rendered_opts == orig.options
        assert item.extra["answer"] == orig.answer
        assert item.extra["answer_text"] == [orig.options[orig.answer[0] - 1]]

        slide, *_ = exam_lesson._convert_mcq_slide(item, "mr", thinking_seconds=5)
        assert slide["options"] == orig.options
        assert slide["answer"] == orig.answer[0]
        assert slide["answer_text"] == [orig.options[orig.answer[0] - 1]]
        say_lines = [s for s in slide["say"] if isinstance(s, str)]
        for idx, opt_text in enumerate(orig.options, 1):
            assert any(line.startswith(f"@o{idx} ") and opt_text in line for line in say_lines)
        assert any(
            line.startswith("@ans ") and orig.options[orig.answer[0] - 1] in line
            for line in say_lines
        )


def test_generated_mcqs_do_not_force_1_2_3_4_rotation() -> None:
    """Auto-generated vocab/arithmetic/comprehension MCQs must not sequentially rotate 1,2,3,4."""
    exam = exam_profiles.load_exam_profile(SOURCES_ROOT, "msce-scholarship", "class-4")
    subject = exam_profiles.load_subject_profile(SOURCES_ROOT, "marathi", language="marathi")
    chapter = _sample_chapter()

    outline = build_outline(chapter, exam, subject, "marathi", verified=[])
    mcq_section = next(s for s in outline.sections if s.id == "practice_mcqs")
    answers = [it.extra["answer"][0] for it in mcq_section.items]
    assert len(answers) >= 4
    # Previously word_index % 4 guaranteed [1, 2, 3, 4] for the first 4 entries.
    assert answers[:4] != [1, 2, 3, 4]

    for it in mcq_section.items:
        opts = [ln.split(") ", 1)[1] for ln in it.lines[1:]]
        ans_idx = it.extra["answer"][0]
        assert opts[ans_idx - 1] == it.extra["answer_text"][0]


def test_arithmetic_mcqs_use_ascending_numeric_order_not_rotation() -> None:
    chapter = Chapter(
        lesson_id="math-01",
        title="बेरीज",
        language="mr",
        pages=[(1, "सोडवा: 12 + 5 = 17\nसोडवा: 20 + 4 = 24\nसोडवा: 30 + 6 = 36\nसोडवा: 40 + 8 = 48\n")],
        printed_offset=0,
    )
    items, _ = exam_outline._arithmetic_mcqs(chapter, "mr")
    assert len(items) == 4
    for it in items:
        opts = [int(ln.split(") ", 1)[1]) for ln in it.lines[1:]]
        assert opts == sorted(opts), f"Expected ascending numeric options, got {opts}"
        ans_idx = it.extra["answer"][0]
        assert str(opts[ans_idx - 1]) == it.extra["answer_text"][0]


def test_order_generated_options_is_deterministic_and_preserves_correct_index() -> None:
    opts = ["हर्ष", "दुःख", "राग", "भीती"]
    ordered1, idx1 = order_generated_options("प्रश्न १", opts, "हर्ष")
    ordered2, idx2 = order_generated_options("प्रश्न १", list(reversed(opts)), "हर्ष")
    assert ordered1 == ordered2
    assert idx1 == idx2
    assert ordered1[idx1] == "हर्ष"
