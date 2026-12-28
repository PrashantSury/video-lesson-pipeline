"""Regression tests for bugs identified on the st-1-2 contact sheet."""

from __future__ import annotations

from pathlib import Path

from vlp import educational_qa, reading_evidence
from vlp.lesson import Lesson
from vlp.render.compositor import Compositor


def test_material_detects_poem_inside_passage_field() -> None:
    record = {
        "supporting_passage": (
            "18 ते 20 साठी सूचना : पुढील कविता वाचून त्यावर आधारित प्रश्नांची उत्तरे निवडा.\n"
            "झुकझुक जाई कोकणची राणी डौलानं धावते घाटवळणांनी।।"
        ),
    }
    kind, text = reading_evidence.material(record)
    assert kind == "poem"
    assert "पुढील कविता वाचून" in text


def test_material_keeps_normal_prose_as_passage() -> None:
    record = {
        "supporting_passage": "एका गावात एक शेतकरी राहत होता. त्याला दोन मुले होती.",
    }
    kind, _ = reading_evidence.material(record)
    assert kind == "passage"


def test_qa_catches_trailing_ocr_digits_after_question_mark() -> None:
    lesson = {
        "meta": {"lesson_mode": "syllabus_concept", "concept_family": "comprehension_poetry"},
        "slides": [
            {
                "id": "s04-mcq-2",
                "stage": "mcq",
                "kind": "mcq",
                "q": "डोंगरची काळी मैना' अशी ओळख असणाऱ्या कोणत्या फळाचा उल्लेख कवितेत आला आहे? ६२८",
                "options": ["रातांबा", "जांभूळ", "करवंद", "फणस"],
                "answer": 3,
                "method": "कवितेतील ओळ शोधा.",
                "why_right": "करवंद हे डोंगरची काळी मैना म्हणून ओळखले जाते.",
                "why_wrong": {"1": "वेगळे फळ", "2": "वेगळे फळ", "4": "वेगळे फळ"},
            }
        ],
    }
    codes = {f.code for f in educational_qa.check_lesson_structure_and_explanations(lesson)}
    assert "ocr_artifact_detected" in codes


def test_qa_catches_mislabelled_poem_and_duplicate_examples_practice() -> None:
    lesson = {
        "meta": {"lesson_mode": "syllabus_concept", "concept_family": "comprehension_poetry"},
        "slides": [
            {
                "id": "s02-examples",
                "stage": "examples",
                "kind": "text",
                "points": ["कवितेतील ओळ", "कवितेतील प्रतिमा"],
            },
            {
                "id": "s00-source-1",
                "stage": "source_material",
                "kind": "text",
                "source_kind": "passage",
                "source_passage": "पुढील कविता वाचून उत्तरे द्या.\nझुकझुक जाई कोकणची राणी।",
                "body": ["पुढील कविता वाचून उत्तरे द्या.", "झुकझुक जाई कोकणची राणी।"],
            },
            {
                "id": "s05-practice",
                "stage": "practice",
                "kind": "text",
                "points": ["कवितेतील ओळ", "कवितेतील प्रतिमा"],
            },
        ],
    }
    codes = {f.code for f in educational_qa.check_lesson_structure_and_explanations(lesson)}
    assert "mislabelled_source_kind" in codes
    assert "duplicate_examples_practice" in codes


def test_compositor_defaults_to_marathi_labels_when_missing(monkeypatch: object) -> None:
    from types import SimpleNamespace
    from typing import Any

    from vlp.render import compositor as compositor_mod

    mp: Any = monkeypatch
    mp.setattr(compositor_mod, "FontBook", lambda *a, **kw: object())
    mp.setattr(
        compositor_mod,
        "make_theme",
        lambda *a, **kw: SimpleNamespace(book=None, X0=0, W=1920),
    )
    lesson = Lesson(
        path=Path("t1.json"),
        data={
            "id": "t1",
            "title": "चाचणी",
            "language": "mr",
            "slides": [{"id": "s1", "kind": "text", "heading": "ह", "body": ["ब"]}],
        },
    )
    style = {"video": {"width": 1920, "height": 1080, "fps": 30}, "text": {"safe_margin": 40}}
    comp = Compositor(lesson, style, "chai")
    assert comp.labels["answer"] == "उत्तर"
    assert comp.labels["option"] == "पर्याय"


