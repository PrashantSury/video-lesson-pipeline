"""Sprint 14 B1: per-objective source-mode resolver (Q133 modes, blockers, aliases, provenance)."""

from __future__ import annotations

import pytest

from vlp.sources.source_mode import (
    SOURCE_MODES,
    AliasTable,
    ObjectiveSpec,
    SourceModeError,
    SourceUnit,
    canonical_digest,
    is_digest,
    normalize_label,
    resolve_objectives,
    resolve_source_mode,
)

SYL = {"source_id": "syl-2025", "verified": True, "edition": "2025",
       "units": [{"unit_id": "sy-1", "title": "Objective", "text": "scope line"}]}
BANK = {"source_id": "bank-1", "approved": True,
        "units": [{"unit_id": "b-1", "kind": "rule", "title": "Rule", "text": "rule text"}]}
BOOK = {"source_id": "tb-4", "verified": True, "edition": "2025",
        "units": [{"unit_id": "tb-1", "kind": "stanza", "title": "Poem", "text": "line", "page_ref": "12"}]}


def obj(**kw):
    base = {"objective_id": "OBJ-1", "exam_id": "MSCE", "class_level": "4", "paper": "paper-1",
            "subject": "Mathematics", "medium": "mr", "topic_title": "Place value"}
    base.update(kw)
    return base


def iq(**kw):
    return obj(subject="IQ", topic_title="Number series", **kw)


# --- positive -------------------------------------------------------------------------------

def test_textbook_mode_with_verified_textbook():
    r = resolve_source_mode(obj(), syllabus=SYL, textbook=BOOK)
    assert r.source_mode == "textbook"
    assert r.textbook_status == "present"
    assert [u.unit_id for u in r.spec.source_units] == ["sy-1", "tb-1"]
    assert r.spec.source_units[1].page_ref == "12"
    assert not r.block_reasons


def test_combined_mode_with_textbook_and_bank():
    r = resolve_source_mode(obj(), syllabus=SYL, textbook=BOOK, bank=BANK)
    assert r.source_mode == "combined"
    assert {u.unit_id for u in r.spec.source_units} == {"sy-1", "tb-1", "b-1"}


def test_requested_combined_alias():
    r = resolve_source_mode(obj(requested_mode="combined_sources"), syllabus=SYL, textbook=BOOK)
    assert r.source_mode == "combined"


def test_textbookless_iq_allowed_with_syllabus_and_bank():
    r = resolve_source_mode(iq(), syllabus=SYL, bank=BANK)
    assert r.source_mode == "textbookless_iq"
    assert r.textbook_status == "not_applicable"
    assert all(u.page_ref is None for u in r.spec.source_units)
    assert any("not applicable" in n for n in r.notes)






def test_textbookless_iq_via_subject_alias_and_iq_flag():
    assert resolve_source_mode(obj(subject="बुद्धिमत्ता"), syllabus=SYL, bank=BANK).source_mode == "textbookless_iq"
    assert resolve_source_mode(obj(subject="Reasoning"), syllabus=SYL, bank=BANK).source_mode == "textbookless_iq"
    assert resolve_source_mode(obj(iq=True), syllabus=SYL, bank=BANK).source_mode == "textbookless_iq"


def test_syllabus_mode_for_non_iq_when_textbook_optional():
    r = resolve_source_mode(obj(subject="Science", textbook_required=False), syllabus=SYL, bank=BANK)
    assert r.source_mode == "syllabus"
    r2 = resolve_source_mode(obj(subject="Science", requested_mode="syllabus_based"), syllabus=SYL, bank=BANK)
    assert r2.source_mode == "syllabus"


def test_not_applicable_objective():
    r = resolve_source_mode(obj(applicable=False, not_applicable_reason="drawing paper"))
    assert r.source_mode == "not_applicable"
    assert r.textbook_status == "not_applicable"
    assert r.spec.source_units == ()
    assert "drawing paper" in r.notes
    assert resolve_source_mode(obj(requested_mode="not_applicable")).source_mode == "not_applicable"


