"""Batch D platform-wide verification across Marathi, English, Mathematics, and IQ."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vlp.lessons.exam_lesson import build_syllabus_concept_lesson
from vlp.lessons.lesson import Lesson, validate
from vlp.lessons.teaching_styles import recommend_teaching_style


def _base_template(ep_id: str, title: str, lang: str) -> dict:
    if lang == "mr":
        return {
            "id": ep_id,
            "title": title,
            "concept": {
                "heading": f"{title} — संकल्पना",
                "points": ["मुख्य नियम नीट समजून घ्या.", "उलट किंवा वेगळा अर्थ ओळखा."],
                "explanation": "संकल्पना समजावून घेण्यासाठी दोन्ही बाजूंचा अर्थ तपासा.",
            },
            "examples": {
                "heading": "उदाहरणे",
                "items": ["दिवस × रात्र", "मोठा × लहान"],
                "explanation": "दोन्ही जोड्या परस्परविरुद्ध अर्थ दाखवतात.",
            },
            "common_mistake": {
                "heading": "सामान्य चूक",
                "points": ["समानार्थी जोडी निवडणे."],
                "explanation": "घाईत समान अर्थाचा शब्द निवडू नका.",
            },
            "mcqs": [
                {
                    "q": "योग्य विरुद्धार्थी जोडी निवडा.",
                    "options": ["दिवस – रात्र", "दिवस – सकाळ", "मोठा – विशाल", "छोटा – लहान"],
                    "answer": 1,
                    "paper_ref": "SYNTH-MR-2026",
                    "answer_verified": True,
                    "verified_by": "teacher",
                    "method": "प्रत्येक जोडीचा अर्थ तपासा.",
                    "why_right": "दिवस आणि रात्र हे परस्परविरुद्ध आहेत.",
                    "why_wrong": {
                        "2": "सकाळ हा दिवसाचा भाग आहे.",
                        "3": "मोठा आणि विशाल समानार्थी आहेत.",
                        "4": "छोटा आणि लहान समानार्थी आहेत.",
                    },
                }
            ],
        }
    return {
        "id": ep_id,
        "title": title,
        "concept": {
            "heading": f"{title} — Concept",
            "points": ["Identify the core rule first.", "Check every option carefully."],
            "explanation": "Break the problem into small verified steps before picking an answer.",
        },
        "examples": {
            "heading": "Examples",
            "items": ["Case A -> Step 1", "Case B -> Step 2"],
            "explanation": "Both worked examples apply the same core rule clearly.",
        },
        "common_mistake": {
            "heading": "Common Mistake",
            "points": ["Skipping the verification step."],
            "explanation": "Learners often jump to a familiar option without verifying the rule.",
        },
        "mcqs": [
            {
                "q": f"Choose the verified answer for {title}.",
                "options": ["Option A", "Option B", "Option C", "Option D"],
                "answer": 2,
                "paper_ref": "SYNTH-EN-2026",
                "answer_verified": True,
                "verified_by": "teacher",
                "method": "Test each option against the core rule.",
                "why_right": "Option B matches the verified rule directly.",
                "why_wrong": {
                    "1": "Option A misses the key step.",
                    "3": "Option C reverses the rule.",
                    "4": "Option D is unrelated.",
                },
            }
        ],
    }


@pytest.mark.parametrize(
    ("subject", "lang", "title", "expected_style"),
    [
        ("marathi", "mr", "विरुद्धार्थी शब्द", "contextual_hybrid"),
        ("english", "en", "Synonyms and Antonyms", "contextual_hybrid"),
        ("mathematics", "en", "Addition of Fractions", "whiteboard"),
        ("iq", "en", "Number Series", "visual_concept"),
    ],
)
def test_shared_pipeline_across_supported_subjects(
    tmp_path: Path,
    subject: str,
    lang: str,
    title: str,
    expected_style: str,
) -> None:
    rec = recommend_teaching_style(subject=subject, objective_title=title, language=lang)
    assert rec["recommended_style"] == expected_style

    lesson = build_syllabus_concept_lesson(
        _base_template(f"st-{subject}", title, lang),
        syllabus_row={"id": "1.1", "topic": subject, "objective": title, "unit_weight": 25.0},
        source_inventory=[{"kind": "syllabus", "status": "FOUND"}],
        language=lang,
        subject=subject,
    )
    assert lesson["meta"]["teaching_style"] == expected_style
    assert lesson["meta"]["teaching_style_auto"] is True
    assert lesson["meta"]["render_blocked"] is False
    assert lesson["meta"]["capability_report"]["deferred"]["hyperframes"]
    assert all(slide.get("cue_bindings") for slide in lesson["slides"])
    assert any(slide["stage"] == "practice" for slide in lesson["slides"])
    assert any(slide["stage"] == "revision" for slide in lesson["slides"])
    lesson_file = tmp_path / f"st-{subject}.json"
    lesson_file.write_text(json.dumps(lesson, ensure_ascii=False), encoding="utf-8")
    loaded = Lesson.load(lesson_file)
    errors = validate(loaded, {}, {"mr": {"voice": "mr-IN-AarohiNeural"}, "en": {"voice": "en-IN-NeerjaNeural"}})
    assert errors == []
