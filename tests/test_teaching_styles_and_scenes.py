"""Tests for Batch B: teaching-style registry, semantic cues, practice & revision slides."""

from __future__ import annotations

import pytest

from vlp.lessons.exam_lesson import build_syllabus_concept_lesson
from vlp.lessons.teaching_styles import (
    TEACHING_STYLES,
    TeachingStyleError,
    list_teaching_styles,
    recommend_teaching_style,
    resolve_teaching_style,
)


def _sample_template() -> dict:
    return {
        "id": "st-2-2",
        "title": "विरुद्धार्थी शब्द",
        "concept": {
            "heading": "विरुद्धार्थी शब्द — संकल्पना",
            "points": ["उलट अर्थाचे शब्द म्हणजे विरुद्धार्थी शब्द.", "समानार्थी शब्दांशी गल्लत करू नका."],
            "explanation": "जे दोन शब्द एकमेकांच्या अगदी उलट अर्थ दाखवतात त्यांना विरुद्धार्थी शब्द म्हणतात.",
        },
        "examples": {
            "heading": "उदाहरणे",
            "items": ["दिवस × रात्र", "विलंब × घाई"],
            "explanation": "दिवस आणि रात्र हे परस्परविरुद्ध आहेत. विलंब म्हणजे उशीर आणि घाई म्हणजे त्वरा.",
        },
        "common_mistake": {
            "heading": "सामान्य चूक",
            "points": ["समानार्थी जोडी निवडणे."],
            "explanation": "अनेकदा विद्यार्थी समान अर्थाचा पर्याय घाईघाईत निवडतात.",
        },
        "mcqs": [
            {
                "q": "‘विलंब’ या शब्दाचा विरुद्धार्थी शब्द कोणता?",
                "options": ["उशीर", "थकवा", "घाई", "आराम"],
                "answer": 3,
                "paper_ref": "SYNTH-2026-A",
                "human_verified": True,
                "method": "आधी ‘विलंब’ या शब्दाचा अर्थ ओळखा आणि त्याचा उलट अर्थ शोधा.",
                "why_right": "विलंब म्हणजे उशीर; त्याचा उलट अर्थ घाई आहे.",
                "why_wrong": {
                    "1": "उशीर हा समानार्थी शब्द आहे.",
                    "2": "थकवा याचा संबंध दमण्याशी आहे.",
                    "4": "आराम हा विलंबाचा विरुद्ध अर्थ नाही.",
                },
            }
        ],
    }


def _row() -> dict:
    return {
        "id": "2.2",
        "topic": "शब्दसंपत्ती",
        "objective": "विरुद्धार्थी शब्द",
        "unit_weight": 40.0,
    }


def test_all_six_styles_registered_and_unknown_rejected() -> None:
    ids = {item["style_id"] for item in list_teaching_styles()}
    assert ids == {
        "whiteboard",
        "visual_concept",
        "storytelling",
        "exam_coaching",
        "quiz",
        "contextual_hybrid",
    }
    with pytest.raises(TeachingStyleError, match="Unknown teaching style"):
        resolve_teaching_style("nonexistent_style", subject="marathi")


def test_auto_recommendation_adapts_by_subject_and_concept() -> None:
    assert recommend_teaching_style(subject="iq")["recommended_style"] == "visual_concept"
    assert recommend_teaching_style(subject="mathematics")["recommended_style"] == "whiteboard"
    assert (
        recommend_teaching_style(subject="marathi", objective_title="विरुद्धार्थी शब्द")["recommended_style"]
        == "contextual_hybrid"
    )
    assert (
        recommend_teaching_style(subject="marathi", objective_title="कविता आकलन")["recommended_style"]
        == "storytelling"
    )
    assert (
        recommend_teaching_style(subject="marathi", objective_title="व्याकरण", source_mode="syllabus_based")["recommended_style"]
        == "exam_coaching"
    )


def test_styles_change_structure_and_emit_practice_revision_and_cue_bindings() -> None:
    hybrid = build_syllabus_concept_lesson(
        _sample_template(),
        syllabus_row=_row(),
        source_inventory=[{"kind": "syllabus", "status": "FOUND"}],
        language="mr",
        subject="marathi",
        teaching_style="contextual_hybrid",
    )
    quiz = build_syllabus_concept_lesson(
        _sample_template(),
        syllabus_row=_row(),
        source_inventory=[{"kind": "syllabus", "status": "FOUND"}],
        language="mr",
        subject="marathi",
        teaching_style="quiz",
    )
    visual = build_syllabus_concept_lesson(
        _sample_template(),
        syllabus_row=_row(),
        source_inventory=[{"kind": "syllabus", "status": "FOUND"}],
        language="mr",
        subject="marathi",
        teaching_style="visual_concept",
    )

    assert hybrid["meta"]["teaching_style"] == "contextual_hybrid"
    assert hybrid["meta"]["capability_report"]["deferred"]["hyperframes"]
    assert "whisper_asr" not in hybrid["meta"]["capability_report"]["deferred"]

    # Stage order genuinely changes across styles (not just theme)
    hybrid_stages = [s["stage"] for s in hybrid["slides"]]
    quiz_stages = [s["stage"] for s in quiz["slides"]]
    visual_stages = [s["stage"] for s in visual["slides"]]
    assert hybrid_stages == ["concept", "examples", "common_mistake", "mcq", "practice", "revision"]
    assert quiz_stages == ["concept", "mcq", "examples", "common_mistake", "practice", "revision"]
    assert visual_stages == ["examples", "concept", "common_mistake", "mcq", "practice", "revision"]

    # Explicit semantic cue bindings present on every slide
    for slide in hybrid["slides"]:
        assert slide.get("cue_bindings")
        assert slide.get("teaching_style") == "contextual_hybrid"

    # Revision slide aligns with render/v2_layouts.py takeaway_checklist cue names (p1..pN)
    recap = hybrid["slides"][-1]
    assert recap["kind"] == "recap"
    assert recap["visual_intent"]["layout_family"] == "takeaway_checklist"
    assert all(cb["cue_id"].startswith("p") for cb in recap["cue_bindings"])

    # Practice slide includes thinking pause timer
    practice = hybrid["slides"][-2]
    assert practice["stage"] == "practice"
    assert any(isinstance(item, dict) and "timer" in item for item in practice["say"])

    assert len(TEACHING_STYLES) == 6
