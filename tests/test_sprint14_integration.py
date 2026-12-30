"""Sprint 14 B4: end-to-end B1 (source mode) -> B2/B3 (strategies, depth) -> B4 (G1a/G1b, ledger).

All fixtures are synthetic; no textbook, syllabus PDF or reference-video content is used.
"""

from __future__ import annotations

import pytest

from vlp.lessons.objective_ledger import LedgerError, ObjectiveLedger
from vlp.lessons.objective_pipeline import normalize_medium, run_objective, run_objectives, strategy_input_from_spec

SYL = {"source_id": "syl-2025", "verified": True,
       "units": [{"unit_id": "sy-1", "title": "Objective", "text": "scope line"}]}
BOOK_MATH = {"source_id": "tb-4", "verified": True, "units": [
    {"unit_id": "m1", "kind": "concept", "title": "Place value", "text": "Ones, tens and hundreds are place values.",
     "page_ref": "12"},
    {"unit_id": "m2", "kind": "step", "title": "Add ones", "text": "27 + 15 = 42", "page_ref": "12"},
    {"unit_id": "m3", "kind": "step", "title": "Add tens", "text": "130 + 45 = 175", "page_ref": "13"},
]}
BOOK_POEM = {"source_id": "tb-4", "verified": True, "units": [
    {"unit_id": f"s1-l{i}", "kind": "line", "title": f"stanza 1 line {i}",
     "text": f"Synthetic line {i} of the poem", "page_ref": "5"} for i in range(1, 5)
]}
BOOK_PROSE = {"source_id": "tb-4", "verified": True, "units": [
    {"unit_id": "p1", "kind": "sentence", "text": "A synthetic child planted a small seed.", "page_ref": "30"},
    {"unit_id": "p2", "kind": "sentence", "text": "She watered it every morning.", "page_ref": "30"},
    {"unit_id": "p3", "kind": "sentence", "text": "After many days a green sprout appeared.", "page_ref": "30"},
]}
BOOK_ENG = {"source_id": "tb-4", "verified": True, "units": [
    {"unit_id": "e1", "kind": "sentence", "title": "rule", "text": "Add -s to make most nouns plural."},
    {"unit_id": "e2", "kind": "sentence", "title": "example", "text": "One book, two books."},
]}
BANK_SCI = {"source_id": "bank-sci", "approved": True, "units": [
    {"unit_id": "c1", "kind": "step", "title": "Evaporation", "text": "Water from lakes and seas turns into vapour."},
    {"unit_id": "c2", "kind": "step", "title": "Condensation", "text": "Vapour cools and forms clouds."},
    {"unit_id": "c3", "kind": "step", "title": "Precipitation", "text": "Water falls from clouds as rain."},
]}
BANK_IQ = {"source_id": "bank-iq", "approved": True, "units": [
    {"unit_id": "r1", "kind": "rule", "title": "squares", "text": "Consecutive square numbers rule."},
    {"unit_id": "q1", "kind": "series", "title": "item", "text": "4, 9, 16, 25, ?"},
]}


def obj(objective_id: str, subject: str, medium: str, title: str, **kw):
    base = {"objective_id": objective_id, "exam_id": "synthetic-exam", "class_level": "4", "paper": "paper-1",
            "subject": subject, "medium": medium, "topic_title": title}
    base.update(kw)
    return base


SUBJECT_CASES = {
    "mathematics": (obj("MATH-1", "Mathematics", "mr", "Addition with regrouping"),
                    {"syllabus": SYL, "textbook": BOOK_MATH}, "textbook", "mathematics"),
    "marathi_poetry": (obj("POEM-1", "Marathi", "mr", "कविता"),
                       {"syllabus": SYL, "textbook": BOOK_POEM}, "textbook", "marathi_poetry"),
    "marathi_prose": (obj("PROSE-1", "Marathi", "mr", "गद्य उतारा"),
                      {"syllabus": SYL, "textbook": BOOK_PROSE}, "textbook", "marathi_prose"),
    "english": (obj("ENG-1", "English", "en", "Plural nouns"),
                {"syllabus": SYL, "textbook": BOOK_ENG}, "textbook", "english"),
    "science": (obj("SCI-1", "Science", "hi", "Water cycle", textbook_required=False),
                {"syllabus": SYL, "bank": BANK_SCI}, "syllabus", "science"),
    "iq": (obj("IQ-1", "IQ", "mr", "Number series"),
           {"syllabus": SYL, "bank": BANK_IQ}, "textbookless_iq", "iq"),
}