def test_objective_spec_contract_fields():
    spec = resolve_source_mode(obj(depth_profile="deep"), syllabus=SYL, textbook=BOOK).spec
    d = spec.to_dict()
    assert list(d) == ["objective_id", "exam_id", "class_level", "paper", "subject", "medium", "topic_title",
                       "source_mode", "source_units", "provenance_digest", "depth_profile"]
    assert d["depth_profile"] == "deep"
    assert d["class_level"] == "4" and d["paper"] == "paper-1" and d["medium"] == "mr"
    for unit in d["source_units"]:
        assert set(unit) == {"unit_id", "kind", "title", "text", "page_ref", "provenance_digest"}
        assert is_digest(unit["provenance_digest"])
    assert is_digest(d["provenance_digest"])
    assert isinstance(spec, ObjectiveSpec)


# --- paper structures -----------------------------------------------------------------------

def test_single_paper_without_paper_field():
    o = obj()
    del o["paper"]
    r = resolve_source_mode(o, syllabus=SYL, textbook=BOOK)
    assert r.source_mode == "textbook" and r.spec.paper is None


def test_multi_paper_objectives_keep_their_paper():
    rs = resolve_objectives([obj(objective_id="a", paper="paper-1"), obj(objective_id="b", paper="paper-2")],
                            syllabus=SYL, textbook=BOOK)
    assert [r.spec.paper for r in rs] == ["paper-1", "paper-2"]
    assert rs[0].provenance_digest != rs[1].provenance_digest


def test_nested_paper_path():
    r = resolve_source_mode(obj(paper_path=["paper-1", "section-A"]), syllabus=SYL, textbook=BOOK)
    assert r.spec.paper == "paper-1/section-A"
    r2 = resolve_source_mode(obj(paper=["paper-1", "section-B"]), syllabus=SYL, textbook=BOOK)
    assert r2.spec.paper == "paper-1/section-B"


# --- negative / blocked ---------------------------------------------------------------------

def test_missing_required_textbook_is_blocked_not_fabricated():
    r = resolve_source_mode(obj(), syllabus=SYL, bank=BANK)
    assert r.source_mode == "blocked" and r.blocked
    assert "missing_required_textbook" in r.reason_codes
    assert r.textbook_status == "missing_required"
    assert r.spec.source_units == ()
    assert "Supply the required textbook" in r.action


def test_missing_textbook_marked_unavailable_is_blocked():
    r = resolve_source_mode(obj(), syllabus=SYL, textbook={"available": False})
    assert r.source_mode == "blocked" and "missing_required_textbook" in r.reason_codes


def test_textbookless_iq_blocked_without_rule_bank():
    r = resolve_source_mode(iq(), syllabus=SYL)
    assert r.source_mode == "blocked"
    assert "missing_concept_bank" in r.reason_codes
    assert "missing_required_textbook" not in r.reason_codes  # textbook N/A is distinct from missing textbook


def test_unapproved_bank_blocks_textbookless_iq():
    r = resolve_source_mode(iq(), syllabus=SYL, bank={"approved": False, "units": []})
    assert r.source_mode == "blocked" and "bank_unapproved" in r.reason_codes


def test_stale_bank_blocks():
    r = resolve_source_mode(iq(), syllabus={**SYL, "digest": "aaa"}, bank={**BANK, "syllabus_digest": "bbb"})
    assert r.source_mode == "blocked" and "stale_bank" in r.reason_codes
    ok = resolve_source_mode(iq(), syllabus={**SYL, "digest": "aaa"}, bank={**BANK, "syllabus_digest": "aaa"})
    assert ok.source_mode == "textbookless_iq"


def test_missing_syllabus_blocks_even_with_textbook():
    r = resolve_source_mode(obj(), textbook=BOOK)
    assert r.source_mode == "blocked" and "missing_syllabus" in r.reason_codes


def test_unverified_syllabus_blocks():
    r = resolve_source_mode(obj(), syllabus={**SYL, "verified": False}, textbook=BOOK)
    assert r.source_mode == "blocked" and "syllabus_unverified" in r.reason_codes


