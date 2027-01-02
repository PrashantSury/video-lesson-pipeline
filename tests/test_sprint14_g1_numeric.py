"""Sprint 14 B4: Hard Gate G1a (spoken vs displayed numbers), G1b (actual audio status), provenance, lesson V2 fields."""

from __future__ import annotations

import json
from pathlib import Path

from vlp.lessons.lesson import Lesson, validate
from vlp.qa.educational_qa import (
    check_g1a_numeric_consistency,
    check_g1b_actual_audio,
    check_numeric_consistency,
    check_provenance_consistency,
    evaluate_educational_qa,
    extract_digit_numbers,
    parse_english_spoken_numbers,
    parse_marathi_spoken_numbers,
    parse_spoken_numbers,
)

ROOT = Path(__file__).resolve().parents[1]


def lesson(slides, language="mr"):
    return {"language": language, "slides": slides}


def steps(displayed, say, **kw):
    return {"kind": "steps", "heading": displayed, "say": say, **kw}


def g1a(slides, language="mr"):
    return check_g1a_numeric_consistency(lesson(slides, language))


# --- number parsing -------------------------------------------------------------------------




def test_marathi_words_including_ref2_values():
    assert parse_spoken_numbers("चार हजार चारशे एक्याण्णव") == ["4491"]
    assert parse_spoken_numbers("पाच हजार चारशे एक्याण्णव") == ["5491"]
    assert parse_marathi_spoken_numbers("पन्नास हजार चारशे एक्याण्णव") == [50491]
    assert parse_spoken_numbers("दोन हजार सव्वीस") == ["2026"]
    assert parse_spoken_numbers("एकशे पाच") == ["105"]
    assert parse_spoken_numbers("शंभर") == ["100"]
    assert parse_spoken_numbers("नऊशे नव्याण्णव") == ["999"]
    assert parse_spoken_numbers("दोन लाख पन्नास हजार") == ["250000"]


def test_english_words():
    assert parse_spoken_numbers("five thousand four hundred ninety-one") == ["5491"]
    assert parse_spoken_numbers("four thousand four hundred and ninety one") == ["4491"]
    assert parse_english_spoken_numbers("three hundred and forty five") == [345]
    assert parse_spoken_numbers("twenty-one") == ["21"]
    assert parse_spoken_numbers("two thousand and five") == ["2005"]
    assert parse_spoken_numbers("one hundred") == ["100"]


def test_digit_forms_devanagari_arabic_grouping_decimals_ordinals():
    assert extract_digit_numbers("५४९१") == ["5491"]
    assert extract_digit_numbers("5,491") == ["5491"]
    assert extract_digit_numbers("५०,४९१") == ["50491"]
    assert extract_digit_numbers("3.50") == ["3.5"]
    assert extract_digit_numbers("5th and ५वा") == ["5", "5"]
    assert extract_digit_numbers("०७") == ["7"]
    assert parse_spoken_numbers("उत्तर ४४९१ आहे") == ["4491"]


def test_negative_numbers_and_ranges():
    assert parse_spoken_numbers("-5") == ["-5"]
    assert parse_spoken_numbers("उणे पाच") == ["-5"]
    assert parse_spoken_numbers("minus five") == ["-5"]
    assert parse_spoken_numbers("45 - 5") == ["45", "5"]
    assert parse_spoken_numbers("3-5") == ["3", "5"]


def test_lists_separated_by_punctuation_are_not_merged():
    assert parse_spoken_numbers("तीनशे पंचेचाळीस म्हणजे तीनशे, चाळीस आणि पाच.") == ["345", "300", "40", "5"]
    assert parse_spoken_numbers("दोन तीन") == ["2", "3"]
    assert parse_spoken_numbers("एक दोन तीन") == ["1", "2", "3"]


def test_currency_dates_percent():
    assert parse_spoken_numbers("₹५०") == ["50"]
    assert parse_spoken_numbers("१२/०५/२०२४") == ["12", "5", "2024"]
    assert parse_spoken_numbers("16%") == ["16"]


def test_text_without_numbers_gives_nothing():
    assert parse_spoken_numbers("नमस्कार मित्रांनो") == []
    assert parse_spoken_numbers("") == []
    assert parse_spoken_numbers("a second thought") == []