REF2_BAD = {"language": "mr", "slides": [
    {"kind": "steps", "heading": "५०४९१ − ५४९१ = ४५०००", "say": ["आता चार हजार चारशे एक्याण्णव वजा करू."]}]}
REF2_GOOD = {"language": "mr", "slides": [{"kind": "steps", "heading": "५४९१", "say": ["पाच हजार चारशे एक्याण्णव"]}]}


def ledger() -> ObjectiveLedger:
    return ObjectiveLedger("synthetic-exam", class_level="4")


# --- six subjects end to end -------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(SUBJECT_CASES))
def test_end_to_end_all_six_subjects(name: str) -> None:
    objective, evidence, mode, strategy = SUBJECT_CASES[name]
    led = ledger()
    out = run_objective(objective, ledger=led, **evidence)
    assert out.source_mode == mode
    assert out.plan is not None
    assert out.plan.strategy_id == strategy
    assert out.plan.status in ("planned", "needs_review")
    assert out.teaching_beats > 0
    assert out.plan.provenance_digest == out.resolution.spec.provenance_digest
    assert out.depth_profile == "standard" and out.plan.depth_profile == "standard"
    assert out.provenance is not None and out.provenance.status == "PASS"
    assert out.g1b is not None and out.g1b.status == "NOT_TESTED"
    # Planned is not qualified: without a checked render the ledger stays NOT_TESTED.
    assert out.ledger_status == "NOT_TESTED"
    entry = led.entries[0]
    assert entry.objective_id == objective["objective_id"]
    assert entry.source_mode == mode and entry.coverage_status == "NOT_TESTED"
    assert entry.extra["strategy_id"] == strategy


def test_textbook_mode_keeps_syllabus_scope_units_out_of_teaching_units() -> None:
    out = run_objective(*SUBJECT_CASES["mathematics"][:1], **SUBJECT_CASES["mathematics"][1])
    assert out.scope_unit_ids == ["sy-1"]
    assert out.plan is not None and "sy-1" not in out.plan.source_unit_ids
    assert set(out.plan.source_unit_ids) == {"m1", "m2", "m3"}


def test_medium_codes_are_translated_not_substituted() -> None:
    assert normalize_medium("mr") == "marathi"
    assert normalize_medium("EN") == "english"
    assert normalize_medium("hi") == "hindi"
    assert normalize_medium("marathi") == "marathi"
    assert normalize_medium("fr") == "fr"
    assert normalize_medium(None) is None
    out = run_objective(obj("FR-1", "Mathematics", "fr", "Addition"), syllabus=SYL, textbook=BOOK_MATH)
    assert out.ledger_status == "BLOCKED" and out.teaching_beats == 0
    out = run_objective(obj("NM-1", "Mathematics", "", "Addition") | {"medium": None},
                        syllabus=SYL, textbook=BOOK_MATH)
    assert out.ledger_status == "BLOCKED" and out.teaching_beats == 0


# --- depth profiles -----------------------------------------------------------------------------


@pytest.mark.parametrize("depth", [None, "", "quick", "standard", "deep"])
def test_depth_profile_none_defaults_to_standard(depth) -> None:
    kw = {} if depth is None else {"depth_profile": depth}
    objective = obj("D-1", "Mathematics", "mr", "Addition", **kw)
    out = run_objective(objective, syllabus=SYL, textbook=BOOK_MATH)
    expected = depth or "standard"
    assert out.depth_profile == expected
    assert out.plan is not None and out.plan.depth_profile == expected


