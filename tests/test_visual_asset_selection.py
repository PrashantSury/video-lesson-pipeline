"""Visual Asset Selection router: verified crops, code diagrams, contextual layouts, metadata."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from vlp.lessons.exam_lesson import build_syllabus_concept_lesson
from vlp.lessons.lesson import Lesson, validate
from vlp.lessons.teaching_styles import DEFERRED_CAPABILITIES
from vlp.visuals.visual_asset_router import (
    DEFERRED_ASSET_SOURCES,
    SOURCE_CODE_DIAGRAM,
    SOURCE_CONTEXTUAL_LAYOUT,
    SOURCE_TEXTBOOK_CROP,
    evaluate_crop,
)

VOICES = {"mr": {"voice": "mr-IN-AarohiNeural"}, "en": {"voice": "en-IN-NeerjaNeural"}}


def _mr_template() -> dict[str, Any]:
    return {
        "id": "st-2-2",
        "title": "विरुद्धार्थी शब्द",
        "concept": {
            "heading": "विरुद्धार्थी शब्द म्हणजे काय?",
            "points": ["उलट अर्थ असलेले शब्द.", "× चिन्ह वापरतात."],
            "explanation": "दोन शब्दांचे अर्थ उलट असतील तर ते विरुद्धार्थी शब्द.",
        },
        "examples": {
            "heading": "उदाहरणे",
            "items": ["दिवस × रात्र", "आनंद × दुःख", "खरे × खोटे", "जवळ × दूर"],
            "explanation": "या जोड्या परस्परविरुद्ध आहेत.",
        },
        "common_mistake": {
            "heading": "सामान्य चूक",
            "points": ["समानार्थी जोडी निवडणे."],
            "explanation": "विरुद्धार्थी विचारले असता समानार्थी निवडू नका.",
        },
        "mcqs": [{
            "q": "विरुद्धार्थी जोडी निवडा.",
            "options": ["दिवस – सकाळ", "विलंब – घाई", "मोठा – विशाल", "छोटा – लहान"],
            "answer": 2,
            "answer_verified": True,
            "verified_by": "teacher", "paper_ref": "SYNTH-2026",
            "method": "दोन्ही शब्दांचे अर्थ तपासा.",
            "why_right": "विलंब आणि घाई उलट अर्थ आहेत.",
            "why_wrong": {"1": "सकाळ दिवसाचा भाग आहे.", "3": "समानार्थी.", "4": "समानार्थी."},
        }],
    }


def _en_template(title: str = "Fractions") -> dict[str, Any]:
    return {
        "id": "st-x",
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
        "mcqs": [{
            "q": f"Choose the verified answer for {title}.",
            "options": ["Option A", "Option B", "Option C", "Option D"],
            "answer": 2,
            "answer_verified": True,
            "verified_by": "teacher", "paper_ref": "SYNTH-2026",
            "method": "Test each option against the core rule.",
            "why_right": "Option B matches the verified rule directly.",
            "why_wrong": {"1": "Option A breaks the rule.", "3": "Option C is unrelated.",
                          "4": "Option D reverses the rule."},
        }],
    }


def _build(template: dict[str, Any], subject: str, lang: str, title: str, **row_extra: Any) -> dict[str, Any]:
    row = {"id": "1.1", "topic": subject, "objective": title, "unit_weight": 25.0, **row_extra}
    return build_syllabus_concept_lesson(
        template, syllabus_row=row, source_inventory=[{"kind": "syllabus", "status": "FOUND"}],
        language=lang, subject=subject,
    )


def _slide(lesson: dict[str, Any], sid: str) -> dict[str, Any]:
    return next(s for s in lesson["slides"] if s["id"] == sid)


def _crop(**over: Any) -> dict[str, Any]:
    base = {"asset_id": "crop-1", "source_id": "textbook.pdf", "page": 12, "state": "cropped",
            "verified": True, "rights_status": "permitted", "section_id": "concept"}
    base.update(over)
    return base


def _validate(lesson: dict[str, Any], tmp_path: Path) -> list[str]:
    f = tmp_path / "lesson.json"
    f.write_text(json.dumps(lesson, ensure_ascii=False), encoding="utf-8")
    return validate(Lesson.load(f), {}, VOICES)


# ------------------------------------------------------------------ crops


def test_verified_permitted_crop_is_selected_without_attaching_figure() -> None:
    t = _en_template()
    t["textbook_crops"] = [_crop()]
    lesson = _build(t, "science", "en", "Plant Parts")
    plan = _slide(lesson, "s01-concept")["visual_asset_plan"]
    assert plan["selected_source"] == SOURCE_TEXTBOOK_CROP
    assert plan["fallback_action"] == "render_crop"
    assert plan["crop"]["asset_id"] == "crop-1"
    assert "figure" not in _slide(lesson, "s01-concept")


UNUSABLE_CROPS = [
    pytest.param(_crop(verified=False), "unverified_or_missing_rights", id="unverified"),
    pytest.param(_crop(rights_status="unknown"), "unverified_or_missing_rights", id="missing-rights"),
    pytest.param(_crop(rights_status="restricted"), "unverified_or_missing_rights", id="restricted-rights"),
    pytest.param(_crop(state="stale"), "missing_or_stale_asset", id="stale"),
    pytest.param(_crop(state="missing"), "missing_or_stale_asset", id="missing-file"),
    pytest.param(_crop(review_status="pending_human_review"), "unverified_or_missing_rights", id="pending-review"),
    pytest.param(_crop(rejected=True), "unverified_or_missing_rights", id="rejected"),
    pytest.param(_crop(changed=True), "unassigned_or_changed_slide", id="changed-slide"),
    pytest.param(
        _crop(assignment={"target": "s01-concept",
                         "warning": "The previously assigned slide has changed. Please review."}),
                 "unassigned_or_changed_slide", id="assignment-warning"),
]


SLIDE = {"id": "s01-concept", "section_id": "concept"}


@pytest.mark.parametrize(("crop", "reason"), UNUSABLE_CROPS)
def test_unusable_crop_falls_back_and_is_never_auto_verified(crop: dict[str, Any], reason: str) -> None:
    before = copy.deepcopy(crop)
    ev = evaluate_crop(crop, SLIDE)
    assert ev["usable"] is False
    assert ev["fallback_action"] == "text_only"
    assert ev["reason_code"] == reason
    assert crop == before  # evaluation never mutates / verifies the crop record

    t = _en_template()
    t["textbook_crops"] = [crop]
    snapshot = copy.deepcopy(t["textbook_crops"])
    lesson = _build(t, "science", "en", "Plant Parts")
    plan = _slide(lesson, "s01-concept")["visual_asset_plan"]
    assert plan["selected_source"] == SOURCE_CONTEXTUAL_LAYOUT
    assert plan["fallback_action"] == "text_only"
    assert plan["auto_verified"] is False
    assert any(reason in note for note in plan["fallback_notes"])
    assert t["textbook_crops"] == snapshot


def test_crop_only_applies_to_its_assigned_slide() -> None:
    t = _en_template()
    t["textbook_crops"] = [_crop(section_id="examples")]
    lesson = _build(t, "science", "en", "Plant Parts")
    assert _slide(lesson, "s01-concept")["visual_asset_plan"]["selected_source"] == SOURCE_CONTEXTUAL_LAYOUT
    assert _slide(lesson, "s02-examples")["visual_asset_plan"]["selected_source"] == SOURCE_TEXTBOOK_CROP


def test_unassigned_crop_is_not_used() -> None:
    t = _en_template()
    t["textbook_crops"] = [_crop(section_id="")]
    lesson = _build(t, "science", "en", "Plant Parts")
    assert all(s["visual_asset_plan"]["selected_source"] != SOURCE_TEXTBOOK_CROP for s in lesson["slides"])


def test_verified_crop_beats_code_diagram() -> None:
    t = _en_template()
    t["concept"]["diagram"] = {"kind": "fraction_bar", "params": {"numerator": 1, "denominator": 2}}
    t["textbook_crops"] = [_crop()]
    lesson = _build(t, "mathematics", "en", "Fractions")
    assert _slide(lesson, "s01-concept")["visual_asset_plan"]["selected_source"] == SOURCE_TEXTBOOK_CROP
    assert "diagram_spec" not in _slide(lesson, "s01-concept")["visual_intent"]


# ------------------------------------------------------------------ code diagrams


DIAGRAMS = [
    pytest.param("mathematics", "Fractions", "concept",
                 {"kind": "fraction_bar", "params": {"numerator": 3, "denominator": 4}}, "fraction_bar",
                 id="math-fraction-bar"),
    pytest.param("mathematics", "Number Line", "examples",
                 {"kind": "number_line", "params": {"min_value": 0, "max_value": 10,
                                                  "points": [{"value": 2}, {"value": 5}]}},
                 "number_line", id="math-number-line"),
    pytest.param("mathematics", "Place Value", "concept",
                 {"kind": "place_value", "params": {"number": 4527}}, "place_value", id="math-place-value"),
    pytest.param("mathematics", "Triangles", "concept",
                 {"kind": "geometry_figure", "params": {"shape": "triangle"}}, "concept_flow",
                 id="math-geometry"),
    pytest.param("iq", "Number Series", "concept",
                 {"kind": "iq_series", "params": {"steps": [{"label": "2"}, {"label": "4"}, {"label": "6"}, {"label": "8"}]}},
                 "concept_flow", id="iq-series"),
    pytest.param("science", "Water Cycle", "concept",
                 {"kind": "science_cycle",
                  "params": {"stages": [{"name": "Evaporation"}, {"name": "Condensation"},
                                         {"name": "Rain"}]}},
                 "concept_flow", id="science-cycle"),
]

SECTION_SLIDE = {"concept": "s01-concept", "examples": "s02-examples"}


@pytest.mark.parametrize(("subject", "title", "section", "diagram", "panel_kind"), DIAGRAMS)
def test_code_diagram_routing_for_math_iq_science(
    subject: str, title: str, section: str, diagram: dict[str, Any], panel_kind: str, tmp_path: Path,
) -> None:
    t = _en_template(title)
    t[section]["diagram"] = diagram
    lesson = _build(t, subject, "en", title)
    slide = _slide(lesson, SECTION_SLIDE[section])
    plan = slide["visual_asset_plan"]
    assert plan["selected_source"] == SOURCE_CODE_DIAGRAM
    assert plan["diagram"]["kind"] == diagram["kind"]
    assert plan["diagram"]["generator"] == "vlp.visual_diagrams"
    assert plan["diagram"]["provenance_digest"]
    spec = slide["visual_intent"]["diagram_spec"]
    assert spec["kind"] == panel_kind
    assert slide["visual_intent"]["layout_family"] in {"split_callout", "exam_trap_callout"}
    assert _validate(lesson, tmp_path) == []


def test_top_level_diagrams_keyed_by_slide_id() -> None:
    t = _en_template()
    t["diagrams"] = {"s02-examples": {"kind": "fraction_bar", "params": {"numerator": 2, "denominator": 5}}}
    lesson = _build(t, "mathematics", "en", "Fractions")
    assert _slide(lesson, "s02-examples")["visual_asset_plan"]["selected_source"] == SOURCE_CODE_DIAGRAM
    assert _slide(lesson, "s01-concept")["visual_asset_plan"]["selected_source"] == SOURCE_CONTEXTUAL_LAYOUT


BAD_DIAGRAMS = [
    pytest.param({"kind": "fraction_bar", "params": {"numerator": 9, "denominator": 4}}, id="invalid-fraction"),
    pytest.param({"kind": "number_line", "params": {}}, id="missing-range"),
    pytest.param({"kind": "not_a_diagram", "params": {}}, id="unknown-kind"),
    pytest.param({"params": {"numerator": 1, "denominator": 2}}, id="missing-kind"),
]


@pytest.mark.parametrize("diagram", BAD_DIAGRAMS)
def test_invalid_diagram_spec_falls_back_to_contextual_layout(diagram: dict[str, Any]) -> None:
    t = _en_template()
    t["concept"]["diagram"] = diagram
    lesson = _build(t, "mathematics", "en", "Fractions")
    slide = _slide(lesson, "s01-concept")
    plan = slide["visual_asset_plan"]
    assert plan["selected_source"] == SOURCE_CONTEXTUAL_LAYOUT
    assert any(n.startswith("diagram:") for n in plan["fallback_notes"])
    assert "diagram_spec" not in slide["visual_intent"]


def test_math_without_diagram_data_does_not_invent_diagram() -> None:
    lesson = _build(_en_template(), "mathematics", "en", "Fractions")
    assert lesson["meta"]["visual_asset_plan"]["counts"][SOURCE_CODE_DIAGRAM] == 0


def test_pedagogy_plan_signal_supplies_diagram_semantics() -> None:
    t = _en_template("Number Line")
    t["pedagogy_plan"] = {"beats": [{
        "stage": "concept",
        "visual_intent": {"kind": "number_array", "purpose": "Show jumps",
                          "semantic": {"min_value": 0, "max_value": 20, "points": [{"value": 4}]}},
    }]}
    lesson = _build(t, "mathematics", "en", "Number Line")
    plan = _slide(lesson, "s01-concept")["visual_asset_plan"]
    assert plan["selected_source"] == SOURCE_CODE_DIAGRAM
    assert plan["pedagogy_visual_intent"]["kind"] == "number_array"
    assert lesson["meta"]["visual_asset_plan"]["pedagogy_plan_signals"] == 1


def test_pedagogy_crop_required_without_verified_crop_records_text_only() -> None:
    t = _en_template("Plant Parts")
    t["pedagogy_plan"] = {"beats": [{"stage": "examples", "visual_intent": {"kind": "source_excerpt",
                                                                         "crop_required": True}}]}
    lesson = _build(t, "science", "en", "Plant Parts")
    plan = _slide(lesson, "s02-examples")["visual_asset_plan"]
    assert plan["selected_source"] == SOURCE_CONTEXTUAL_LAYOUT
    assert plan["fallback_action"] == "text_only"


# ------------------------------------------------------------------ language contextual layouts


def test_marathi_vocabulary_uses_contextual_layouts(tmp_path: Path) -> None:
    lesson = _build(_mr_template(), "marathi", "mr", "विरुद्धार्थी शब्द", id="2.2")
    fams = {s["id"]: s["visual_asset_plan"]["layout_family"] for s in lesson["slides"]}
    assert fams["s01-concept"] == "split_callout"
    assert fams["s02-examples"] == "pair_card_grid"
    assert fams["s03-common-mistake"] == "exam_trap_callout"
    assert fams["s06-revision"] == "takeaway_checklist"
    assert {s["stage"] for s in lesson["slides"]} >= {"practice", "revision"}
    for s in lesson["slides"]:
        if s["id"] == "s01-concept":
            assert s["visual_asset_plan"]["selected_source"] == SOURCE_CODE_DIAGRAM
            assert s["visual_asset_plan"]["diagram"]["kind"] == "language_structure"
        else:
            assert s["visual_asset_plan"]["selected_source"] == SOURCE_CONTEXTUAL_LAYOUT
            assert "diagram_spec" not in (s.get("visual_intent") or {})
    assert _validate(lesson, tmp_path) == []


def test_marathi_ignores_non_language_diagram_request() -> None:
    t = _mr_template()
    t["concept"]["diagram"] = {"kind": "fraction_bar", "params": {"numerator": 1, "denominator": 2}}
    lesson = _build(t, "marathi", "mr", "विरुद्धार्थी शब्द")
    plan = _slide(lesson, "s01-concept")["visual_asset_plan"]
    assert plan["selected_source"] == SOURCE_CONTEXTUAL_LAYOUT
    assert "language subject" in " ".join(plan["fallback_notes"])


# ------------------------------------------------------------------ metadata


def test_plan_metadata_and_deferred_flags() -> None:
    lesson = _build(_mr_template(), "marathi", "mr", "विरुद्धार्थी शब्द")
    summary = lesson["meta"]["visual_asset_plan"]
    assert summary["priority_order"] == [SOURCE_TEXTBOOK_CROP, SOURCE_CODE_DIAGRAM, SOURCE_CONTEXTUAL_LAYOUT]
    assert sum(summary["counts"].values()) == len(lesson["slides"])
    assert set(summary["deferred"]) == {"reusable_asset_library", "optional_image_ai"}
    assert summary["deferred"]["optional_image_ai"] == DEFERRED_CAPABILITIES["ai_illustrations"]
    assert summary["deferred"]["reusable_asset_library"] == DEFERRED_CAPABILITIES["custom_characters"]
    assert "visual_asset_selection" in lesson["meta"]["capability_report"]["active"]
    for s in lesson["slides"]:
        plan = s["visual_asset_plan"]
        for key in ("selected_source", "reason", "fallback_action", "candidates", "deferred"):
            assert key in plan
        assert plan["deferred"] == DEFERRED_ASSET_SOURCES
        assert plan["auto_verified"] is False


def test_selection_is_deterministic() -> None:
    a = _build(_mr_template(), "marathi", "mr", "विरुद्धार्थी शब्द")
    b = _build(_mr_template(), "marathi", "mr", "विरुद्धार्थी शब्द")
    assert json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


# ------------------------------------------------------------------ end-to-end across subjects


E2E = [
    ("marathi", "mr", "विरुद्धार्थी शब्द"),
    ("english", "en", "Antonyms"),
    ("mathematics", "en", "Fractions"),
    ("iq", "en", "Number Series"),
    ("science", "en", "Water Cycle"),
]


@pytest.mark.parametrize(("subject", "lang", "title"), E2E)
def test_build_syllabus_concept_lesson_integration_across_subjects(
    subject: str, lang: str, title: str, tmp_path: Path,
) -> None:
    t = _mr_template() if lang == "mr" else _en_template(title)
    if subject in {"mathematics", "iq", "science"}:
        t["concept"]["diagram"] = {
            "mathematics": {"kind": "fraction_bar", "params": {"numerator": 1, "denominator": 3}},
            "iq": {"kind": "iq_series", "params": {"steps": [{"label": "1"}, {"label": "3"}, {"label": "5"}, {"label": "7"}]}},
            "science": {"kind": "science_cycle", "params": {"stages": [{"name": "Egg"}, {"name": "Larva"}, {"name": "Adult"}]}},
        }[subject]
    t["textbook_crops"] = [_crop(section_id="common_mistake", verified=False)]
    lesson = _build(t, subject, lang, title)
    assert lesson["meta"]["render_blocked"] is False
    plans = {s["id"]: s["visual_asset_plan"]["selected_source"] for s in lesson["slides"]}
    assert plans["s03-common-mistake"] == SOURCE_CONTEXTUAL_LAYOUT
    if subject in {"mathematics", "iq", "science"} or (subject == "marathi" and "विरुद्धार्थी" in title):
        assert plans["s01-concept"] == SOURCE_CODE_DIAGRAM
    else:
        assert plans["s01-concept"] == SOURCE_CONTEXTUAL_LAYOUT
    assert _validate(lesson, tmp_path) == []


def _ctx() -> Any:
    from vlp.config import Project
    from vlp.render.layouts import Ctx
    from vlp.render.text import FontBook
    from vlp.render.theme import make_theme

    style = Project(Path(__file__).resolve().parents[1]).style()
    book = FontBook(style, "chai_light")
    return Ctx(make_theme("chai_light", book, 1920, 1080), {})


def test_renderer_draws_selected_diagram_and_falls_back_cleanly() -> None:
    from vlp.render.layouts import build

    t = _en_template()
    t["concept"]["diagram"] = {"kind": "fraction_bar", "params": {"numerator": 3, "denominator": 4}}
    lesson = _build(t, "mathematics", "en", "Fractions")
    ctx = _ctx()

    concept = _slide(lesson, "s01-concept")
    names = [el.name for el in build(concept, ctx)]
    assert "v2-diagram" in names
    for el in build(concept, ctx):
        assert el.image(0).width > 0

    # Malformed diagram spec: renderer falls back to the contextual callout without crashing.
    broken = copy.deepcopy(concept)
    broken["visual_intent"]["diagram_spec"] = "not-a-dict"
    broken_names = [el.name for el in build(broken, ctx)]
    assert "v2-diagram" not in broken_names
    assert broken_names

    # Marathi antonyms draws a language_structure diagram on s01-concept; other slides stay contextual.
    mr = _build(_mr_template(), "marathi", "mr", "विरुद्धार्थी शब्द", id="2.2")
    for s in mr["slides"]:
        names_mr = [el.name for el in build(s, ctx)]
        if s["id"] == "s01-concept":
            assert "v2-diagram" in names_mr
        else:
            assert "v2-diagram" not in names_mr


# ------------------------------------------------------------------ icons, animation, practice spoiler


def test_vector_icon_resolution_and_rendering() -> None:
    from vlp.render.icons import ICON_KEYS, draw_icon, resolve_word_icon

    expected = {
        "दिवस": "sun",
        "रात्र": "moon",
        "आनंद": "happy",
        "दुःख": "sad",
        "खरे": "check_badge",
        "खोटे": "cross_badge",
        "विलंब": "slow_clock",
        "घाई": "fast_bolt",
        "____": "question_badge",
    }
    for word, key in expected.items():
        assert resolve_word_icon(word) == key

    for key in ICON_KEYS:
        im = draw_icon(key, 56)
        assert im.mode == "RGBA"
        assert im.size == (56, 56)
        assert im.getchannel("A").getbbox() is not None

    mr = _build(_mr_template(), "marathi", "mr", "विरुद्धार्थी शब्द")
    summary = mr["meta"]["visual_asset_plan"]
    assert summary["reusable_asset_library"]["status"] == "built_in_vector_icons"
    assert "sun" in summary["icon_keys"]
    assert "moon" in summary["icon_keys"]
    ex_slide = _slide(mr, "s02-examples")
    assert "sun" in ex_slide["visual_asset_plan"]["icon_keys"]
    assert "moon" in ex_slide["visual_asset_plan"]["icon_keys"]


def test_animated_cue_timing_and_1080p_render(tmp_path: Path) -> None:
    from vlp.config import Project
    from vlp.render.compositor import POP, POP_STEPS, Compositor

    mr = _build(_mr_template(), "marathi", "mr", "विरुद्धार्थी शब्द")
    path = tmp_path / "lesson.json"
    path.write_text(json.dumps(mr, ensure_ascii=False), encoding="utf-8")
    style = Project(Path(__file__).resolve().parents[1]).style()
    comp = Compositor(Lesson.load(path), style, "chai_light")
    timing = {"start": 0.0, "end": 12.0, "cues": {"b1": 1.0, "b2": 4.0, "b3": 7.0, "b4": 9.0}, "timers": []}
    built = comp.build_slide(1, timing)
    ev = comp.events(built)
    # Entrance keyframes for b1 at 1.0s over POP=0.35s
    for step in (*POP_STEPS[1:], POP):
        assert any(abs(t - (1.0 + step)) < 1e-6 for t in ev)
    # Render frames at entrance mid-animation and settled state at 1080p
    mid = comp.frame(built, 1.14)
    settled = comp.frame(built, 1.60)
    assert mid.size == (1920, 1080)
    assert settled.size == (1920, 1080)
    assert mid.tobytes() != settled.tobytes()


def test_series_practice_reserves_unseen_problem_and_hides_solution() -> None:
    template = _mr_template()
    worked = "प्रश्न/उदाहरण → २, ४, ६, ? → उत्तर ८"
    fresh = "प्रश्न/उदाहरण → ५, १०, १५, ? → उत्तर २०"
    template["examples"]["items"] = [worked, fresh]
    template["practice"] = {"items": ["2, 4, 6, ? → 8"]}
    lesson = _build(template, "intelligence", "mr", "संख्यामालिका")
    assert _slide(lesson, "s02-examples")["points"] == [worked]
    practice = _slide(lesson, "s05-practice")
    assert practice["points"] == ["५, १०, १५, ?"]
    assert practice["reveal_body"] == [fresh]
    assert "वीस" in practice["say"][-1]
    assert "वीस" not in str(practice["say"][:-1])
    template["examples"]["items"] = [worked]
    lesson = _build(template, "intelligence", "mr", "संख्यामालिका")
    assert all(s["stage"] != "practice" for s in lesson["slides"])


def test_practice_slide_masks_answers_before_timer_and_reveals_after(tmp_path: Path) -> None:
    from vlp.render.layouts import build

    mr = _build(_mr_template(), "marathi", "mr", "विरुद्धार्थी शब्द")
    assert _validate(mr, tmp_path) == []

    p_slide = _slide(mr, "s05-practice")
    assert p_slide["body"] == ["खरे × ____", "जवळ × ____"]
    assert p_slide["reveal_body"] == ["खरे × खोटे", "जवळ × दूर"]
    assert p_slide["reveal_cue"] == "p_ans"

    # Answers must not leak into pre-timer narration or visible body
    say = p_slide["say"]
    timer_idx = next(i for i, item in enumerate(say) if isinstance(item, dict) and item.get("timer"))
    pre_timer_say = " ".join(str(x) for x in say[:timer_idx])
    post_timer_say = " ".join(str(x) for x in say[timer_idx + 1 :])
    assert "खोटे" not in pre_timer_say
    assert "दूर" not in pre_timer_say
    assert "@p_ans" in post_timer_say
    assert "खोटे" in post_timer_say

    # Renderer switches b1 from masked (v in {0,1}) before p_ans to revealed (v==2) at/after p_ans
    ctx = _ctx()
    els = {el.name: el for el in build(p_slide, ctx)}
    b1 = els["b1"]
    cues = {"b1": 1.0, "b2": 3.0, "p_ans": 10.0}
    assert b1.variant_at(5.0, cues) in (0, 1)
    assert b1.variant_at(10.0, cues) == 2
    assert b1.image(0).tobytes() != b1.image(2).tobytes()