# --- G1a ------------------------------------------------------------------------------------


def test_ref2_regression_spoken_4491_displayed_5491():
    r = g1a([steps("५०४९१ − ५४९१ = ४५०००", ["आता चार हजार चारशे एक्याण्णव वजा करू."])])
    assert r.status == "FAIL"
    f = r.findings[0]
    assert f.slide_index == 1 and f.spoken_value == "4491" and "5491" in f.displayed_values
    assert f.severity == "blocking" and f.gate == "G1a"
    assert set(f.to_dict()) == {"gate", "slide_index", "slide_id", "spoken_value", "displayed_values",
                                "severity", "message"}


def test_ref2_correct_narration_passes():
    assert g1a([steps("५४९१", ["पाच हजार चारशे एक्याण्णव"])]).status == "PASS"
    assert g1a([steps("५४९१", ["5491"])]).status == "PASS"
    assert g1a([steps("5491", ["५४९१"])]).status == "PASS"


def test_arabic_digit_and_english_word_mismatch():
    assert g1a([steps("5491", ["The answer is 4491."])], "en").status == "FAIL"
    assert g1a([steps("5491", ["four thousand four hundred ninety-one"])], "en").status == "FAIL"
    assert g1a([steps("५४९१", ["four thousand four hundred ninety-one"])], "en").status == "FAIL"


def test_small_number_mismatch_and_boundaries():
    assert g1a([steps("६", ["उत्तर पाच आहे."])]).status == "FAIL"
    assert g1a([steps("९९", ["शंभर"])]).status == "FAIL"
    assert g1a([steps("१०", ["उत्तर नऊ आहे."])]).status == "FAIL"
    assert g1a([steps("१००", ["नव्याण्णव"])]).status == "FAIL"


def test_no_false_positive_for_article_ek_one():
    assert g1a([steps("५४९१", ["ही एक सोपी युक्ती आहे. पाच हजार चारशे एक्याण्णव."])]).status == "PASS"
    assert g1a([steps("5491", ["This is one easy trick: five thousand four hundred ninety-one."])], "en").status == "PASS"


def test_no_false_positive_for_unrelated_count_words():
    assert g1a([steps("५४९१", ["आता सात वार पाहू. पाच हजार चारशे एक्याण्णव."])]).status == "PASS"


def test_place_value_components_allowed():
    assert g1a([steps("३४५", ["तीनशे पंचेचाळीस म्हणजे तीनशे, चाळीस आणि पाच."])]).status == "PASS"


def test_mixed_digit_and_place_unit_is_recognized_as_displayed_value():
    slide = {
        "kind": "steps",
        "why_steps": [{"text": "दशहजार आणि हजार स्थान एकत्र करून ४३ हजार तयार होतात."}],
        "say": ["त्रेचाळीस हजार तयार होतात."],
    }
    assert g1a([slide]).status == "PASS"

    english_slide = {"kind": "steps", "heading": "43 thousand", "say": ["Forty-three thousand."]}
    assert g1a([english_slide], "en").status == "PASS"

    mismatched_slide = {"kind": "steps", "heading": "43 thousand", "say": ["Forty-three thousand and one."]}
    assert g1a([mismatched_slide], "en").status == "FAIL"


def test_dates_currency_ordinals_no_false_positive():
    assert g1a([steps("१२/०५/२०२४", ["बारा मे दोन हजार चोवीस"])]).status == "PASS"
    assert g1a([steps("₹५०", ["पन्नास रुपये"])]).status == "PASS"
    assert g1a([steps("५वा प्रश्न", ["पाच"])]).status == "PASS"
    assert g1a([steps("16%", ["सोळा टक्के"])]).status == "PASS"


def test_linked_semantic_cues_require_every_spoken_number():
    r = g1a([steps("५४९१", ["आता सात लिहू."], semantic_cues=[{"value": 5491}])])
    assert r.status == "FAIL" and r.findings[0].spoken_value == "7"


