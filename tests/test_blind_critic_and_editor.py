"""Tests for Slice B (Layer 2 blind-solve LLM Critic) and Slice C (Advance Editor re-check + grounding)."""

from __future__ import annotations

import json
from pathlib import Path

from vlp.ai.blind_critic import build_blind_critic_prompt, run_blind_critic
from vlp.dashboard.editor_workflow import load_lesson_editor_payload, recheck_slide_truth


def test_blind_critic_prompt_never_leaks_generator_answer() -> None:
    slide = {
        "id": "s04-mcq-1",
        "kind": "mcq",
        "q": "५२३११ या संख्येचे योग्य वाचन काय आहे?",
        "options": ["पंचवीस हजार तीनशे अकरा", "बावन्न हजार तीनशे अकरा"],
        "answer": 1,
        "method": "SECRET_METHOD_DO_NOT_LEAK",
        "why_right": "SECRET_WHY_RIGHT",
        "why_wrong": {"2": "SECRET_WHY_WRONG"},
    }
    prompt = build_blind_critic_prompt(slide, subject="maths", language="mr", objective="1.2")
    assert "SECRET_METHOD_DO_NOT_LEAK" not in prompt
    assert "SECRET_WHY_RIGHT" not in prompt
    assert "SECRET_WHY_WRONG" not in prompt
    assert "५२३११" in prompt


def test_blind_critic_respects_deterministic_and_consent_guards(tmp_path: Path) -> None:
    slide = {"id": "s1", "kind": "mcq", "q": "Test?", "options": ["a", "b"], "answer": 1}
    det = run_blind_critic(slide, authoring_mode="deterministic", cache_dir=tmp_path)
    assert det["status"] == "skipped"
    assert det["needs_review"] is False

    cloud = run_blind_critic(
        slide,
        authoring_mode="cloud_hybrid",
        provider="gemini",
        external_consent=False,
        cache_dir=tmp_path,
    )
    assert cloud["status"] == "consent_required"
    assert cloud["needs_review"] is True


def test_blind_critic_catches_mcq_disagreement_and_concept_inversion(tmp_path: Path) -> None:
    mcq = {
        "id": "s04-mcq-1",
        "kind": "mcq",
        "q": "५२३११ या संख्येचे योग्य वाचन काय आहे?",
        "options": ["पंचवीस हजार तीनशे अकरा", "पंचवीस हजार तीनशे एक"],
        "answer": 1,
    }
    verdict = run_blind_critic(
        mcq,
        subject="maths",
        language="mr",
        cache_dir=tmp_path,
        caller=lambda _p: json.dumps({
            "predicted_answer": 0,
            "confidence": "high",
            "reasoning": "None of the options is 52311.",
            "expected_answer_text": "बावन्न हजार तीनशे अकरा",
        }),
    )
    assert verdict["status"] == "disagree"
    assert verdict["needs_review"] is True
    assert verdict["expected_answer_text"] == "बावन्न हजार तीनशे अकरा"

    concept = {
        "id": "s01-concept",
        "kind": "text",
        "heading": "स्थानिक किंमत",
        "points": ["अंक डावीकडून उजवीकडे मोजावेत."],
        "explanation": "स्थान ओळखा.",
    }
    c_verdict = run_blind_critic(
        concept,
        subject="maths",
        language="mr",
        cache_dir=tmp_path,
        caller=lambda _p: json.dumps({
            "ok": False,
            "issues": [{
                "claim": "डावीकडून उजवीकडे",
                "problem": "Place value grouping is counted from right to left.",
                "suggestion": "उजवीकडून डावीकडे अंक मोजावेत.",
            }],
        }),
    )
    assert c_verdict["status"] == "issue_found"
    assert c_verdict["needs_review"] is True
    assert len(c_verdict["issues"]) == 1


def test_editor_grounding_and_recheck_do_not_mutate_lesson_file(tmp_path: Path) -> None:
    lesson_path = tmp_path / "st-1-2.json"
    lesson = {
        "id": "st-1-2",
        "language": "mr",
        "meta": {"subject": "maths"},
        "slides": [
            {
                "id": "s01-concept",
                "kind": "text",
                "heading": "स्थानिक किंमत",
                "points": ["अंक डावीकडून उजवीकडे मोजावेत."],
                "explanation": "स्थान ओळखा.",
            },
            {
                "id": "s04-mcq-1",
                "kind": "mcq",
                "q": "५२३११ या संख्येचे योग्य वाचन काय आहे?",
                "options": ["पंचवीस हजार तीनशे अकरा", "पंचवीस हजार तीनशे एक"],
                "answer": 1,
                "paper_ref": "MSCE-2025-Q3",
            },
        ],
    }
    before = json.dumps(lesson, ensure_ascii=False, sort_keys=True)
    lesson_path.write_text(before, encoding="utf-8")

    payload = load_lesson_editor_payload(lesson_path)
    s4 = next(s for s in payload["slides"] if s["slide_id"] == "s04-mcq-1")
    assert s4["truth"]["status"] == "error_blocked"
    assert s4["truth"]["source_grounding"]["paper_ref"] == "MSCE-2025-Q3"

    rechecked = recheck_slide_truth(
        lesson_path,
        "s01-concept",
        caller=lambda _p: json.dumps({
            "ok": False,
            "issues": [{"claim": "डावीकडून उजवीकडे", "problem": "Reversed direction.", "suggestion": "उजवीकडून डावीकडे"}],
        }),
    )
    assert rechecked["truth"]["status"] == "needs_review"
    assert rechecked["truth"]["critic"]["status"] == "issue_found"
    assert lesson_path.read_text(encoding="utf-8") == before
