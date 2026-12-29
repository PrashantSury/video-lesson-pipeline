"""Integration tests covering Execution Order Steps 2-9 fixes on main."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from vlp.ai import ai_enhancer
from vlp.lessons import exam_lesson
from vlp.qa import educational_qa, qa
from vlp.visuals import visual_asset_router


def _base_syllabus_lesson(**meta_extra: Any) -> dict[str, Any]:
    return {
        "id": "st-1-1",
        "title": "उतारा व त्यावर आधारित प्रश्न",
        "meta": {"lesson_mode": "syllabus_concept", **meta_extra},
        "slides": [
            {
                "id": "s01-concept",
                "stage": "concept",
                "kind": "text",
                "heading": "संकल्पना",
                "points": ["उतारा काळजीपूर्वक वाचा."],
                "body": ["उतारा काळजीपूर्वक वाचा."],
            },
            {
                "id": "s02-examples",
                "stage": "examples",
                "kind": "text",
                "heading": "उदाहरणे",
                "points": ["छोटा लेख वाचून विचारलेल्या प्रश्नांची उत्तरे शोधणे."],
            },
            {
                "id": "s03-common-mistake",
                "stage": "common_mistake",
                "kind": "text",
                "heading": "सामान्य चूक",
                "points": ["प्रश्न अर्धवट वाचू नका."],
            },
            {
                "id": "s04-mcq-1",
                "stage": "mcq",
                "kind": "mcq",
                "q": "योग्य पर्याय कोणता?",
                "options": ["अ", "ब", "क", "ड"],
                "answer": 1,
                "paper_ref": "synthetic-2026-Q1",
                "answer_verification": {"status": "human_verified"},
                "method": "उताऱ्यातील ओळ तपासा.",
                "why_right": "हा पर्याय बरोबर आहे.",
                "why_wrong": {"2": "जुळत नाही.", "3": "जुळत नाही.", "4": "जुळत नाही."},
            },
        ],
    }


def test_qa_slide_display_text_deduplicates_body_and_points() -> None:
    slide = {
        "heading": "मुख्य मुद्दा",
        "points": ["दिवस × रात्र", "आनंद × दुःख"],
        "body": ["दिवस × रात्र", "आनंद × दुःख"],
    }
    text = qa._slide_display_text(slide)
    assert text.count("दिवस × रात्र") == 1
    assert text.count("आनंद × दुःख") == 1


def test_educational_qa_flags_ocr_filler_and_missing_passage() -> None:
    lesson = _base_syllabus_lesson(concept_family="comprehension_passage")
    lesson["slides"][3]["q"] = "पुढीलपैकी कोणता शब्द? कः"
    findings = educational_qa.check_lesson_structure_and_explanations(lesson)
    codes = {f.code for f in findings}
    assert "ocr_artifact_detected" in codes
    assert "filler_example" in codes
    assert "missing_source_passage" in codes


def test_educational_qa_flags_contradictory_rationale_only_on_positive_stem() -> None:
    pos = _base_syllabus_lesson()
    pos["slides"][3]["why_right"] = "हा पर्याय उताऱ्यातील माहितीनुसार चुकीचा आहे."
    pos_codes = {f.code for f in educational_qa.check_lesson_structure_and_explanations(pos)}
    assert "contradictory_rationale" in pos_codes

    neg = _base_syllabus_lesson()
    neg["slides"][3]["q"] = "पुढीलपैकी कोणते विधान अयोग्य आहे?"
    neg["slides"][3]["why_right"] = "हे विधान उताऱ्यातील माहितीनुसार चुकीचे आहे, म्हणून हा पर्याय योग्य आहे."
    neg_codes = {f.code for f in educational_qa.check_lesson_structure_and_explanations(neg)}
    assert "contradictory_rationale" not in neg_codes


def test_visual_asset_router_allows_valid_code_diagram_for_language_subjects() -> None:
    slide = {
        "id": "s01-concept",
        "stage": "concept",
        "kind": "text",
        "heading": "उतारा आकलन पायऱ्या",
        "visual_intent": {"layout_family": "split_callout"},
    }
    plan = visual_asset_router.plan_slide_visual_asset(
        slide,
        subject="marathi",
        language="mr",
        concept_family="comprehension_passage",
        diagram_requests={
            "concept": {
                "kind": "science_cycle",
                "title": "उतारा वाचण्याच्या पायऱ्या",
                "params": {
                    "stages": [
                        {"name": "वाचन"},
                        {"name": "मुख्य शब्द"},
                        {"name": "तुलना"},
                        {"name": "उत्तर"},
                    ]
                },
            }
        },
    )
    assert plan["selected_source"] == visual_asset_router.SOURCE_CODE_DIAGRAM
    assert plan["concept_family"] == "comprehension_passage"


def test_syllabus_lesson_populates_resolved_concept_family() -> None:
    template = {
        "concept": {"heading": "उतारा आकलन", "points": ["मुख्य ओळ शोधा."], "explanation": "सविस्तर स्पष्टीकरण."},
        "examples": {"heading": "उदाहरणे", "items": ["सकाळ -> उजेड"], "explanation": "उदाहरण स्पष्टीकरण."},
        "common_mistake": {"heading": "चूक", "points": ["घाई करू नका."], "explanation": "चूक स्पष्टीकरण."},
        "mcqs": [],
    }
    lesson = exam_lesson.build_syllabus_concept_lesson(
        template,
        syllabus_row={"id": "1.1", "objective": "उतारा व त्यावर आधारित प्रश्न", "topic": "आकलन", "unit_weight": 24.0},
        source_inventory=[],
        language="mr",
        subject="marathi",
    )
    plan = lesson["meta"]["visual_asset_plan"]
    assert plan["concept_family"] == "comprehension_passage"


def test_source_intelligence_stops_option_before_ocr_footer_and_next_question() -> None:
    from vlp.sources.source_intelligence import _parse_options_from_block

    lines = [
        "कोकणची राणी कोणाला म्हटले आहे?",
        "(1) गाडी (2) बाग (3) मुलगी (4) रेल्वे 0101-न्चक्षाब्षंपा 5९-4 35 0732 म.1.0. ६२% र र १",
        "19. पुढीलपैकी 'विशेषण विशेष्य' यांची अयोग्य जोडी असलेला पर्याय निवडा. श्र हिरवीगार शिवारे र",
    ]
    stem, options = _parse_options_from_block(lines)
    assert "कोकणची राणी" in stem
    assert len(options) == 4
    assert options[3] == "रेल्वे"
    assert "0101-" not in options[3]
    assert "पुढीलपैकी" not in options[3]


def test_educational_qa_flags_pdf_footer_and_next_question_leak() -> None:
    lesson = _base_syllabus_lesson()
    lesson["slides"][3]["options"][3] = (
        "रेल्वे 0101-न्चक्षाब्षंपा 5९-4 35 0732 म.1.0. ६२% 19. पुढीलपैकी अयोग्य जोडी निवडा."
    )
    codes = {f.code for f in educational_qa.check_lesson_structure_and_explanations(lesson)}
    assert "ocr_artifact_detected" in codes


def test_educational_qa_flags_long_option_and_mixed_ocr_digits() -> None:
    lesson = _base_syllabus_lesson()
    lesson["slides"][3]["options"][1] = "बाग न्यारी चव ट्र त दाट राई 1११९"
    lesson["slides"][3]["options"][2] = "क" * 125
    codes = {f.code for f in educational_qa.check_lesson_structure_and_explanations(lesson)}
    assert "ocr_artifact_detected" in codes
    assert "mcq_option_too_long" in codes


def test_source_intelligence_strips_mixed_ocr_trailing_noise() -> None:
    from vlp.sources.source_intelligence import _clean_line

    assert _clean_line("हळू 2४%) ४६)") == "हळू"
    assert _clean_line("मुलगी दा 1११९") == "मुलगी दा"


def test_ai_enhancer_deterministic_consent_cache_and_quota(tmp_path: Path, monkeypatch: Any) -> None:
    # 1. Deterministic mode makes zero AI calls.
    det = ai_enhancer.draft_missing_lesson_explanations(
        {"template": {}},
        objective_id="st-1-1",
        source_digest="abc",
        authoring_mode="deterministic",
        cache_dir=tmp_path,
    )
    assert det["ok"] is True
    assert det["authoring_mode"] == "deterministic"
    assert det["cached"] is False

    # 2. Cloud hybrid requires explicit external consent.
    blocked = ai_enhancer.draft_missing_lesson_explanations(
        {"template": {}},
        objective_id="st-1-1",
        source_digest="abc",
        authoring_mode="cloud_hybrid",
        provider="groq",
        external_consent=False,
        cache_dir=tmp_path,
    )
    assert blocked["ok"] is False
    assert blocked["provenance"]["blocked_reason"] == "consent_required"

    # 3. Cache avoids duplicate provider calls and quota increments once.
    calls = {"n": 0}

    def fake_cloud(*args: Any, **kwargs: Any) -> dict[str, Any]:
        calls["n"] += 1
        return {
            "ok": True,
            "provider": "groq",
            "model": "openai/gpt-oss-20b",
            "filled_fields": ["concept.explanation"],
            "warnings": [],
            "lesson": {"template": {"concept": {"explanation": "draft"}}},
        }

    monkeypatch.setattr(ai_enhancer.cloud_explainer, "draft_missing_explanations_cloud", fake_cloud)
    first = ai_enhancer.draft_missing_lesson_explanations(
        {"template": {}},
        objective_id="st-1-1",
        source_digest="digest1",
        authoring_mode="cloud_hybrid",
        provider="groq",
        external_consent=True,
        cache_dir=tmp_path,
    )
    second = ai_enhancer.draft_missing_lesson_explanations(
        {"template": {}},
        objective_id="st-1-1",
        source_digest="digest1",
        authoring_mode="cloud_hybrid",
        provider="groq",
        external_consent=True,
        cache_dir=tmp_path,
    )
    assert first["ok"] is True and first["cached"] is False
    assert second["ok"] is True and second["cached"] is True
    assert calls["n"] == 1
    assert ai_enhancer.read_quota_status(tmp_path)["providers"]["groq"]["used"] == 1

    # 4. Advisory QA never overrides deterministic blocking findings.
    adv = ai_enhancer.advisory_educational_qa_findings(
        {"meta": {}},
        deterministic_findings=[{"code": "ocr_artifact_detected", "severity": "blocking", "message": "bad"}],
    )
    assert adv["authoritative_gate"] == "deterministic"
    assert adv["release_blocked"] is True
    assert adv["blocking_count"] == 1


def test_source_passage_preserved_before_mcqs_and_mistake_not_raw_revision() -> None:
    template = {
        "passage": "मुरली हा एक गुराखी होता.\nत्याने एक चिमुकला पक्षी पाहिला.\nआईने जखमेवर हळद लावली.",
        "concept": {"heading": "उतारा आकलन", "points": ["मुख्य ओळ शोधा."], "explanation": "सविस्तर स्पष्टीकरण."},
        "examples": {"heading": "उदाहरणे", "items": ["मुरली -> गुराखी"], "explanation": "उदाहरण स्पष्टीकरण."},
        "common_mistake": {
            "heading": "सामान्य चूक",
            "points": ["विरुद्धार्थी विचारले असताना समानार्थी जोडी निवडणे."],
            "explanation": "प्रत्येक पर्याय नीट तपासा.",
        },
        "mcqs": [
            {
                "q": "मुरली कोण होता?",
                "options": ["शेतकरी", "गुराखी", "शिक्षक", "वैद्य"],
                "answer": 2,
                "paper_ref": "synthetic-2026-Q1",
                "method": "उताऱ्यातील पहिली ओळ वाचा.",
                "why_right": "पहिल्या ओळीत मुरली गुराखी असल्याचे लिहिले आहे.",
                "why_wrong": {"1": "उल्लेख नाही.", "3": "उल्लेख नाही.", "4": "उल्लेख नाही."},
            }
        ],
    }
    lesson = exam_lesson.build_syllabus_concept_lesson(
        template,
        syllabus_row={"id": "1.1", "objective": "उतारा व त्यावर आधारित प्रश्न", "topic": "आकलन", "unit_weight": 24.0},
        source_inventory=[],
        language="mr",
        subject="marathi",
    )
    ids = [s["id"] for s in lesson["slides"]]
    assert "s00-source-1" in ids
    assert ids.index("s00-source-1") < ids.index("s04-mcq-1")
    mcq_slide = next(s for s in lesson["slides"] if s["id"] == "s04-mcq-1")
    assert "मुरली" in mcq_slide.get("source_excerpt", "")
    recap_slide = next(s for s in lesson["slides"] if s["id"] == "s06-revision")
    assert any(item.startswith("टाळा: ") for item in recap_slide["items"])
    assert "विरुद्धार्थी विचारले असताना समानार्थी जोडी निवडणे." not in recap_slide["items"]


def test_educational_qa_blocks_missing_passage_and_raw_mistake_revision() -> None:
    lesson = _base_syllabus_lesson(concept_family="comprehension_passage")
    lesson["slides"].append({
        "id": "s06-revision",
        "kind": "recap",
        "stage": "revision",
        "items": ["प्रश्न अर्धवट वाचू नका.", "विरुद्धार्थी विचारले असताना समानार्थी जोडी निवडणे."],
    })
    lesson["slides"][2]["points"].append("विरुद्धार्थी विचारले असताना समानार्थी जोडी निवडणे.")
    findings = educational_qa.check_lesson_structure_and_explanations(lesson)
    by_code = {f.code: f.severity for f in findings}
    assert by_code.get("missing_source_passage") == "blocking"
    assert by_code.get("mistake_as_revision_takeaway") == "blocking"


def test_openrouter_free_tier_guard_and_multi_engine_recommendations(tmp_path: Path, monkeypatch: Any) -> None:
    from vlp.ai import cloud_explainer

    # 1. Free-only model slug guard rejects paid models.
    assert cloud_explainer.is_free_openrouter_model("openrouter/free") is True
    assert cloud_explainer.is_free_openrouter_model("meta-llama/llama-3.3-70b-instruct:free") is True
    assert cloud_explainer.is_free_openrouter_model("openai/gpt-4o") is False

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key")
    rejected = cloud_explainer.call_cloud_json("{}", provider="openrouter", model="openai/gpt-4o")
    assert rejected["ok"] is False
    assert "not free-tier" in rejected["error"]

    # 2. Quota cap for OpenRouter matches official standard free tier (50 RPD).
    quota = ai_enhancer.read_quota_status(tmp_path)["providers"]
    assert quota["openrouter"]["limit"] == 50

    # 3. Validate engine recommendations filters out unsupported values.
    val = ai_enhancer.validate_engine_recommendations({
        "teaching_style": "storytelling",
        "layout_family": "nonexistent_layout",
        "diagram_kind": "concept_flow",
        "pedagogy_focus": ["Show passage before MCQ"],
    })
    assert val["accepted"]["teaching_style"] == "storytelling"
    assert val["accepted"]["diagram_kind"] == "concept_flow"
    assert "layout_family" not in val["accepted"]
    assert any(r["field"] == "layout_family" for r in val["rejected"])

    # 4. Deterministic recommendation call makes zero LLM calls.
    det = ai_enhancer.recommend_pedagogy_and_visuals(
        objective_id="1.1",
        objective_title="उतारा आकलन",
        subject="marathi",
        authoring_mode="deterministic",
        cache_dir=tmp_path,
    )
    assert det["ok"] is True
    assert det["provider"] == "none"
    assert det["recommendations"] == {}

    # 5. Cloud recommendation call uses shared call_cloud_json and caches.
    calls = {"n": 0}

    def fake_json(*args: Any, **kwargs: Any) -> dict[str, Any]:
        calls["n"] += 1
        return {
            "ok": True,
            "provider": "openrouter",
            "model": "openrouter/free",
            "data": {"teaching_style": "storytelling", "layout_family": "split_callout", "diagram_kind": "invalid"},
            "error": "",
        }

    monkeypatch.setattr(ai_enhancer.cloud_explainer, "call_cloud_json", fake_json)
    r1 = ai_enhancer.recommend_pedagogy_and_visuals(
        objective_id="1.1",
        objective_title="उतारा आकलन",
        subject="marathi",
        concept_family="comprehension_passage",
        source_digest="d1",
        authoring_mode="cloud_hybrid",
        provider="openrouter",
        external_consent=True,
        cache_dir=tmp_path,
    )
    r2 = ai_enhancer.recommend_pedagogy_and_visuals(
        objective_id="1.1",
        objective_title="उतारा आकलन",
        subject="marathi",
        concept_family="comprehension_passage",
        source_digest="d1",
        authoring_mode="cloud_hybrid",
        provider="openrouter",
        external_consent=True,
        cache_dir=tmp_path,
    )
    assert r1["ok"] is True and r1["cached"] is False
    assert r2["ok"] is True and r2["cached"] is True
    assert r1["recommendations"]["teaching_style"] == "storytelling"
    assert "diagram_kind" not in r1["recommendations"]
    assert calls["n"] == 1
    assert ai_enhancer.read_quota_status(tmp_path)["providers"]["openrouter"]["used"] == 1


def test_adaptive_duration_budget_allows_justified_over_six_minutes() -> None:
    from vlp.lessons import depth_profiles

    std = depth_profiles.duration_budget_for_syllabus_weight(24.0, None)
    assert 180 <= std["target_seconds"] <= 360
    assert std["exceeds_six_minutes_justified"] is False

    rich = depth_profiles.duration_budget_for_syllabus_weight(
        32.0,
        None,
        concept_complexity="high",
        source_length_lines=10,
        worked_examples_count=6,
        assessment_items_count=5,
    )
    assert rich["target_seconds"] > 360
    assert rich["max_seconds"] <= 720
    assert rich["exceeds_six_minutes_justified"] is True
    assert "source_material(10_lines)" in rich["duration_justification"]
    assert "worked_examples(6)" in rich["duration_justification"]
    assert "assessment_practice(5_items)" in rich["duration_justification"]
    assert rich["no_padding"] is True


def test_mcq_supporting_passage_is_promoted_to_visible_source_slide() -> None:
    template = {
        "concept": {"heading": "उतारा आकलन", "points": ["मुख्य ओळ शोधा."], "explanation": "सविस्तर स्पष्टीकरण."},
        "examples": {"heading": "उदाहरणे", "items": ["मुरली -> गुराखी"], "explanation": "उदाहरण स्पष्टीकरण."},
        "common_mistake": {"heading": "चूक", "points": ["प्रश्न अर्धवट वाचू नका."], "explanation": "नीट वाचा."},
        "mcqs": [
            {
                "q": "मुरली कोण होता?",
                "options": ["शेतकरी", "गुराखी", "शिक्षक", "वैद्य"],
                "answer": 2,
                "paper_ref": "synthetic-2026-Q1",
                "supporting_passage": "एकदा रानात गुरे चारताना मुरलीला एक सुंदर निळा पक्षी दिसला.\nत्याने त्या पक्ष्याला घरी नेले.",
                "method": "उताऱ्यातील ओळ वाचा.",
                "why_right": "पहिल्या ओळीत मुरली गुरे चारणारा म्हणजे गुराखी असल्याचे सांगितले आहे.",
                "why_wrong": {"1": "उल्लेख नाही.", "3": "उल्लेख नाही.", "4": "उल्लेख नाही."},
            }
        ],
    }
    lesson = exam_lesson.build_syllabus_concept_lesson(
        template,
        syllabus_row={"id": "1.1", "objective": "उतारा व त्यावर आधारित प्रश्न", "topic": "आकलन", "unit_weight": 24.0},
        source_inventory=[],
        language="mr",
        subject="marathi",
    )
    ids = [s["id"] for s in lesson["slides"]]
    assert "s00-source-1" in ids
    assert ids.index("s00-source-1") < ids.index("s04-mcq-1")
    codes = {f.code for f in educational_qa.check_lesson_structure_and_explanations(lesson)}
    assert "missing_source_passage" not in codes


def test_auto_concept_diagrams_wire_comprehension_and_antonyms_without_overriding_teacher() -> None:
    # 1. Comprehension gets a validated 4-step timeline code_diagram on concept stage.
    comp_tpl = {
        "passage": "मुरली हा गुराखी होता.",
        "concept": {"heading": "उतारा आकलन", "points": ["मुख्य ओळ शोधा."], "explanation": "सविस्तर स्पष्टीकरण."},
        "examples": {"heading": "उदाहरणे", "items": ["मुरली -> गुराखी"], "explanation": "उदाहरण."},
        "common_mistake": {"heading": "चूक", "points": ["घाई करू नका."], "explanation": "नीट वाचा."},
        "mcqs": [],
    }
    comp_lesson = exam_lesson.build_syllabus_concept_lesson(
        comp_tpl,
        syllabus_row={"id": "1.1", "objective": "उतारा व त्यावर आधारित प्रश्न", "topic": "आकलन", "unit_weight": 24.0},
        source_inventory=[],
        language="mr",
        subject="marathi",
    )
    comp_plan = comp_lesson["meta"]["visual_asset_plan"]
    assert comp_plan["counts"]["code_diagram"] >= 1
    c_slide = next(s for s in comp_lesson["slides"] if s["id"] == "s01-concept")
    assert c_slide["visual_asset_plan"]["selected_source"] == visual_asset_router.SOURCE_CODE_DIAGRAM
    assert c_slide["visual_asset_plan"]["diagram"]["kind"] == "timeline"
    assert c_slide["visual_asset_plan"]["render_spec"]["nodes"] == [
        "वाचन",
        "प्रश्न ओळखा",
        "पुरावा शोधा",
        "पर्याय तपासा",
    ]

    # 2. Antonyms gets a validated language_structure diagram using the lesson's real first pair.
    ant_tpl = {
        "concept": {"heading": "विरुद्धार्थी शब्द", "points": ["उलट अर्थ असणारे शब्द."], "explanation": "सविस्तर."},
        "examples": {"heading": "उदाहरणे", "items": ["दिवस × रात्र", "आनंद × दुःख"], "explanation": "जोड्या."},
        "common_mistake": {"heading": "चूक", "points": ["समानार्थी निवडू नका."], "explanation": "तपासा."},
        "mcqs": [],
    }
    ant_lesson = exam_lesson.build_syllabus_concept_lesson(
        ant_tpl,
        syllabus_row={"id": "2.2", "objective": "विरुद्धार्थी शब्द", "concept_family": "antonyms", "unit_weight": 40.0},
        source_inventory=[],
        language="mr",
        subject="marathi",
    )
    ant_slide = next(s for s in ant_lesson["slides"] if s["id"] == "s01-concept")
    assert ant_slide["visual_asset_plan"]["selected_source"] == visual_asset_router.SOURCE_CODE_DIAGRAM
    assert ant_slide["visual_asset_plan"]["diagram"]["kind"] == "language_structure"
    assert ant_slide["visual_asset_plan"]["diagram"]["params"]["sentence"] == "दिवस × रात्र"
    assert ant_slide["visual_asset_plan"]["render_spec"]["nodes"] == [
        "मूळ शब्द: दिवस",
        "विरुद्धार्थी: रात्र",
    ]

    # 3. Teacher-supplied diagram on concept stage is never overridden.
    override_tpl = {
        **ant_tpl,
        "diagrams": {
            "concept": {
                "kind": "science_cycle",
                "title": "शिक्षकांची आकृती",
                "params": {"stages": [{"name": "शब्द"}, {"name": "अर्थ"}, {"name": "विरुद्ध"}]},
            }
        },
    }
    override_lesson = exam_lesson.build_syllabus_concept_lesson(
        override_tpl,
        syllabus_row={"id": "2.2", "objective": "विरुद्धार्थी शब्द", "concept_family": "antonyms", "unit_weight": 40.0},
        source_inventory=[],
        language="mr",
        subject="marathi",
    )
    ov_slide = next(s for s in override_lesson["slides"] if s["id"] == "s01-concept")
    assert ov_slide["visual_asset_plan"]["diagram"]["kind"] == "science_cycle"


def test_auto_concept_diagrams_render_in_compositor(tmp_path: Path) -> None:
    from vlp.config import Project
    from vlp.lessons.lesson import Lesson
    from vlp.render.compositor import Compositor

    tpl = {
        "concept": {"heading": "विरुद्धार्थी शब्द", "points": ["उलट अर्थ असणारे शब्द."], "explanation": "सविस्तर."},
        "examples": {"heading": "उदाहरणे", "items": ["दिवस × रात्र"], "explanation": "जोड्या."},
        "common_mistake": {"heading": "चूक", "points": ["समानार्थी निवडू नका."], "explanation": "तपासा."},
        "mcqs": [],
    }
    data = exam_lesson.build_syllabus_concept_lesson(
        tpl,
        syllabus_row={"id": "2.2", "objective": "विरुद्धार्थी शब्द", "concept_family": "antonyms", "unit_weight": 40.0},
        source_inventory=[],
        language="mr",
        subject="marathi",
    )
    data.setdefault("labels", {}).setdefault("kinds", {})
    compositor = Compositor(Lesson(tmp_path / "ant.json", data), Project.find().style(), "chai_hybrid")
    scene = compositor.build_slide(0, {"start": 0, "end": 6, "cues": {"b1": 0}, "timers": []})
    names = {el.name for el in scene.elements}
    assert "vap-code-diagram" in names or "v2-diagram" in names
    assert not compositor.report.overflow
