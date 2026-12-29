"""Task 6 end-to-end gate test for sample sub-topic 2.2 (विरुद्धार्थी शब्द)."""

from __future__ import annotations

from vlp.lessons import exam_lesson
from vlp.qa import educational_qa
from vlp.sources import syllabus


def test_subtopic_2_2_viruddharthi_shabd_records_missing_sources_and_blocks_render() -> None:
    """Before rendering 2.2 विरुद्धार्थी शब्द, record source inventory and block if teacher explanations/key are MISSING."""
    rows = syllabus.official_syllabus_rows("msce-scholarship", "class-4", "paper-1", "marathi")
    st_2_2 = next(r for r in rows if r["id"] == "2.2")
    assert st_2_2["objective"] == "विरुद्धार्थी शब्द"
    assert st_2_2["unit_weight"] == 40.0

    source_inventory = [
        {
            "kind": "syllabus",
            "status": "FOUND",
            "file": "pse-std4-marathi-medium-first-language-syllabus.pdf",
            "page": "Unit 2 (शब्दसंपत्ती, 40%), sub-topic 2.2",
        },
        {
            "kind": "textbook",
            "status": "MISSING",
            "file": "MISSING",
            "page": "MISSING",
        },
        {
            "kind": "practice-papers",
            "status": "MISSING",
            "file": "MISSING",
            "page": "MISSING",
        },
        {
            "kind": "previous-papers",
            "status": "PARTIAL",
            "file": "sources/msce-scholarship/class-4/exam-profile.yaml (transcribed Q8 from 2026 Set A); local PDF MISSING",
            "page": "Q8",
        },
        {
            "kind": "answer-keys",
            "status": "MISSING",
            "file": "MISSING (local 2026-A answer key JSON not present on box)",
            "page": "MISSING",
        },
        {
            "kind": "teacher-template",
            "status": "MISSING",
            "file": "MISSING",
            "page": "MISSING",
        },
    ]

    # Template with Q8 printed options preserved, but teacher explanations and local verified answer key MISSING
    template = {
        "id": "st-2-2",
        "title": "विरुद्धार्थी शब्द",
        "concept": {"heading": "विरुद्धार्थी शब्द", "points": ["विरुद्धार्थी शब्द"], "explanation": "MISSING"},
        "examples": {"heading": "उदाहरणे", "items": [], "explanation": "MISSING"},
        "common_mistake": {"heading": "सामान्य चूक", "points": [], "explanation": "MISSING"},
        "mcqs": [
            {
                "q": "पुढीलपैकी विरुद्ध अर्थाच्या शब्दांची योग्य जोडीचा पर्याय निवडा.",
                "options": ["कारुण्य – ममत्व", "नियंत्रण – संयम", "विलंब – घाई", "भान – लक्ष"],
                "answer": None,
                "paper_ref": "MSCE PSE April 2026 Set A Q8",
                "method": "MISSING",
                "why_right": "MISSING",
                "why_wrong": {"1": "MISSING", "2": "MISSING", "3": "MISSING", "4": "MISSING"},
            }
        ],
    }

    lesson = exam_lesson.build_syllabus_concept_lesson(
        template,
        syllabus_row=st_2_2,
        source_inventory=source_inventory,
        language="mr",
    )

    assert lesson["meta"]["syllabus_objective_id"] == "2.2"
    assert lesson["meta"]["duration_budget"]["target_seconds"] == 360
    assert lesson["meta"]["duration_budget"]["no_padding"] is True
    assert lesson["meta"]["render_blocked"] is True
    assert "concept.explanation" in lesson["meta"]["missing_explanations"]
    assert "mcqs[1].answer" in lesson["meta"]["missing_explanations"]

    # Printed option order from Q8 is preserved verbatim
    mcq = lesson["slides"][3]
    assert mcq["options"] == ["कारुण्य – ममत्व", "नियंत्रण – संयम", "विलंब – घाई", "भान – लक्ष"]
    assert mcq["answer"] == "MISSING"

    # Educational QA blocks rendering
    report = educational_qa.evaluate_educational_qa(lesson=lesson)
    assert report.release_allowed is False
    assert any(f.code == "missing_explanation" for f in report.blocking)
