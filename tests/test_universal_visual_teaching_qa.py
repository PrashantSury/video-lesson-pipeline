"""Focused regressions for universal practice QA and advertisement/place-value visual rendering."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from vlp.config import DEFAULT_STYLE
from vlp.qa.educational_qa import check_lesson_structure_and_explanations
from vlp.render.text import FontBook, RenderReport
from vlp.render.theme import make_theme
from vlp.render.v2_layouts import draw_diagram_panel
from vlp.visuals.visual_asset_router import (
    AUTO_AD_CARD_REASON,
    SOURCE_CODE_DIAGRAM,
    apply_visual_asset_selection,
    auto_source_flow_diagram,
)


def test_partial_examples_practice_overlap_is_flagged():
    lesson = {
        "meta": {"lesson_mode": "syllabus_concept"},
        "slides": [
            {
                "id": "s02-examples",
                "kind": "text",
                "stage": "examples",
                "body": ["Example A", "Example B", "Example C"],
            },
            {
                "id": "s05-practice",
                "kind": "text",
                "stage": "practice",
                "body": ["Example A", "Example B"],
                "reveal_body": ["Answer A", "Answer B"],
            },
        ]
    }
    findings = check_lesson_structure_and_explanations(lesson)
    assert any(f.code == "duplicate_examples_practice" and "2 of 2" in f.message for f in findings)


def test_masked_practice_cannot_reuse_a_worked_solution():
    lesson = {"meta": {"lesson_mode": "syllabus_concept"}, "slides": [
        {"stage": "examples", "kind": "text", "body": ["A → B"]},
        {"stage": "practice", "kind": "text", "body": ["A → ____"], "reveal_body": ["A → B"]},
    ]}
    findings = check_lesson_structure_and_explanations(lesson)
    assert any(f.code == "duplicate_examples_practice" for f in findings)
    assert all(f.code != "practice_missing_answer_reveal" for f in findings)


def test_practice_with_identical_or_empty_reveal_is_flagged():
    lesson_same = {
        "meta": {"lesson_mode": "syllabus_concept"},
        "slides": [
            {
                "id": "s05-practice",
                "kind": "text",
                "stage": "practice",
                "body": ["Question 1?"],
                "reveal_body": ["Question 1?"],
            }
        ]
    }
    findings = check_lesson_structure_and_explanations(lesson_same)
    assert any(f.code == "practice_missing_answer_reveal" for f in findings)

    lesson_clean = {
        "meta": {"lesson_mode": "syllabus_concept"},
        "slides": [
            {
                "id": "s05-practice",
                "kind": "text",
                "stage": "practice",
                "body": ["Unseen question?"],
                "reveal_body": ["Answer: X because Y."],
            }
        ]
    }
    clean_findings = check_lesson_structure_and_explanations(lesson_clean)
    assert not any(f.code in {"duplicate_examples_practice", "practice_missing_answer_reveal"} for f in clean_findings)


def test_advertisement_routes_to_structured_card_not_concept_flow():
    ad_slide = {
        "id": "s00-source-1",
        "kind": "text",
        "stage": "source_material",
        "source_kind": "advertisement",
        "source_passage": (
            "Book Fair!\n"
            "Date: 10 to 15 January\n"
            "Time: 10 AM to 8 PM\n"
            "Venue: Town Library Ground\n"
            "Offer: 30% discount on children's books\n"
            "Note: Valid during festival days only."
        ),
        "body": [
            "Book Fair!",
            "Date: 10 to 15 January",
            "Time: 10 AM to 8 PM",
            "Venue: Town Library Ground",
            "Offer: 30% discount on children's books",
            "Note: Valid during festival days only.",
        ],
    }
    assert auto_source_flow_diagram(ad_slide, language="en") is None
    slides = [ad_slide]
    apply_visual_asset_selection(slides, template={}, subject="english", language="en")
    plan = slides[0]["visual_asset_plan"]
    assert plan["selected_source"] == SOURCE_CODE_DIAGRAM
    assert plan["reason"] == AUTO_AD_CARD_REASON
    spec = slides[0]["visual_intent"]["diagram_spec"]
    assert spec["kind"] == "advertisement_card"
    assert spec["headline"] == "Book Fair!"
    roles = {f["role"] for f in spec["fields"]}
    assert {"date", "time", "place", "offer", "condition"} <= roles


def test_draw_diagram_panel_renders_advertisement_card_and_place_value(tmp_path: Path):
    book = FontBook(DEFAULT_STYLE, "chai_light", RenderReport())
    theme = make_theme("chai_light", book, 1280, 720)
    ctx = SimpleNamespace(theme=theme, book=book)

    ad_spec = {
        "kind": "advertisement_card",
        "title": "जाहिरात फलक",
        "language": "mr",
        "headline": "आनंद पुस्तक महोत्सव!",
        "fields": [
            {"role": "date", "label": "दिनांक", "value": "१० ते १५ जानेवारी"},
            {"role": "time", "label": "वेळ", "value": "सकाळी १० ते रात्री ८ वा."},
            {"role": "place", "label": "ठिकाण", "value": "नगर वाचनालय मैदान, पुणे."},
            {"role": "offer", "label": "विशेष सवलत", "value": "बालसाहित्यावर ३०% सूट!"},
        ],
    }
    ad_img = draw_diagram_panel(ad_spec, 520, 480, ctx)
    assert ad_img.size == (520, 480)
    assert ad_img.getbbox() is not None
    ad_path = tmp_path / "ad_card.png"
    ad_img.save(ad_path)
    assert ad_path.stat().st_size > 1000

    pv_spec = {
        "kind": "place_value",
        "title": "स्थानिक किंमत तक्ता",
        "number": 45231,
        "language": "mr",
    }
    pv_img = draw_diagram_panel(pv_spec, 520, 380, ctx)
    assert pv_img.size == (520, 380)
    assert pv_img.getbbox() is not None
    pv_path = tmp_path / "place_value.png"
    pv_img.save(pv_path)
    assert pv_path.stat().st_size > 1000


def test_pedagogy_model_optional_semantic_fields_round_trip():
    from vlp.lessons.pedagogy_plan import PedagogyBeat, VisualIntent

    beat = PedagogyBeat(
        beat_id="b1",
        stage="practice",
        role="independent_practice",
        title="Place Value Check",
        reasoning_steps=["Identify digits", "Group ten-thousands and thousands"],
        misconceptions=["Confusing lakh with ten-thousand"],
        practice_states={"question": "Read 37408", "thinking_pause": True, "answer": "37,408"},
        visual_intent=VisualIntent(
            kind="place_value",
            purpose="Show grouping",
            semantic_roles={"chart": "transform", "expanded": "answer"},
            renderer_requirements=["devanagari_shaping", "diagram_panels"],
        ),
    )
    restored = PedagogyBeat.from_dict(beat.to_dict())
    assert restored.reasoning_steps == beat.reasoning_steps
    assert restored.misconceptions == beat.misconceptions
    assert restored.practice_states["answer"] == "37,408"
    assert restored.visual_intent.semantic_roles == {"chart": "transform", "expanded": "answer"}
    assert restored.visual_intent.renderer_requirements == ["devanagari_shaping", "diagram_panels"]


def test_semantic_answer_leakage_catches_pre_timer_spoiler():
    from vlp.qa.educational_qa import check_semantic_answer_leakage

    leaky = {
        "slides": [
            {
                "id": "s05-practice",
                "kind": "text",
                "stage": "practice",
                "body": ["प्रश्न: ३७४०८ ही पाच अंकी संख्या शब्दांत कशी वाचाल?"],
                "reveal_body": ["उत्तर: सदतीस हजार चारशे आठ."],
                "say": [
                    "q:ही संख्या सदतीस हजार चारशे आठ अशी वाचतात का ते पहा.|0.5",
                    {"timer": 4},
                    "@p_ans ans:बरोबर उत्तर सदतीस हजार चारशे आठ.|0.4",
                ],
            }
        ]
    }
    findings = check_semantic_answer_leakage(leaky)
    assert len(findings) == 1
    assert findings[0].code == "premature_answer_exposure"

    clean = {
        "slides": [
            {
                "id": "s05-practice",
                "kind": "text",
                "stage": "practice",
                "body": ["प्रश्न: ३७४०८ ही पाच अंकी संख्या शब्दांत कशी वाचाल?"],
                "reveal_body": ["उत्तर: सदतीस हजार चारशे आठ."],
                "say": [
                    "q:दिलेली पाच अंकी संख्या स्वतः वाचण्याचा प्रयत्न करा.|0.5",
                    {"timer": 4},
                    "@p_ans ans:बरोबर उत्तर सदतीस हजार चारशे आठ.|0.4",
                ],
            }
        ]
    }
    assert check_semantic_answer_leakage(clean) == []


def test_write_semantic_artifacts_emits_all_four_files(tmp_path: Path):
    import json

    from vlp.qa.semantic_artifacts import write_semantic_artifacts

    lesson = {
        "id": "demo-01",
        "title": "Demo Place Value",
        "language": "mr",
        "theme": "light_whiteboard",
        "meta": {"subject": "maths"},
        "slides": [
            {
                "id": "s01-concept",
                "kind": "text",
                "stage": "concept",
                "visual_asset_plan": {"selected_source": "code_diagram"},
                "visual_intent": {"layout_family": "split_callout", "diagram_spec": {"kind": "place_value"}},
            },
            {
                "id": "s05-practice",
                "kind": "text",
                "stage": "practice",
                "body": ["Read 37408"],
                "reveal_body": ["Answer: thirty-seven thousand four hundred eight"],
                "say": ["q:Try reading this number.|0.5", {"timer": 4}],
            },
        ],
    }
    written = write_semantic_artifacts(tmp_path, lesson)
    assert set(written.keys()) == {
        "semantic-plan.json",
        "visual-scene-plan.json",
        "semantic-coverage.json",
        "renderer-report.json",
    }
    cov = json.loads((tmp_path / "semantic-coverage.json").read_text(encoding="utf-8"))
    assert cov["has_visual_anchor"] is True
    assert cov["answer_leakage_count"] == 0
    rep = json.loads((tmp_path / "renderer-report.json").read_text(encoding="utf-8"))
    assert rep["actual_engine"] == "pillow_ffmpeg"
    assert rep["rendered_diagram_kinds"] == ["place_value"]


def test_renderer_report_reads_meta_visual_engine_and_hyperframes_respects_theme():
    from vlp.qa.semantic_artifacts import build_renderer_report
    from vlp.visuals.visual_engine import render_hyperframes_html

    lesson = {
        "theme": "light_whiteboard",
        "meta": {
            "visual_engine": {
                "requested": "hyperframes",
                "resolved": "pillow_ffmpeg",
                "preferred": "hyperframes",
                "fallback_used": True,
                "fallback_reason": "hyperframes CLI not installed",
            }
        },
        "slides": [],
    }
    rep = build_renderer_report(lesson)
    assert rep["selected_engine"] == "hyperframes"
    assert rep["actual_engine"] == "pillow_ffmpeg"
    assert rep["fallback_used"] is True
    assert "not installed" in rep["fallback_reason"]

    html_light = render_hyperframes_html(
        {
            "heading": "Reading",
            "stage": "concept",
            "points": [f"Point {i}" for i in range(1, 9)],
        },
        language="en",
        theme="light_whiteboard",
    )
    assert 'data-theme="light_whiteboard"' in html_light
    assert "background:#fdfbf7" in html_light
    assert "Point 8" in html_light  # no silent truncation at 6 items


def test_layouts_why_steps_accepts_structured_clues_without_newlines():
    from vlp.render.layouts import Ctx, build

    slide = {
        "kind": "mcq",
        "id": "mcq-structured",
        "q": "Which option is correct?",
        "options": ["One", "Two", "Three", "Four"],
        "answer": 2,
        "why_steps": [
            {
                "cue": "method",
                "kind": "method",
                "items": ["First clue", "Second clue"],
            }
        ],
    }
    book = FontBook(DEFAULT_STYLE, "chai_light", RenderReport())
    th = make_theme("chai_light", book, 1920, 1080)
    ctx = Ctx(th, {"answer": "Answer", "option": "Option", "reveal": "Answer", "thinking": "Think"})
    els = build(slide, ctx)
    why_el = next(el for el in els if el.name == "why")
    im = why_el.draw(0)
    assert im.size[0] > 0 and im.size[1] > 0


def test_populate_semantic_teaching_fields_and_artifacts():
    from vlp.lessons.exam_lesson import _populate_semantic_teaching_fields
    from vlp.qa.semantic_artifacts import build_semantic_plan, build_visual_scene_plan

    slides = [
        {
            "id": "s01-concept",
            "kind": "text",
            "stage": "concept",
            "visual_intent": {"diagram_spec": {"kind": "place_value"}},
            "cue_bindings": [{"cue_id": "r1"}],
        },
        {
            "id": "s04-mcq-1",
            "kind": "mcq",
            "stage": "mcq",
            "q": "43215 मधील हजार स्थान कोणते?",
            "options": ["३", "४", "२", "५"],
            "answer": 1,
            "why_steps": [{"cue": "method", "kind": "method", "items": ["एककपासून मोजा", "चौथा अंक हजार"]}],
            "why_right": "चौथ्या स्थानावर ३ आहे.",
            "why_wrong": {"2": "४ हे दशहजार स्थान आहे."},
            "source_excerpt": "43215",
            "source_slide_ids": ["s01-concept"],
            "say": ["q:प्रश्न वाचा.|0.5", {"timer": 4}],
        },
        {
            "id": "s05-practice",
            "kind": "text",
            "stage": "practice",
            "body": ["37408 वाचा."],
            "reveal_body": ["सदतीस हजार चारशे आठ."],
            "say": ["q:स्वतः प्रयत्न करा.|0.5", {"timer": 4}],
        },
    ]
    _populate_semantic_teaching_fields(slides, language="mr")

    # Concept slide gets diagram semantic role + Marathi/diagram/cue renderer requirements
    assert slides[0]["visual_intent"]["semantic_roles"]["diagram"] == "transform"
    assert {"devanagari_shaping", "diagram_panels", "cue_bindings"} <= set(
        slides[0]["visual_intent"]["renderer_requirements"]
    )

    # MCQ slide gets structured reasoning_steps, practice_states, roles and requirements
    assert slides[1]["reasoning_steps"] == ["एककपासून मोजा", "चौथा अंक हजार"]
    assert slides[1]["practice_states"]["thinking_pause"] is True
    assert slides[1]["practice_states"]["answer"] == 1
    assert slides[1]["visual_intent"]["semantic_roles"]["source"] == "evidence"
    assert slides[1]["visual_intent"]["semantic_roles"]["distractors"] == "mistake"
    assert {"devanagari_shaping", "practice_reveal", "source_context"} <= set(
        slides[1]["visual_intent"]["renderer_requirements"]
    )

    # Practice slide keeps question and reveal strictly separate
    assert slides[2]["practice_states"]["has_separate_reveal"] is True
    assert slides[2]["practice_states"]["answer_reveal"] == ["सदतीस हजार चारशे आठ."]
    assert slides[2]["visual_intent"]["semantic_roles"]["answer_reveal"] == "answer"

    # Artifacts consume the populated fields directly
    lesson = {"id": "demo", "language": "mr", "slides": slides}
    sem_plan = build_semantic_plan(lesson)
    vis_plan = build_visual_scene_plan(lesson)
    assert sem_plan["beats"][1]["reasoning_steps"] == ["एककपासून मोजा", "चौथा अंक हजार"]
    assert vis_plan["scenes"][0]["semantic_roles"] == {"diagram": "transform"}
    assert "diagram_panels" in vis_plan["scenes"][0]["renderer_requirements"]