def test_unverified_textbook_blocks():
    r = resolve_source_mode(obj(), syllabus=SYL, textbook={**BOOK, "verified": False})
    assert r.source_mode == "blocked" and "textbook_unverified" in r.reason_codes


def test_rights_blocked_source():
    r = resolve_source_mode(obj(), syllabus=SYL, textbook={**BOOK, "rights_blocked": True})
    assert r.source_mode == "blocked" and "source_permission_blocked" in r.reason_codes




def test_edition_mismatch_blocks():
    r = resolve_source_mode(obj(edition="2024"), syllabus=SYL, textbook=BOOK)
    assert r.source_mode == "blocked" and r.reason_codes.count("edition_mismatch") == 1
    ok = resolve_source_mode(obj(edition="2025"), syllabus=SYL, textbook=BOOK)
    assert ok.source_mode == "textbook"


def test_explicit_source_conflict_blocks():
    r = resolve_source_mode(obj(conflicts=["syllabus lists topic under paper-2"]), syllabus=SYL, textbook=BOOK)
    assert r.source_mode == "blocked" and "source_conflict" in r.reason_codes


def test_claim_conflict_with_objective_scope_blocks():
    r = resolve_source_mode(obj(), syllabus={**SYL, "claims": {"paper": "paper-2"}}, textbook=BOOK)
    assert r.source_mode == "blocked" and "source_conflict" in r.reason_codes


def test_sources_disagreeing_with_each_other_block():
    r = resolve_source_mode(obj(paper=None), syllabus={**SYL, "claims": {"paper": "paper-1"}},
                            textbook={**BOOK, "claims": {"paper": "paper-2"}})
    assert r.source_mode == "blocked" and "source_conflict" in r.reason_codes


def test_subject_claim_alias_is_not_a_conflict():
    r = resolve_source_mode(obj(), syllabus={**SYL, "claims": {"subject": "गणित"}}, textbook=BOOK)
    assert r.source_mode == "textbook"


def test_unsupported_exam_and_subject_block():
    r = resolve_source_mode(obj(exam_id="UNKNOWN"), syllabus=SYL, textbook=BOOK, supported_exams=["MSCE", "NMMS"])
    assert r.source_mode == "blocked" and "unsupported_exam" in r.reason_codes
    r = resolve_source_mode(obj(subject="Music"), syllabus=SYL, textbook=BOOK, supported_subjects=["mathematics"])
    assert r.source_mode == "blocked" and "unsupported_subject" in r.reason_codes


def test_unsupported_strategy_blocks():
    r = resolve_source_mode(obj(strategy="drawing"), syllabus=SYL, textbook=BOOK,
                            supported_strategies=["mathematics", "marathi"])
    assert r.source_mode == "blocked" and "unsupported_strategy" in r.reason_codes


def test_alias_resolution_for_exam_and_subject():
    r = resolve_source_mode(obj(exam_id="Scholarship", subject="गणित"), syllabus=SYL, textbook=BOOK,
                            supported_exams=["msce"], supported_subjects=["mathematics"],
                            exam_aliases={"MSCE": ["Scholarship", "शिष्यवृत्ती"]})
    assert r.source_mode == "textbook"
    assert r.resolved_exam == "msce" and r.resolved_subject == "mathematics"


def test_alias_does_not_change_digest_of_equivalent_objectives():
    a = resolve_source_mode(obj(subject="Maths"), syllabus=SYL, textbook=BOOK)
    b = resolve_source_mode(obj(subject="mathematics"), syllabus=SYL, textbook=BOOK)
    assert a.provenance_digest == b.provenance_digest


def test_ambiguous_alias_blocks():
    aliases = {"science": ["general"], "reasoning": ["general"]}
    r = resolve_source_mode(obj(subject="general"), syllabus=SYL, textbook=BOOK, subject_aliases=aliases,
                            supported_subjects=["science", "reasoning"])
    assert r.source_mode == "blocked" and "ambiguous_alias" in r.reason_codes


def test_unknown_requested_mode_blocks():
    r = resolve_source_mode(obj(requested_mode="magic"), syllabus=SYL, textbook=BOOK)
    assert r.source_mode == "blocked" and "unknown_requested_mode" in r.reason_codes