def test_slides_without_numbers_are_not_tested():
    r = g1a([{"kind": "text", "heading": "कविता", "say": ["नमस्कार"]}])
    assert r.status == "NOT_TESTED"
    assert g1a([]).status == "NOT_TESTED"
    assert check_g1a_numeric_consistency({}).status == "NOT_TESTED"


def test_slide_index_and_id_reported_for_later_slide():
    r = g1a([{"kind": "text", "say": ["नमस्कार"]}, steps("5491", ["4491"], id="rough-work")])
    assert r.findings[0].slide_index == 2 and r.findings[0].slide_id == "rough-work"
    assert check_numeric_consistency(lesson([steps("5491", ["4491"])]))[0].spoken_value == "4491"


def test_non_dict_slides_and_malformed_say_do_not_crash():
    assert g1a(["bad", {"kind": "steps", "heading": "12", "say": "not a list"}]).status == "NOT_TESTED"
    assert g1a([{"kind": "steps", "heading": "12", "say": [{"bad": 1}]}]).status in {"NOT_TESTED", "PASS"}


def test_option_labels_on_mcq_are_not_mismatches():
    slide = {"kind": "mcq", "q": "3 दिवसांनंतर?", "options": ["a", "b", "c", "d"], "answer": 2,
             "say": ["पर्याय दोन.", "पर्याय चार."]}
    assert g1a([slide]).status == "PASS"


def test_existing_example_lesson_has_no_g1a_false_positive():
    data = json.loads((ROOT / "content/lessons/example/ex01.json").read_text(encoding="utf-8"))
    r = check_g1a_numeric_consistency(data)
    assert r.status == "PASS", [f.message for f in r.findings]


# --- G1b ------------------------------------------------------------------------------------


def test_g1b_not_tested_without_transcript():
    for transcript in (None, "", "   "):
        r = check_g1b_actual_audio(audio_transcript=transcript, script_text="पाच हजार चारशे एक्याण्णव")
        assert r.status == "NOT_TESTED" and r.gate == "G1b"
        assert "absent" in r.reason
    assert check_g1b_actual_audio(audio_path="out/final.mp4").status == "NOT_TESTED"


def test_g1b_transcript_without_script_not_tested():
    assert check_g1b_actual_audio(audio_transcript="5491").status == "NOT_TESTED"


def test_g1b_transcript_numeric_agreement_and_mismatch():
    ok = check_g1b_actual_audio(audio_transcript="पाच हजार चारशे एक्याण्णव", script_text="५४९१")
    assert ok.status == "PASS" and "listening" in ok.reason
    bad = check_g1b_actual_audio(audio_transcript="चार हजार चारशे एक्याण्णव", script_text="५४९१")
    assert bad.status == "FAIL" and {f.gate for f in bad.findings} == {"G1b"}


def test_evaluate_reports_g1b_not_tested_when_lesson_given():
    data = json.loads((ROOT / "content/lessons/example/ex01.json").read_text(encoding="utf-8"))
    report = evaluate_educational_qa(lesson=data)
    codes = [f.code for f in report.info]
    assert "g1b_actual_audio_not_tested" in codes
    assert report.release_allowed is True
    assert "g1b_actual_audio_pass" not in codes


def test_evaluate_blocks_on_g1a_mismatch_and_keeps_legacy_behaviour():
    report = evaluate_educational_qa(lesson=lesson([steps("५४९१", ["चार हजार चारशे एक्याण्णव"])]))
    assert report.release_allowed is False
    assert "g1a_numeric_mismatch" in {f.code for f in report.blocking}
    legacy = evaluate_educational_qa(qa_pass=True)
    assert legacy.release_allowed is True and legacy.info == []
    pre = evaluate_educational_qa(numeric_mismatches=["slide 2: 4491 vs 5491"])
    assert pre.release_allowed is False


def test_evaluate_g1b_with_transcript():
    data = lesson([steps("५४९१", ["पाच हजार चारशे एक्याण्णव"])])
    ok = evaluate_educational_qa(lesson=data, audio_transcript="पाच हजार चारशे एक्याण्णव")
    assert "g1b_actual_audio_pass" in {f.code for f in ok.info}
    bad = evaluate_educational_qa(lesson=data, audio_transcript="चार हजार चारशे एक्याण्णव")
    assert bad.release_allowed is False and "g1b_audio_mismatch" in {f.code for f in bad.blocking}
    lone = evaluate_educational_qa(audio_transcript="something")
    assert "g1b_actual_audio_not_tested" in {f.code for f in lone.info}