def test_depth_profile_override_and_invalid_profile() -> None:
    out = run_objective(obj("D-2", "Mathematics", "mr", "Addition"), syllabus=SYL, textbook=BOOK_MATH,
                        depth_profile="deep")
    assert out.depth_profile == "deep" and out.plan is not None and out.plan.depth_profile == "deep"
    led = ledger()
    bad = run_objective(obj("D-3", "Mathematics", "mr", "Addition", depth_profile="ultra"),
                        syllabus=SYL, textbook=BOOK_MATH, ledger=led)
    assert bad.ledger_status == "BLOCKED" and bad.plan is None
    assert led.entries[0].coverage_status == "BLOCKED"


def test_strategy_input_adapter_defaults_depth() -> None:
    data, scope = strategy_input_from_spec({"source_mode": "combined", "medium": "mr", "depth_profile": None,
                                            "source_units": []})
    assert data["depth_profile"] == "standard" and data["medium"] == "marathi" and scope == []


# --- blocked / not applicable -------------------------------------------------------------------


def test_missing_required_textbook_is_blocked_without_fabricated_plan() -> None:
    led = ledger()
    out = run_objective(obj("BLK-1", "Mathematics", "mr", "Addition"), syllabus=SYL, bank=BANK_SCI, ledger=led,
                        lesson=REF2_GOOD)
    assert out.source_mode == "blocked"
    assert "missing_required_textbook" in out.resolution.reason_codes
    assert out.plan is not None and out.plan.status == "blocked"
    assert out.teaching_beats == 0
    assert out.g1a is None  # B4 lesson gates are not run for a blocked objective
    assert out.ledger_status == "BLOCKED"
    entry = led.entries[0]
    assert entry.coverage_status == "BLOCKED" and entry.source_mode == "blocked"
    assert entry.reason and "textbook" in entry.reason.lower()
    with pytest.raises(LedgerError):
        led.set_status("BLK-1", "PASS")


def test_not_applicable_recorded_exactly() -> None:
    led = ledger()
    out = run_objective(obj("NA-1", "Mathematics", "mr", "Drawing", applicable=False,
                            not_applicable_reason="drawing paper"), ledger=led)
    assert out.source_mode == "not_applicable"
    assert out.plan is not None and out.plan.status == "not_applicable" and out.teaching_beats == 0
    assert out.ledger_status == "NOT_APPLICABLE"
    assert led.entries[0].coverage_status == "NOT_APPLICABLE"


def test_iq_without_bank_is_blocked() -> None:
    out = run_objective(obj("IQ-B", "IQ", "mr", "Number series"), syllabus=SYL)
    assert out.source_mode == "blocked" and out.teaching_beats == 0 and out.ledger_status == "BLOCKED"


# --- B4 gates -----------------------------------------------------------------------------------


def test_g1a_catches_spoken_4491_vs_displayed_5491() -> None:
    led = ledger()
    out = run_objective(obj("G1-1", "Mathematics", "mr", "Subtraction"), syllabus=SYL, textbook=BOOK_MATH,
                        lesson=REF2_BAD, ledger=led)
    assert out.g1a is not None and out.g1a.status == "FAIL"
    assert out.g1a.findings[0].spoken_value == "4491" and "5491" in out.g1a.findings[0].displayed_values
    assert out.qa_release_allowed is False
    assert out.ledger_status == "FAIL"
    assert led.entries[0].coverage_status == "FAIL"


def test_g1b_is_not_tested_without_real_audio_transcript() -> None:
    out = run_objective(obj("G1-2", "Mathematics", "mr", "Subtraction"), syllabus=SYL, textbook=BOOK_MATH,
                        lesson=REF2_GOOD)
    assert out.g1a is not None and out.g1a.status == "PASS"
    assert out.g1b is not None and out.g1b.status == "NOT_TESTED"
    # Script-level agreement never upgrades to PASS while actual audio is unverified.
    assert out.ledger_status == "NOT_TESTED"
    assert any("G1b NOT_TESTED" in r for r in out.reasons)