def test_requested_textbook_mode_without_textbook_blocks():
    r = resolve_source_mode(iq(requested_mode="textbook"), syllabus=SYL, bank=BANK)
    assert r.source_mode == "blocked" and "missing_required_textbook" in r.reason_codes


def test_textbookless_iq_requested_for_non_iq_subject_blocks():
    r = resolve_source_mode(obj(requested_mode="textbookless_iq", textbook_required=False), syllabus=SYL, bank=BANK)
    assert r.source_mode == "blocked" and "requested_mode_ineligible" in r.reason_codes


def test_syllabus_mode_requested_when_textbook_required_blocks():
    r = resolve_source_mode(obj(requested_mode="syllabus", textbook_required=True), syllabus=SYL, textbook=BOOK,
                            bank=BANK)
    assert r.source_mode == "blocked" and "requested_mode_ineligible" in r.reason_codes


def test_invalid_objective_blocks():
    r = resolve_source_mode({"subject": "Mathematics"}, syllabus=SYL, textbook=BOOK)
    assert r.source_mode == "blocked" and "invalid_objective" in r.reason_codes


def test_non_mapping_objective_raises():
    with pytest.raises(SourceModeError):
        resolve_source_mode(["not", "a", "mapping"])  # type: ignore[arg-type]
    with pytest.raises(SourceModeError):
        resolve_source_mode(obj(), syllabus="bad")  # type: ignore[arg-type]


# --- determinism / helpers ------------------------------------------------------------------

def test_provenance_digest_is_deterministic_and_sensitive():
    a = resolve_source_mode(obj(), syllabus=SYL, textbook=BOOK)
    b = resolve_source_mode(dict(reversed(list(obj().items()))), syllabus=dict(SYL), textbook=dict(BOOK))
    assert a.provenance_digest == b.provenance_digest
    changed = {**BOOK, "units": [{**BOOK["units"][0], "text": "different line"}]}
    assert resolve_source_mode(obj(), syllabus=SYL, textbook=changed).provenance_digest != a.provenance_digest
    assert resolve_source_mode(obj(depth_profile="quick"), syllabus=SYL, textbook=BOOK).provenance_digest != \
        a.provenance_digest


def test_blocked_digest_differs_from_resolved_digest():
    ok = resolve_source_mode(obj(), syllabus=SYL, textbook=BOOK)
    blocked = resolve_source_mode(obj(), syllabus=SYL)
    assert ok.provenance_digest != blocked.provenance_digest


def test_supplied_unit_digest_is_preserved():
    digest = "a" * 64
    book = {**BOOK, "units": [{**BOOK["units"][0], "provenance_digest": digest}]}
    r = resolve_source_mode(obj(), syllabus=SYL, textbook=book)
    assert r.spec.source_units[1].provenance_digest == digest


def test_resolution_to_dict_shape():
    d = resolve_source_mode(obj(), syllabus=SYL).to_dict()
    assert d["source_mode"] == "blocked"
    assert d["block_reasons"] and {"code", "message", "action"} == set(d["block_reasons"][0])
    assert d["objective_spec"]["source_mode"] == "blocked"
    assert d["source_mode"] in SOURCE_MODES


def test_normalize_label_keeps_devanagari_marks():
    assert normalize_label("  गणित! ") == "गणित"
    assert normalize_label("Mental_Ability") == "mental ability"
    assert normalize_label(None) == ""


def test_alias_table_basics():
    t = AliasTable({"mathematics": ["maths"]})
    assert t.resolve("Maths") == ("mathematics", False)
    assert t.resolve("history") == ("history", False)
    assert t.equivalent("maths", "MATHEMATICS") == (True, False)


def test_canonical_digest_and_is_digest():
    assert canonical_digest({"b": 1, "a": "ग"}) == canonical_digest({"a": "ग", "b": 1})
    assert is_digest(canonical_digest([1]))
    assert not is_digest("XYZ") and not is_digest(None)


def test_source_unit_defaults():
    u = SourceUnit.from_mapping({}, source_id="s", index=3)
    assert u.unit_id == "s#3"
    assert u.with_digest().provenance_digest
