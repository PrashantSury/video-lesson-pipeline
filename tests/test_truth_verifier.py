"""Tests for unified cross-subject Layer 1 truth_verifier.py."""

from __future__ import annotations

from vlp.qa.educational_qa import check_lesson_structure_and_explanations
from vlp.qa.truth_verifier import verify_slide_truth_all_subjects


def test_official_key_does_not_certify_opposing_explanations() -> None:
    slide = {
        "id": "adjectives", "kind": "mcq", "q": "कोणते विशेषण आलेले नाही?",
        "options": ["लहान", "पिवळा", "गोड", "मोठा"], "answer": [1, 4],
        "answer_verification": {"status": "verified_official_key"},
        "why_right": "'पिवळा' आणि 'गोड' हे शब्द आंब्यासाठी वापरले आहेत.",
        "why_wrong": {"2": "उताऱ्यात पिवळा हा शब्द आंब्यासाठी वापरलेला नाही."},
    }
    result = verify_slide_truth_all_subjects(slide, subject="marathi")
    assert result["status"] == "error_blocked"
    assert any(error["code"] == "contradictory_descriptor" for error in result["errors"])
    slide["why_wrong"] = {"2": "पिवळा हा शब्द पानासाठी वापरलेला नाही."}
    assert verify_slide_truth_all_subjects(slide, subject="marathi")["status"] == "key_verified"


def test_universal_mcq_checks_apply_to_all_subjects() -> None:
    dup = {
        "id": "sci-1",
        "kind": "mcq",
        "q": "Which gas do plants absorb?",
        "options": ["CO2", "Oxygen", "CO2", "Nitrogen"],
        "answer": 1,
    }
    res_dup = verify_slide_truth_all_subjects(dup, subject="science", language="en")
    assert res_dup["status"] == "error_blocked"
    assert any(e["code"] == "mcq_duplicate_options" for e in res_dup["errors"])

    bad_ww = {
        "id": "hist-1",
        "kind": "mcq",
        "q": "Capital of Maharashtra?",
        "options": ["Mumbai", "Pune"],
        "answer": 1,
        "why_wrong": {"1": "Incorrect explanation targeting the right option."},
    }
    res_ww = verify_slide_truth_all_subjects(bad_ww, subject="history", language="en")
    assert res_ww["status"] == "error_blocked"
    assert any(e["code"] == "mcq_why_wrong_targets_answer" for e in res_ww["errors"])


def test_language_antonym_and_passage_quote_checks() -> None:
    bad_ant = {
        "id": "mr-1",
        "kind": "mcq",
        "q": "'दिवस' चा विरुद्धार्थी शब्द कोणता?",
        "options": ["दिवस", "रात्र", "सकाळ", "संध्याकाळ"],
        "answer": 1,
    }
    res_ant = verify_slide_truth_all_subjects(bad_ant, subject="marathi", language="mr")
    assert res_ant["status"] == "error_blocked"
    assert any(e["code"] == "lang_antonym_identical_pair" for e in res_ant["errors"])

    bad_quote = {
        "id": "en-1",
        "kind": "mcq",
        "q": "Which line shows kindness?",
        "options": ["A", "B"],
        "answer": 1,
        "evidence_quote": "She shared her umbrella.",
        "source_excerpt": "He ran across the sunny park.",
    }
    res_q = verify_slide_truth_all_subjects(bad_quote, subject="english", language="en")
    assert res_q["status"] == "needs_review"
    assert any(e["code"] == "lang_quote_not_in_passage" for e in res_q["errors"])


def test_iq_number_series_and_maths_arithmetic() -> None:
    bad_iq = {
        "id": "iq-1",
        "kind": "mcq",
        "q": "Complete the series: 2, 5, 8, 11, ?",
        "options": ["13", "14", "15", "16"],
        "answer": 1,
    }
    res_iq = verify_slide_truth_all_subjects(bad_iq, subject="iq", language="en")
    assert res_iq["status"] == "error_blocked"
    assert any(e["code"] == "iq_number_series_mismatch" for e in res_iq["errors"])

    ok_iq = {**bad_iq, "answer": 2}
    assert verify_slide_truth_all_subjects(ok_iq, subject="iq", language="en")["status"] == "rule_verified"

    bad_arith = {
        "id": "m-1",
        "kind": "mcq",
        "q": "१२ × ५ = ?",
        "options": ["50", "60", "55", "65"],
        "answer": 1,
    }
    lesson = {"id": "ex", "language": "mr", "meta": {"subject": "maths"}, "slides": [bad_arith]}
    findings = check_lesson_structure_and_explanations(lesson)
    assert any(f.code == "mcq_arithmetic_mismatch" and f.severity == "blocking" for f in findings)


