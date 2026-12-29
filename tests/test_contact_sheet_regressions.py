"""Regression tests for bugs identified on the st-1-2 contact sheet."""

from __future__ import annotations

from pathlib import Path

from vlp.lessons.lesson import Lesson
from vlp.qa import educational_qa
from vlp.render.compositor import Compositor
from vlp.sources import reading_evidence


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
    from vlp.lessons import exam_lesson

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



def test_material_detects_single_line_dialogue_and_splits_turns() -> None:
    text = (
        "रमेश: आजच्या वर्गात आपण 'माझे घर' या विषयावर चर्चा केली. "
        "शिक्षक: हो, रमेश. तुझं घर किती मजली आहे? "
        "रमेश: माझं घर तीन मजली आहे."
    )
    kind, _ = reading_evidence.material({"supporting_passage": text})
    assert kind == "dialogue"
    turns = reading_evidence.reading_lines("dialogue", text)
    assert len(turns) == 3
    assert turns[0].startswith("रमेश:")
    assert turns[1].startswith("शिक्षक:")
    assert turns[2].startswith("रमेश:")


def test_qa_blocks_mislabelled_dialogue_and_advertisement_passages() -> None:
    lesson_dlg = {
        "meta": {"lesson_mode": "syllabus_concept", "concept_family": "comprehension_dialogue"},
        "slides": [
            {
                "id": "s00-source-1",
                "stage": "source_material",
                "kind": "text",
                "source_kind": "passage",
                "source_passage": (
                    "रमेश: आजच्या वर्गात आपण 'माझे घर' या विषयावर चर्चा केली.\n"
                    "शिक्षक: हो, रमेश. तुझं घर किती मजली आहे?\n"
                    "रमेश: माझं घर तीन मजली आहे."
                ),
            },
        ],
    }
    findings = educational_qa.check_lesson_structure_and_explanations(lesson_dlg)
    assert any(f.code == "mislabelled_source_kind" and f.severity == "blocking" for f in findings)

    lesson_ad = {
        "meta": {"lesson_mode": "syllabus_concept", "concept_family": "comprehension_advertisement"},
        "slides": [
            {
                "id": "s00-source-1",
                "stage": "source_material",
                "kind": "text",
                "source_kind": "passage",
                "source_passage": "पुस्तक प्रदर्शन!\nसवलत: २०% सूट\nसंपर्क: ९८७६५४३२१०",
            },
        ],
    }
    findings_ad = educational_qa.check_lesson_structure_and_explanations(lesson_ad)
    assert any(f.code == "mislabelled_source_kind" and f.severity == "blocking" for f in findings_ad)


def test_shared_source_kind_specs_cover_all_comprehension_families() -> None:
    for family, expected_kind in reading_evidence.CONCEPT_FAMILY_SOURCE_KIND.items():
        assert reading_evidence.resolve_source_kind("passage", family) == expected_kind
        spec = reading_evidence.source_kind_spec(expected_kind)
        assert spec["heading_mr"] and spec["heading_en"]
        assert spec["concept_hook_mr"] and spec["concept_hook_en"]
        assert spec["examples_lead_mr"] and spec["examples_lead_en"]
        for other_kind, other_spec in reading_evidence.SOURCE_KIND_SPECS.items():
            if other_kind in {expected_kind, "source_material"}:
                continue
            for tok in other_spec["heading_tokens"]:
                assert tok not in spec["heading_mr"].lower()
                assert tok not in spec["heading_en"].lower()
                assert tok not in spec["concept_hook_mr"].lower()
                assert tok not in spec["concept_hook_en"].lower()


def test_qa_blocks_concept_family_and_heading_mismatch_across_kinds() -> None:
    for family, expected_kind in reading_evidence.CONCEPT_FAMILY_SOURCE_KIND.items():
        wrong_kind = "poem" if expected_kind != "poem" else "passage"
        lesson = {
            "meta": {"lesson_mode": "syllabus_concept", "concept_family": family},
            "slides": [
                {
                    "id": "s00-source-1",
                    "stage": "source_material",
                    "kind": "text",
                    "source_kind": wrong_kind,
                    "heading": reading_evidence.source_kind_spec(wrong_kind)["heading_mr"],
                    "source_passage": "नमुना मजकूर.",
                },
            ],
        }
        findings = educational_qa.check_lesson_structure_and_explanations(lesson)
        assert any(f.code == "mislabelled_source_kind" and f.severity == "blocking" for f in findings)

        wrong_heading_kind = "passage" if expected_kind != "passage" else "dialogue"
        lesson_bad_heading = {
            "meta": {"lesson_mode": "syllabus_concept", "concept_family": family},
            "slides": [
                {
                    "id": "s00-source-1",
                    "stage": "source_material",
                    "kind": "text",
                    "source_kind": expected_kind,
                    "heading": reading_evidence.source_kind_spec(wrong_heading_kind)["heading_mr"],
                    "source_passage": "नमुना मजकूर.",
                },
            ],
        }
        findings_h = educational_qa.check_lesson_structure_and_explanations(lesson_bad_heading)
        assert any(f.code == "mislabelled_source_kind" and f.severity == "blocking" for f in findings_h)