# --- provenance -----------------------------------------------------------------------------


def test_provenance_consistency_helper():
    assert check_provenance_consistency(None, {"a": 1}).status == "NOT_TESTED"
    assert check_provenance_consistency({"a": 1}, {}).status == "NOT_TESTED"
    assert check_provenance_consistency({"a": 1, "b": 2}, {"b": 2, "a": 1}).status == "PASS"
    bad = check_provenance_consistency({"a": 1}, {"a": 2})
    assert bad.status == "FAIL" and "a" in bad.reason
    assert check_provenance_consistency({"a": 1, "b": 1}, {"a": 1, "b": 2}, keys=("a",)).status == "PASS"
    assert check_provenance_consistency({"a": 1}, {"b": 1}).status == "FAIL"


def test_evaluate_provenance():
    assert evaluate_educational_qa(provenance_recorded={"x": 1}, provenance_current={"x": 2}).release_allowed is False
    missing = evaluate_educational_qa(provenance_recorded={"x": 1})
    assert "provenance_not_tested" in {f.code for f in missing.review}
    assert evaluate_educational_qa(provenance_recorded={"x": 1}, provenance_current={"x": 1}).release_allowed


# --- lesson V2 optional fields --------------------------------------------------------------


def _validate(tmp_path, mutate):
    import yaml

    data = json.loads((ROOT / "content/lessons/example/ex01.json").read_text(encoding="utf-8"))
    mutate(data)
    path = tmp_path / "lesson.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    style = yaml.safe_load((ROOT / "config/style.example.yaml").read_text(encoding="utf-8"))
    return validate(Lesson.load(path), style["speech_rules"], style["voices"], style=style)


def test_legacy_lesson_unchanged(tmp_path):
    assert _validate(tmp_path, lambda d: None) == []


def test_valid_v2_fields_accepted(tmp_path):
    def mutate(d):
        d.update(depth_profile="deep", source_mode="textbookless_iq", provenance_digest="a" * 64)
        d["slides"][1].update(pedagogy_stage="concept", visual_intent="show place-value chart",
                              source_mode="textbook", depth_profile="quick")
        d["slides"][2]["visual_intent"] = {"purpose": "number line"}
    assert _validate(tmp_path, mutate) == []


def test_null_v2_fields_treated_as_unset(tmp_path):
    assert _validate(tmp_path, lambda d: d.update(depth_profile=None, source_mode=None)) == []


def test_invalid_v2_fields_rejected(tmp_path):
    errors = _validate(tmp_path, lambda d: d.update(depth_profile="huge", source_mode="magic",
                                                   provenance_digest="ABC"))
    joined = "\n".join(errors)
    assert "depth_profile" in joined and "source_mode" in joined and "provenance_digest" in joined

    def mutate(d):
        d["slides"][0].update(pedagogy_stage="dance", visual_intent="  ")
        d["slides"][1]["visual_intent"] = {"purpose": ""}
        d["slides"][2]["visual_intent"] = 5
    joined = "\n".join(_validate(tmp_path, mutate))
    assert "pedagogy_stage" in joined and joined.count("visual_intent") == 3


def test_v2_slide_metadata_not_glyph_checked():
    from vlp.lessons.lesson import _NON_RENDERED_SLIDE_KEYS

    assert {"depth_profile", "source_mode", "provenance_digest", "pedagogy_stage", "visual_intent"} <= \
        _NON_RENDERED_SLIDE_KEYS




def test_unrelated_non_numeric_speech_is_not_verified():
    assert check_g1b_actual_audio(script_text="Read the poem", audio_transcript="Unrelated speech").status == "NOT_TESTED"


def test_reversed_operands_cannot_pass_audio():
    from vlp.qa.educational_qa import check_g1b_actual_audio

    result = check_g1b_actual_audio(script_text="Subtract two from five", audio_transcript="Subtract five from two")
    assert result.status == "FAIL"