def test_marathi_place_value_unit_definition_catches_dashalaksh_error() -> None:
    bad = {
        "id": "s04-mcq-1",
        "kind": "mcq",
        "q": "४३२१५ वाचताना कोणते स्थान?",
        "options": ["हजार", "दहा हजार", "लाख", "दशलक्ष"],
        "answer": 1,
        "why_wrong": {
            "2": '"दहा हजार" म्हणजे १०,०००.',
            "3": '"लाख" म्हणजे १,००,०००.',
            "4": '"दशलक्ष" म्हणजे १०,००,००,०००, जे मोठे आहे.',
        },
    }
    res = verify_slide_truth_all_subjects(bad, subject="maths", language="mr")
    assert res["status"] == "error_blocked"
    assert any(e["code"] == "place_value_unit_mismatch" and e["expected"] == "1000000" for e in res["errors"])

    fixed = {**bad, "why_wrong": {**bad["why_wrong"], "4": '"दशलक्ष" म्हणजे १०,००,०००.'}}
    res_ok = verify_slide_truth_all_subjects(fixed, subject="maths", language="mr")
    assert res_ok["status"] != "error_blocked"
    assert "place_value_unit_definitions" in res_ok["checks"]


def test_auto_repair_syncs_official_key_and_fixes_contradictions(tmp_path) -> None:
    from vlp.qa.truth_verifier import auto_repair_mcq_from_sources

    key_path = tmp_path / "exam/class-4/paper-1/marathi/answer-keys/2026-A.json"
    key_path.parent.mkdir(parents=True)
    key_path.write_text('{"answers": {"16": [1, 2]}}', encoding="utf-8")

    mcq = {
        "q": "कोणते विशेषण पक्ष्यासाठी आलेले नाही? क",
        "options": ["चिमुकला", "तरतरीत", "सुंदर", "निळा"],
        "answer": "",
        "question_ref": {"key": "exam/class-4/paper-1/marathi/2026-A", "q": 16},
        "why_right": "'सुंदर' आणि 'निळा' हे शब्द पक्ष्यासाठी वापरले आहेत.",
        "why_wrong": {
            "2": "stale wrong entry for accepted option",
            "3": "उताऱ्यात सुंदर हे विशेषण पक्ष्यासाठी वापरलेले नाही.",
            "4": "उताऱ्यात निळा हे विशेषण पक्ष्यासाठी वापरलेले नाही.",
        },
    }
    repairs = auto_repair_mcq_from_sources(mcq, sources_root=tmp_path, subject="marathi", language="mr")
    assert mcq["q"] == "कोणते विशेषण पक्ष्यासाठी आलेले नाही?"
    assert mcq["answer"] == [1, 2]
    assert "2" not in mcq["why_wrong"]
    assert "verified_by" not in mcq
    assert any(r["code"] == "official_answer_key_sync" for r in repairs)
    assert any(r["code"] == "contradictory_descriptor" for r in repairs)
    res = verify_slide_truth_all_subjects({**mcq, "kind": "mcq"}, subject="marathi", language="mr")
    assert res["status"] != "error_blocked"


def test_auto_repair_fixes_place_value_and_local_maths_iq_without_overriding_qref() -> None:
    from vlp.qa.truth_verifier import auto_repair_mcq_from_sources

    maths_mcq = {
        "q": "१२ × ५ = ?",
        "options": ["50", "60", "55", "65"],
        "answer": 1,
        "why_wrong": {"4": '"दशलक्ष" म्हणजे १०,००,००,०००.'},
    }
    repairs = auto_repair_mcq_from_sources(maths_mcq, subject="maths", language="mr")
    assert maths_mcq["answer"] == 2
    assert maths_mcq["why_wrong"]["4"] == '"दशलक्ष" म्हणजे १०,००,०००.'
    assert any(r["code"] == "place_value_unit_mismatch" for r in repairs)
    assert any(r["code"] == "truth_verifier_answer_sync" for r in repairs)

    iq_mcq = {
        "q": "Complete the series: 2, 5, 8, 11, ?",
        "options": ["13", "14", "15", "16"],
        "answer": 1,
    }
    auto_repair_mcq_from_sources(iq_mcq, subject="iq", language="en")
    assert iq_mcq["answer"] == 2

    # Must NEVER override an official question_ref answer locally without a key file.
    referenced = {
        "q": "१२ × ५ = ?",
        "options": ["50", "60", "55", "65"],
        "answer": 1,
        "question_ref": {"key": "exam/class-4/paper-1/maths/2026-A", "q": 5},
    }
    auto_repair_mcq_from_sources(referenced, subject="maths", language="mr")
    assert referenced["answer"] == 1


def test_clean_ocr_noise_strips_trailing_stem_and_option_garbage() -> None:
    from vlp.qa.truth_verifier import clean_ocr_noise

    assert clean_ocr_noise("समान अर्थाचा शब्द? कः") == "समान अर्थाचा शब्द?"
    assert clean_ocr_noise("विशेषण आलेले नाही? क") == "विशेषण आलेले नाही?"
    assert clean_ocr_noise("हळू ४६)", is_option=True) == "हळू"
    assert clean_ocr_noise("आईने हळद लावली. २ %६> ४४६: ४४६)", is_option=True) == "आईने हळद लावली."
    assert clean_ocr_noise("सुंदर", is_option=True) == "सुंदर"
