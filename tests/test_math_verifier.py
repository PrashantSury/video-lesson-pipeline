"""Tests for Layer 1 generalized math verifier and Advance Editor truth badges."""

from __future__ import annotations

from vlp.qa.educational_qa import check_lesson_structure_and_explanations
from vlp.qa.math_verifier import (
    parse_english_number_words,
    parse_marathi_number_words,
    verify_mcq_math,
    verify_slide_truth,
)


def test_parse_marathi_and_english_number_words() -> None:
    assert parse_marathi_number_words("बावन्न हजार तीनशे अकरा") == 52311
    assert parse_marathi_number_words("पंचवीस हजार तीनशे अकरा") == 25311
    assert parse_marathi_number_words("पंचवीस हजार तीनशे एकशे अकरा") is None
    assert parse_english_number_words("fifty two thousand three hundred eleven") == 52311


def test_catches_real_st_1_2_slide_4_reading_mismatch() -> None:
    slide = {
        "id": "s04-mcq-1",
        "kind": "mcq",
        "q": "५२३११ या संख्येचे योग्य वाचन काय आहे?",
        "options": [
            "पंचवीस हजार तीनशे अकरा",
            "पंचवीस हजार तीनशे एक",
            "पंचवीस हजार एकशे अकरा",
            "पंचवीस हजार तीनशे एकशे अकरा",
        ],
        "answer": 1,
        "method": "हजार व शतक वाचा.",
        "why_right": "योग्य वाचन.",
        "why_wrong": {"2": "चूक.", "3": "चूक.", "4": "चूक."},
    }
    checks, errors, expected = verify_mcq_math(slide, language="mr")
    codes = {e.code for e in errors}
    assert checks == []
    assert "mcq_number_reading_mismatch" in codes
    assert "mcq_no_matching_option" in codes
    assert expected is not None and "बावन्न हजार तीनशे अकरा" in expected

    truth = verify_slide_truth(slide, language="mr")
    assert truth["status"] == "error_blocked"
    assert truth["badge"] == "red"

    lesson = {"id": "st-1-2", "language": "mr", "meta": {"subject": "maths"}, "slides": [slide]}
    findings = check_lesson_structure_and_explanations(lesson)
    assert any(f.code == "mcq_number_reading_mismatch" and f.severity == "blocking" for f in findings)


def test_valid_number_reading_place_value_face_value_and_expanded_form() -> None:
    reading_ok = {
        "id": "s1",
        "kind": "mcq",
        "q": "५२३११ या संख्येचे योग्य वाचन काय आहे?",
        "options": ["बावन्न हजार तीनशे अकरा", "पंचवीस हजार तीनशे अकरा"],
        "answer": 1,
    }
    assert verify_slide_truth(reading_ok, language="mr")["status"] == "math_verified"

    pv_ok = {
        "id": "s2",
        "kind": "mcq",
        "q": "4527 मध्ये 5 ची स्थानिक किंमत किती?",
        "options": ["5", "50", "500", "5000"],
        "answer": 3,
    }
    assert verify_slide_truth(pv_ok, language="mr")["status"] == "math_verified"

    pv_bad = {**pv_ok, "answer": 2}
    assert verify_slide_truth(pv_bad, language="mr")["status"] == "error_blocked"

    fv_bad = {
        "id": "s3",
        "kind": "mcq",
        "q": "What is the face value of 5 in 4527?",
        "options": ["5", "50", "500"],
        "answer": 2,
    }
    assert verify_slide_truth(fv_bad, language="en")["status"] == "error_blocked"

    exp_bad = {
        "id": "s4",
        "kind": "mcq",
        "q": "4204 ची विस्तारित मांडणी कोणती?",
        "options": ["4000 + 200 + 4", "4000 + 20 + 4"],
        "answer": 2,
    }
    assert verify_slide_truth(exp_bad, language="mr")["status"] == "error_blocked"
    assert verify_slide_truth({**exp_bad, "answer": 1}, language="mr")["status"] == "math_verified"


def test_official_key_verified_badge_wins_when_no_math_error() -> None:
    slide = {
        "id": "s5",
        "kind": "mcq",
        "q": "4527 मध्ये 5 ची स्थानिक किंमत किती?",
        "options": ["5", "50", "500", "5000"],
        "answer": 3,
        "answer_verification": {"status": "verified_official_key"},
    }
    assert verify_slide_truth(slide, language="mr")["status"] == "key_verified"


def test_expanded_place_components_and_scripts() -> None:
    from vlp.qa.math_verifier import _valid_expanded_form, normalize_numerals

    for op in ("×", "x", "*"):
        assert _valid_expanded_form(f"4{op}1000+3{op}100+2{op}10+1{op}1", 4321)
    assert _valid_expanded_form("४×१०००+३×१००+२×१०+१×१", 4321)
    assert _valid_expanded_form("4000+300+20+1", 4321)
    for bad in ("4000+320+1", "4000+300+2×1+1×10", "4000+3×10+2×100+1", "४३००+२१",
                "4000+300+1×10+1×10+1", "4000+300+1×20+1", "4000+300+1+20"):
        assert not _valid_expanded_form(bad, 4321)
    item = {"q": "४३२१", "options": ["4×1000"], "why_wrong": {"1": "2"}}
    assert normalize_numerals(item, "mr")
    assert item["options"] == ["४×१०००"] and item["why_wrong"] == {"1": "२"}


def test_local_expansion_requires_unique_solution() -> None:
    from vlp.qa.truth_verifier import local_answer_evidence

    options = ["4×1000+3×100+2×10+1×1", "4×1000+3×100+2×1+1×10"]
    item = {"q": "संख्या ४३२१ ची विस्तारित मांडणी काय आहे?", "options": options, "answer": 1}
    assert local_answer_evidence(item)
    options.append("४०००+३००+२०+१")
    assert not local_answer_evidence(item)
