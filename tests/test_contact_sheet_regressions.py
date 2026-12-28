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