def test_pass_requires_g1a_and_transcribed_audio_agreement() -> None:
    ok = run_objective(obj("G1-3", "Mathematics", "mr", "Subtraction"), syllabus=SYL, textbook=BOOK_MATH,
                       lesson=REF2_GOOD, audio_transcript="पाच हजार चारशे एक्याण्णव")
    assert ok.g1b is not None and ok.g1b.status == "PASS"
    assert ok.ledger_status == "PASS"
    bad_audio = run_objective(obj("G1-4", "Mathematics", "mr", "Subtraction"), syllabus=SYL, textbook=BOOK_MATH,
                              lesson=REF2_GOOD, audio_transcript="चार हजार चारशे एक्याण्णव")
    assert bad_audio.g1b is not None and bad_audio.g1b.status == "FAIL"
    assert bad_audio.ledger_status == "FAIL"


def test_provenance_mismatch_fails() -> None:
    out = run_objective(obj("PV-1", "Mathematics", "mr", "Addition"), syllabus=SYL, textbook=BOOK_MATH,
                        lesson=REF2_GOOD, audio_transcript="पाच हजार चारशे एक्याण्णव",
                        current_provenance={"provenance_digest": "0" * 64})
    assert out.provenance is not None and out.provenance.status == "FAIL"
    assert out.ledger_status == "FAIL"


def test_lesson_without_comparable_numbers_is_not_tested() -> None:
    lesson = {"language": "mr", "slides": [{"kind": "text", "heading": "नमस्कार", "say": ["नमस्कार मित्रांनो"]}]}
    out = run_objective(obj("G1-5", "Marathi", "mr", "कविता"), syllabus=SYL, textbook=BOOK_POEM, lesson=lesson)
    assert out.g1a is not None and out.g1a.status == "NOT_TESTED"
    assert out.ledger_status == "NOT_TESTED"


# --- ledger round trip and denominator ------------------------------------------------------------


def test_ledger_round_trip_and_denominator_integrity(tmp_path) -> None:
    led = ledger()
    items = [{"objective": o, **ev} for o, ev, _, _ in SUBJECT_CASES.values()]
    items.append({"objective": obj("BLK-1", "Mathematics", "mr", "Addition"), "syllabus": SYL})
    items.append({"objective": obj("NA-1", "Mathematics", "mr", "Drawing", applicable=False)})
    items.append({"objective": obj("G1-1", "Mathematics", "mr", "Subtraction"), "syllabus": SYL,
                  "textbook": BOOK_MATH, "lesson": REF2_BAD})
    outcomes = run_objectives(items, ledger=led)
    assert len(outcomes) == 9 and len(led.entries) == 9

    summary = led.summary()
    assert summary["total"] == 9
    assert summary["counts"]["BLOCKED"] == 1
    assert summary["counts"]["NOT_APPLICABLE"] == 1
    assert summary["counts"]["FAIL"] == 1
    assert summary["counts"]["NOT_TESTED"] == 6
    assert summary["counts"]["PASS"] == 0
    # BLOCKED and NOT_APPLICABLE never inflate the denominator.
    assert summary["denominator"] == 9 - 2
    assert summary["excluded"] == {"BLOCKED": 1, "NOT_APPLICABLE": 1}

    path = led.save(tmp_path / "ledger.json")
    again = ObjectiveLedger.load(path)
    assert again.to_dict() == led.to_dict()
    assert again.ledger_digest() == led.ledger_digest()
    assert again.summary() == summary
    statuses = {e.objective_id: e.coverage_status for e in again.entries}
    assert statuses["BLK-1"] == "BLOCKED" and statuses["NA-1"] == "NOT_APPLICABLE" and statuses["G1-1"] == "FAIL"


def test_pipeline_is_deterministic() -> None:
    a = run_objective(obj("DET", "Mathematics", "mr", "Addition"), syllabus=SYL, textbook=BOOK_MATH)
    b = run_objective(obj("DET", "Mathematics", "mr", "Addition"), syllabus=SYL, textbook=BOOK_MATH)
    assert a.to_dict() == b.to_dict()
    assert a.plan is not None and b.plan is not None and a.plan.to_dict() == b.plan.to_dict()