def test_material_detects_dialogue_and_advertisement_and_strips_boilerplate() -> None:
    dlg = {"supporting_passage": "प्रश्‍न क्र. 12\nआई: कुठे गेला होतास?\nराजू: बागेत खेळायला."}
    kind, _ = reading_evidence.material(dlg)
    assert kind == "dialogue"

    ad = {"supporting_passage": "पुस्तक प्रदर्शन!\nसवलत: २०% सूट\nसंपर्क: ९८७६५४३२१०"}
    kind_ad, _ = reading_evidence.material(ad)
    assert kind_ad == "advertisement"

    cleaned = reading_evidence.strip_exam_boilerplate([
        "प्रश्‍न क्र.",
        "18 ते 20 साठी सूचना : पुढील कविता वाचून उत्तरे निवडा.",
        "झुकझुक जाई कोकणची राणी",
        "डौलानं धावते घाटवळणांनी।।",
    ])
    assert cleaned == ["झुकझुक जाई कोकणची राणी", "डौलानं धावते घाटवळणांनी।।"]


def test_qa_catches_english_ui_leak_and_weak_why_wrong() -> None:
    lesson = {
        "language": "mr",
        "meta": {"lesson_mode": "syllabus_concept"},
        "slides": [
            {
                "id": "s04-mcq-1",
                "stage": "mcq",
                "kind": "mcq",
                "language": "mr",
                "q": "कोकणची राणी कोणाला म्हटले आहे?",
                "options": ["गाडी", "बाग", "मुलगी", "रेल्वे"],
                "answer": 4,
                "method": "कवितेतील ओळ शोधा.",
                "why_right": "रेल्वे योग्य उत्तर आहे.",
                "why_wrong": {
                    "1": "हे चुकीचे आहे.",
                    "2": "याचा संदर्भ जुळत नाही आणि अर्थ नाही.",
                    "3": "याचा संदर्भ जुळत नाही आणि अर्थ नाही.",
                },
                "why_steps": [{"cue": "ans", "kind": "right", "text": "Answer: Option (4) रेल्वे"}],
            }
        ],
    }
    codes = {f.code for f in educational_qa.check_lesson_structure_and_explanations(lesson)}
    assert "english_ui_leak" in codes
    assert "weak_wrong_rationale" in codes


def test_exam_lesson_uses_custom_string_practice_items() -> None:
    from vlp import exam_lesson

    tpl = {
        "concept": {"heading": "संकल्पना", "points": ["कवितेतील अर्थ समजून घ्या."], "explanation": "स्पष्टीकरण."},
        "examples": {"heading": "उदाहरणे", "items": ["झुकझुक → रेल्वे"], "explanation": "जोडी."},
        "common_mistake": {"heading": "चूक", "points": ["घाई करू नका."], "explanation": "तपासा."},
        "practice": {
            "heading": "स्वतंत्र सराव — स्वतः तपासा",
            "items": ["कवितेतील फळे मोजा.", "मुख्य कल्पना लिहा."],
            "explanation": "स्वतः विचार करा.",
        },
        "mcqs": [],
    }
    lesson = exam_lesson.build_syllabus_concept_lesson(
        tpl,
        syllabus_row={"id": "1.2", "objective": "कविता", "unit_weight": 24.0},
        source_inventory=[],
        language="mr",
        subject="marathi",
    )
    prac = next(s for s in lesson["slides"] if s.get("id") == "s05-practice")
    assert prac["heading"] == "स्वतंत्र सराव — स्वतः तपासा"
    assert prac["points"] == ["कवितेतील फळे मोजा.", "मुख्य कल्पना लिहा."]

