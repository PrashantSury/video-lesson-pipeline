"""Tests for Tasks 4 & 5: lesson structure, explanatory narration, MISSING gate, filler removal, weight duration."""

from __future__ import annotations

from vlp.lessons import depth_profiles, exam_lesson
from vlp.qa import educational_qa
from vlp.sources import syllabus


def _st_2_2_row() -> dict:
    rows = syllabus.official_syllabus_rows("msce-scholarship", "class-4", "paper-1", "marathi")
    return next(r for r in rows if r["id"] == "2.2")


def test_task4_syllabus_concept_lesson_structure_and_explanations() -> None:
    row = _st_2_2_row()
    template = {
        "id": "st-2-2",
        "title": "विरुद्धार्थी शब्द",
        "concept": {
            "heading": "विरुद्धार्थी शब्द म्हणजे काय?",
            "points": ["परस्परविरोधी अर्थ असणारे शब्द"],
            "explanation": "जेव्हा दोन शब्दांचे अर्थ एकमेकांच्या अगदी उलट असतात, तेव्हा त्यांना विरुद्धार्थी शब्द म्हणतात.",
        },
        "examples": {
            "heading": "उदाहरणे",
            "items": ["दिवस × रात्र", "विलंब × घाई"],
            "explanation": "दिवस म्हणजे उजेडाची वेळ आणि रात्र म्हणजे अंधाराची वेळ; तसेच विलंब म्हणजे उशीर आणि घाई म्हणजे तातडी.",
        },
        "common_mistake": {
            "heading": "सामान्य चूक",
            "points": ["समानार्थी जोडी निवडणे"],
            "explanation": "अनेक विद्यार्थी घाईत समानार्थी अर्थ असलेली जोडी निवडतात; म्हणून आधी दोन्ही शब्दांचे अर्थ तपासणे आवश्यक आहे.",
        },
        "mcqs": [
            {
                "q": "पुढीलपैकी विरुद्ध अर्थाच्या शब्दांची योग्य जोडीचा पर्याय निवडा.",
                "options": ["कारुण्य – ममत्व", "नियंत्रण – संयम", "विलंब – घाई", "भान – लक्ष"],
                "answer": 3,
                "paper_ref": "MSCE PSE April 2026 Set A Q8",
                "answer_verified": True,
                "verified_by": "teacher",
                "method": "प्रत्येक जोडीतील दोन्ही शब्दांचा अर्थ तपासा; उलट अर्थ असलेली जोडी निवडा.",
                "why_right": "विलंब म्हणजे उशीर आणि घाई म्हणजे तातडी, हे परस्परविरुद्ध अर्थ आहेत.",
                "why_wrong": {
                    "1": "कारुण्य आणि ममत्व हे दोन्ही दया किंवा प्रेम दर्शवणारे समानार्थी शब्द आहेत.",
                    "2": "नियंत्रण आणि संयम हे दोन्ही ताबा ठेवणे या समान अर्थाचे शब्द आहेत.",
                    "4": "भान आणि लक्ष हे दोन्ही जागरूकता दर्शवणारे समानार्थी शब्द आहेत.",
                },
            }
        ],
    }
    sources = [
        {"kind": "syllabus", "file": "pse-std4-marathi-medium-first-language-syllabus.pdf", "page": "Unit 2 (2.2)"},
        {"kind": "previous-paper", "file": "0101_4th_MarathiI-P-1_26_A.pdf", "page": "Q8"},
    ]

    lesson = exam_lesson.build_syllabus_concept_lesson(template, syllabus_row=row, source_inventory=sources)
    assert lesson["meta"]["render_blocked"] is False
    assert lesson["meta"]["missing_explanations"] == []

    stages = [s["stage"] for s in lesson["slides"]]
    assert stages == ["concept", "examples", "common_mistake", "mcq", "practice", "revision"]

    # No filler slide
    assert all(s.get("heading") != "परीक्षेत प्रश्न कसे विचारतात?" for s in lesson["slides"])

    # MCQ preserves exact printed option order and explains every option
    mcq = lesson["slides"][3]
    assert mcq["options"] == ["कारुण्य – ममत्व", "नियंत्रण – संयम", "विलंब – घाई", "भान – लक्ष"]
    assert mcq["answer"] == 3
    assert set(mcq["why_wrong"].keys()) == {"1", "2", "4"}
    assert educational_qa.check_lesson_structure_and_explanations(lesson) == []


def test_task4_missing_explanation_is_marked_missing_and_blocks_render() -> None:
    row = _st_2_2_row()
    incomplete_template = {
        "id": "st-2-2",
        "title": "विरुद्धार्थी शब्द",
        "concept": {"heading": "विरुद्धार्थी शब्द", "points": ["उलट अर्थ"], "explanation": ""},
        "examples": {"items": ["दिवस × रात्र"], "explanation": "MISSING"},
        "common_mistake": {"points": ["समानार्थी निवडणे"], "explanation": ""},
        "mcqs": [
            {
                "q": "पुढीलपैकी विरुद्ध अर्थाच्या शब्दांची योग्य जोडीचा पर्याय निवडा.",
                "options": ["कारुण्य – ममत्व", "नियंत्रण – संयम", "विलंब – घाई", "भान – लक्ष"],
                "answer": 3,
                "method": "",
                "why_right": "",
                "why_wrong": {"1": "", "2": "", "4": ""},
            }
        ],
    }

    lesson = exam_lesson.build_syllabus_concept_lesson(incomplete_template, syllabus_row=row, source_inventory=[])
    assert lesson["meta"]["render_blocked"] is True
    assert "concept.explanation" in lesson["meta"]["missing_explanations"]
    assert "mcqs[1].why_wrong.1" in lesson["meta"]["missing_explanations"]
    assert lesson["slides"][0]["explanation"] == "MISSING"

    findings = educational_qa.check_lesson_structure_and_explanations(lesson)
    assert any(f.code == "missing_explanation" and f.severity == "blocking" for f in findings)


def test_task4_filler_slide_is_blocked_by_educational_qa() -> None:
    lesson = {
        "id": "test-filler",
        "language": "mr",
        "slides": [
            {"id": "s01", "kind": "bullets", "heading": "परीक्षेत प्रश्न कसे विचारतात?", "say": ["परीक्षेत प्रश्न"]}
        ],
    }
    findings = educational_qa.check_lesson_structure_and_explanations(lesson)
    assert any(f.code == "filler_slide_present" and f.severity == "blocking" for f in findings)


def test_task5_duration_follows_syllabus_weight_within_3_to_6_minutes_without_padding() -> None:
    # MSCE Class 4 Marathi unit weights: 4%, 24%, 32%, 40%
    b_gk = depth_profiles.duration_budget_for_syllabus_weight(4.0, 4.0)
    b_comp = depth_profiles.duration_budget_for_syllabus_weight(24.0, 4.8)
    b_gram = depth_profiles.duration_budget_for_syllabus_weight(32.0, 3.2)
    b_vocab = depth_profiles.duration_budget_for_syllabus_weight(40.0, 3.33)

    targets = [b_gk["target_seconds"], b_comp["target_seconds"], b_gram["target_seconds"], b_vocab["target_seconds"]]
    assert targets == sorted(targets) and len(set(targets)) == 4
    for b in (b_gk, b_comp, b_gram, b_vocab):
        assert 180 <= b["target_seconds"] <= 360
        assert b["no_padding"] is True
        assert b["allow_short_without_padding"] is True
