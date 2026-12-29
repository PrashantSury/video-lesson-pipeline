"""Exhaustive unit tests for Sprint 18 F1 (exam reconciliation) and F2 (quality/regression matrix)."""

from __future__ import annotations

import dataclasses
import json

import pytest

from vlp.lessons import exam_reconciliation as er
from vlp.qa import quality_regression_matrix as qm

# ---------------------------------------------------------------------------------------------
# F1 helpers
# ---------------------------------------------------------------------------------------------


def unit(**over):
    base = {
        "scope_id": "s1",
        "exam_id": "scholarship",
        "level": "4",
        "paper": "paper1",
        "subject": "mathematics",
        "medium": "marathi",
        "source_mode": "textbook_backed",
        "rights_status": "permitted",
        "assessment_kind": "mcq",
        "objective_ids": ["o1"],
        "textbook_required": True,
        "has_verified_source": True,
        "evidence_status": "PASS",
    }
    base.update(over)
    return base


def iq(**over):
    base = unit(
        scope_id="iq1", subject="iq", source_mode="syllabus_only", textbook_required=False,
        rights_status="not_applicable",
    )
    base.update(over)
    return base


def only(report):
    assert len(report.entries) == 1
    return report.entries[0]


# ---------------------------------------------------------------------------------------------
# F1 constants / normalization
# ---------------------------------------------------------------------------------------------


def test_f1_constants():
    assert er.EVIDENCE_STATUSES == ("PASS", "FAIL", "BLOCKED", "NOT_TESTED", "EVIDENCED_NA")
    assert set(er.RECONCILIATION_SOURCE_MODES) == {"textbook_backed", "syllabus_only", "mixed"}
    assert set(er.RIGHTS_STATUSES) == {"permitted", "restricted", "unknown", "not_applicable"}


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("PASS", "PASS"), ("passed", "PASS"), ("fail", "FAIL"), ("BLOCKED", "BLOCKED"),
        ("not tested", "NOT_TESTED"), ("NOT_TESTED", "NOT_TESTED"), (None, "NOT_TESTED"),
        ("evidenced N/A", "EVIDENCED_NA"), ("NOT_APPLICABLE", "EVIDENCED_NA"), ("n/a", "EVIDENCED_NA"),
    ],
)
def test_status_aliases(raw, expected):
    assert er.normalize_evidence_status(raw) == expected


def test_unknown_status_and_mode_rejected():
    with pytest.raises(er.ReconciliationError):
        er.normalize_evidence_status("maybe")
    with pytest.raises(er.ReconciliationError):
        er.normalize_source_mode("weird")
    with pytest.raises(er.ReconciliationError):
        er.normalize_rights_status("maybe")


@pytest.mark.parametrize(
    "raw,expected",
    [("textbook", "textbook_backed"), ("textbook_backed", "textbook_backed"),
     ("syllabus", "syllabus_only"), ("textbookless_iq", "syllabus_only"),
     ("combined", "mixed"), ("mixed", "mixed")],
)
def test_mode_aliases(raw, expected):
    assert er.normalize_source_mode(raw) == expected


def test_unit_requires_scope_id():
    with pytest.raises(er.ReconciliationError):
        er.ExamScopeUnit.from_dict({"evidence_status": "PASS"})
    with pytest.raises(er.ReconciliationError):
        er.ExamScopeUnit.from_dict(unit(scope_id="  "))


def test_unit_to_dict_keys_and_json():
    u = er.ExamScopeUnit.from_dict(unit(paper=["p1", "sec2"], notes=["n"]))
    d = u.to_dict()
    assert set(d) == {
        "scope_id", "exam_id", "level", "paper", "subject", "medium", "source_mode", "rights_status",
        "assessment_kind", "objective_ids", "textbook_required", "has_verified_source", "evidence_status",
        "blocker_reason", "notes",
    }
    assert d["paper"] == "p1/sec2"
    assert d["objective_ids"] == ["o1"]
    assert d["notes"] == ["n"]
    json.dumps(d, ensure_ascii=False)


def test_syllabus_mode_defaults_textbook_not_required_when_unspecified():
    data = iq()
    del data["textbook_required"]
    assert er.ExamScopeUnit.from_dict(data).textbook_required is False


def test_unit_is_frozen():
    u = er.ExamScopeUnit.from_dict(unit())
    with pytest.raises(dataclasses.FrozenInstanceError):
        u.evidence_status = "FAIL"  # type: ignore[misc]


# ---------------------------------------------------------------------------------------------
# F1 rules
# ---------------------------------------------------------------------------------------------


def test_clean_pass_stays_pass():
    r = er.reconcile_exam_matrix([unit()], expected_scope_ids=[unit()["scope_id"]])
    assert only(r).evidence_status == "PASS"
    assert r.summary.universal_qualification_met is True
    assert r.blockers == ()


@pytest.mark.parametrize("rights", ["restricted", "unknown"])
@pytest.mark.parametrize("claimed", ["PASS", "NOT_TESTED", "FAIL"])
def test_restricted_or_unknown_rights_textbook_required_blocked(rights, claimed):
    r = er.reconcile_exam_matrix([unit(rights_status=rights, evidence_status=claimed)])
    e = only(r)
    if claimed == "FAIL":
        assert e.evidence_status in ("FAIL", "BLOCKED")
    else:
        assert e.evidence_status == "BLOCKED"
    assert e.evidence_status != "PASS"
    assert r.summary.universal_qualification_met is False


@pytest.mark.parametrize("claimed", ["PASS", "NOT_TESTED"])
def test_missing_verified_source_textbook_required_blocked(claimed):
    e = only(er.reconcile_exam_matrix([unit(has_verified_source=False, evidence_status=claimed)]))
    assert e.evidence_status == "BLOCKED"
    assert e.blocker_reason == er.BLOCK_MISSING_SOURCE


def test_claimed_fail_with_missing_source_not_pass():
    e = only(er.reconcile_exam_matrix([unit(has_verified_source=False, evidence_status="FAIL")]))
    assert e.evidence_status != "PASS"


def test_mixed_mode_requires_verified_source_and_rights():
    assert only(er.reconcile_exam_matrix([unit(source_mode="mixed")])).evidence_status == "PASS"
    assert only(er.reconcile_exam_matrix([unit(source_mode="mixed", has_verified_source=False)])).evidence_status == "BLOCKED"
    assert only(er.reconcile_exam_matrix([unit(source_mode="combined", rights_status="restricted")])).evidence_status == "BLOCKED"


def test_textbookless_iq_missing_textbook_with_verified_syllabus_is_not_failed():
    for claimed in ("PASS", "FAIL", "BLOCKED"):
        data = iq(evidence_status=claimed, blocker_reason="missing_textbook")
        e = only(er.reconcile_exam_matrix([data]))
        assert e.evidence_status == "PASS", claimed
        assert any("evidenced N/A" in n for n in e.notes)


def test_textbookless_iq_pass_stays_in_denominator():
    r = er.reconcile_exam_matrix([iq(), unit()], expected_scope_ids=[iq()["scope_id"], unit()["scope_id"]])
    assert r.summary.applicable_units == 2
    assert r.summary.pass_count == 2
    assert r.summary.universal_qualification_met is True


def test_textbookless_iq_without_syllabus_or_bank_blocked():
    for claimed in ("PASS", "NOT_TESTED", "FAIL", "EVIDENCED_NA"):
        e = only(er.reconcile_exam_matrix([iq(has_verified_source=False, evidence_status=claimed)]))
        assert e.evidence_status == "BLOCKED"
        assert e.blocker_reason == er.BLOCK_MISSING_SYLLABUS


def test_textbookless_iq_real_failure_preserved():
    e = only(er.reconcile_exam_matrix([iq(evidence_status="FAIL", blocker_reason="wrong_answer_key")]))
    assert e.evidence_status == "FAIL"


def test_textbookless_iq_not_tested_preserved():
    e = only(er.reconcile_exam_matrix([iq(evidence_status="NOT_TESTED")]))
    assert e.evidence_status == "NOT_TESTED"


def test_textbookless_iq_restricted_rights_blocked():
    e = only(er.reconcile_exam_matrix([iq(rights_status="restricted")]))
    assert e.evidence_status == "BLOCKED"


def test_textbookless_iq_unknown_rights_cannot_pass():
    e = only(er.reconcile_exam_matrix([iq(rights_status="unknown")]))
    assert e.evidence_status == "BLOCKED"


def test_syllabus_only_but_textbook_required_blocked():
    e = only(er.reconcile_exam_matrix([unit(source_mode="syllabus_only", textbook_required=True)]))
    assert e.evidence_status == "BLOCKED"


def test_evidenced_na_needs_evidence():
    e = only(er.reconcile_exam_matrix([unit(evidence_status="EVIDENCED_NA")]))
    assert e.evidence_status == "BLOCKED"
    e2 = only(er.reconcile_exam_matrix([unit(evidence_status="EVIDENCED_NA", notes=["Subject not in this paper."])]))
    assert e2.evidence_status == "EVIDENCED_NA"


def test_not_tested_preserved_when_sources_ok():
    assert only(er.reconcile_exam_matrix([unit(evidence_status="NOT_TESTED")])).evidence_status == "NOT_TESTED"


def test_accepts_dataclass_inputs():
    u = er.ExamScopeUnit.from_dict(unit())
    assert er.reconcile_exam_matrix([u]).summary.pass_count == 1


def test_duplicate_scope_ids_rejected():
    with pytest.raises(er.ReconciliationError, match="Duplicate"):
        er.reconcile_exam_matrix([unit(), unit()])


# ---------------------------------------------------------------------------------------------
# F1 summary / denominator honesty
# ---------------------------------------------------------------------------------------------


def test_empty_matrix():
    r = er.reconcile_exam_matrix([])
    s = r.summary
    assert (s.total_units, s.applicable_units, s.pass_rate_applicable) == (0, 0, 0.0)
    assert s.universal_qualification_met is False
    assert er.validate_reconciliation_report(r) == []


def test_denominator_excludes_evidenced_na():
    r = er.reconcile_exam_matrix([
        unit(scope_id="a"),
        unit(scope_id="b", evidence_status="EVIDENCED_NA", notes=["Not offered at this level."]),
        unit(scope_id="c", evidence_status="EVIDENCED_NA", notes=["Not offered at this level."]),
        unit(scope_id="d", evidence_status="NOT_TESTED"),
    ])
    s = r.summary
    assert s.total_units == 4
    assert s.evidenced_na_count == 2
    assert s.applicable_units == 2
    assert s.pass_count == 1
    assert s.pass_rate_applicable == 0.5
    assert s.universal_qualification_met is False


def test_all_na_never_universal():
    r = er.reconcile_exam_matrix([unit(evidence_status="EVIDENCED_NA", notes=["n/a evidenced"])])
    assert r.summary.applicable_units == 0
    assert r.summary.universal_qualification_met is False


@pytest.mark.parametrize("bad", ["FAIL", "BLOCKED", "NOT_TESTED"])
def test_any_non_pass_applicable_breaks_universal(bad):
    r = er.reconcile_exam_matrix([unit(scope_id="a"), unit(scope_id="b", evidence_status=bad)])
    assert r.summary.universal_qualification_met is False
    assert len(r.blockers) == 1
    assert r.blockers[0]["scope_id"] == "b"


def test_summary_counts_sum_to_total():
    r = er.reconcile_exam_matrix([
        unit(scope_id="a"), unit(scope_id="b", evidence_status="FAIL"),
        unit(scope_id="c", has_verified_source=False), unit(scope_id="d", evidence_status="NOT_TESTED"),
        unit(scope_id="e", evidence_status="EVIDENCED_NA", notes=["x"]),
    ])
    s = r.summary
    assert s.pass_count + s.fail_count + s.blocked_count + s.not_tested_count + s.evidenced_na_count == s.total_units
    assert (s.pass_count, s.fail_count, s.blocked_count, s.not_tested_count, s.evidenced_na_count) == (1, 1, 1, 1, 1)


def test_breakdowns_by_exam_and_subject():
    r = er.reconcile_exam_matrix([
        unit(scope_id="a", exam_id="e1", subject="maths"),
        unit(scope_id="b", exam_id="e1", subject="marathi", evidence_status="NOT_TESTED"),
        iq(scope_id="c", exam_id="e2"),
        unit(scope_id="d", exam_id="e2", subject="maths", evidence_status="EVIDENCED_NA", notes=["x"]),
    ])
    assert r.by_exam["e1"]["total"] == 2
    assert r.by_exam["e2"]["EVIDENCED_NA"] == 1
    assert r.by_exam["e2"]["applicable"] == 1
    assert r.by_subject["maths"]["total"] == 2
    assert r.by_subject["iq"]["PASS"] == 1


def test_summary_to_dict_keys():
    d = er.reconcile_exam_matrix([unit()]).summary.to_dict()
    for k in ("total_units", "applicable_units", "pass_count", "fail_count", "blocked_count",
              "not_tested_count", "evidenced_na_count", "pass_rate_applicable",
              "universal_qualification_met", "scoped_residual_risk"):
        assert k in d


def test_report_to_dict_keys_and_json_devanagari():
    r = er.reconcile_exam_matrix([unit(subject="गणित", notes=["टीप"])])
    d = r.to_dict()
    assert set(d) >= {"schema_version", "entries", "summary", "by_exam", "by_subject", "blockers",
                      "provenance_digest", "warnings"}
    text = json.dumps(d, ensure_ascii=False)
    assert "गणित" in text
    assert len(r.provenance_digest) == 64


def test_digest_deterministic_and_sensitive():
    a = er.reconcile_exam_matrix([unit()])
    b = er.reconcile_exam_matrix([unit()])
    c = er.reconcile_exam_matrix([unit(evidence_status="NOT_TESTED")])
    assert a.provenance_digest == b.provenance_digest
    assert a.provenance_digest != c.provenance_digest


# ---------------------------------------------------------------------------------------------
# F1 validation
# ---------------------------------------------------------------------------------------------


def test_validate_good_report():
    r = er.reconcile_exam_matrix([unit(), iq(), unit(scope_id="x", has_verified_source=False)])
    assert er.validate_reconciliation_report(r) == []
    assert er.validate_reconciliation_report(r.to_dict()) == []


def test_validate_detects_inflated_denominator():
    d = er.reconcile_exam_matrix([unit(), unit(scope_id="n", evidence_status="EVIDENCED_NA", notes=["x"])]).to_dict()
    d["summary"]["applicable_units"] = 2
    problems = er.validate_reconciliation_report(d)
    assert any("denominator" in p or "applicable_units" in p for p in problems)


def test_validate_detects_false_pass_restricted_rights():
    d = er.reconcile_exam_matrix([unit()]).to_dict()
    d["entries"][0]["rights_status"] = "restricted"
    assert any("restricted" in p for p in er.validate_reconciliation_report(d))


def test_validate_detects_false_pass_missing_source():
    d = er.reconcile_exam_matrix([unit()]).to_dict()
    d["entries"][0]["has_verified_source"] = False
    assert any("verified" in p for p in er.validate_reconciliation_report(d))


def test_validate_detects_tampered_digest():
    d = er.reconcile_exam_matrix([unit()]).to_dict()
    d["provenance_digest"] = "0" * 64
    assert any("provenance_digest" in p for p in er.validate_reconciliation_report(d))


def test_validate_detects_false_universal_flag():
    d = er.reconcile_exam_matrix([unit(evidence_status="NOT_TESTED")]).to_dict()
    d["summary"]["universal_qualification_met"] = True
    assert any("universal" in p for p in er.validate_reconciliation_report(d))


def test_validate_bad_entries_type():
    assert er.validate_reconciliation_report({"entries": "nope"}) != []


# ---------------------------------------------------------------------------------------------
# F2 helpers
# ---------------------------------------------------------------------------------------------

SUBJECTS = ["mathematics", "iq", "marathi"]


def gate(gid, subject="mathematics", status="PASS", kind="real_voiced_render", **extra):
    d = {"gate_id": gid, "subject": subject, "medium": "marathi", "status": status,
         "evidence_kind": kind, "details": "ok"}
    d.update(extra)
    return d


def all_gates(subject="mathematics", **extra):
    return [gate(g, subject, **extra) for g in qm.GATE_IDS]


def synthetic_gates_real_audio(subject="mathematics"):
    """Automated synthetic gates, except G1b which needs real voiced audio to pass."""
    return [gate(g, subject, kind="real_voiced_render" if g == "G1b" else "automated_synthetic",
                 has_real_voiced_audio=True) for g in qm.GATE_IDS]


def comp(case_id="c1", subject="mathematics", **over):
    d = {"case_id": case_id, "subject": subject, "medium": "marathi", "version_a_status": "PASS",
         "version_b_status": "PASS", "version_c_status": "PASS", "teacher_preferred_version": "C",
         "status": "PASS", "blocker_reason": None, "real_voiced": True}
    d.update(over)
    return d


def build(gates, comps, q="PASS", legacy="PASS", pending=()):
    return qm.build_quality_regression_matrix(
        gate_evaluations=gates, comparisons=comps, q132_q133_status=q,
        legacy_editor_regression_status=legacy, human_gates_pending=pending,
    )


# ---------------------------------------------------------------------------------------------
# F2 gates
# ---------------------------------------------------------------------------------------------


def test_f2_constants():
    assert qm.GATE_IDS == ("G1a", "G1b", "G2", "G3", "G4", "G5", "G6", "G7")
    assert set(qm.EVIDENCE_KINDS) == {"automated_synthetic", "real_voiced_render", "human_teacher_review", "missing"}


def test_unknown_gate_rejected():
    with pytest.raises(qm.QualityMatrixError):
        qm.evaluate_quality_gates([gate("G9")])


def test_gate_to_dict_keys():
    g = qm.evaluate_quality_gates([gate("G2", defects=["d"])])[0]
    assert g.to_dict() == {"gate_id": "G2", "subject": "mathematics", "medium": "marathi", "status": "PASS",
                           "evidence_kind": "real_voiced_render", "details": "ok", "defects": ["d"]}


def test_g1b_real_voiced_pass_kept():
    g = qm.evaluate_quality_gates([gate("G1b", has_real_voiced_audio=True)])[0]
    assert g.status == "PASS"


def test_g1b_without_real_audio_blocked():
    for extra in ({"has_real_voiced_audio": False}, {"evidence_kind": "missing"},
                  {"evidence_kind": "automated_synthetic"}):
        g = qm.evaluate_quality_gates([gate("G1b", **extra)])[0]
        assert g.status == "BLOCKED", extra


def test_g1b_silent_or_ref2_fail():
    assert qm.evaluate_quality_gates([gate("G1b", audio_silent=True)])[0].status == "FAIL"
    g = qm.evaluate_quality_gates([gate("G1b", ref2_defect=True)])[0]
    assert g.status == "FAIL"
    assert "ref2_numeric_mismatch" in g.defects


def test_g1b_blocked_and_fail_inputs_preserved():
    assert qm.evaluate_quality_gates([gate("G1b", status="BLOCKED")])[0].status == "BLOCKED"
    assert qm.evaluate_quality_gates([gate("G1b", status="FAIL")])[0].status == "FAIL"
    assert qm.evaluate_quality_gates([gate("G1b", status="NOT_TESTED")])[0].status == "NOT_TESTED"


@pytest.mark.parametrize("rstatus,expected", [("BLOCKED", "BLOCKED"), ("FAIL", "FAIL"), ("PASS", "PASS")])
def test_g1b_from_sprint16_voiced_report(rstatus, expected):
    rep = {"status": rstatus, "checks": [], "defects": [{"message": "x"}] if rstatus == "FAIL" else []}
    g = qm.evaluate_quality_gates([gate("G1b", status="PASS", voiced_g1b_report=rep)])[0]
    assert g.status == expected
    if rstatus == "FAIL":
        assert "x" in g.defects


@pytest.mark.parametrize("gid", ["G3", "G4"])
def test_unverified_crop_blocks_real_content_visual_pass(gid):
    g = qm.evaluate_quality_gates([gate(gid, s10_02_crop_verified=False)])[0]
    assert g.status == "BLOCKED"
    g2 = qm.evaluate_quality_gates([gate(gid, kind="human_teacher_review", crop_review_status="rejected")])[0]
    assert g2.status == "BLOCKED"


@pytest.mark.parametrize("gid", ["G3", "G4"])
def test_verified_crop_allows_visual_pass(gid):
    assert qm.evaluate_quality_gates([gate(gid, s10_02_crop_verified=True)])[0].status == "PASS"


@pytest.mark.parametrize("gid", ["G3", "G4"])
def test_synthetic_visual_pass_stays_synthetic_only(gid):
    g = qm.evaluate_quality_gates([gate(gid, kind="automated_synthetic", s10_02_crop_verified=False)])[0]
    assert g.status == "PASS"
    assert g.evidence_kind == "automated_synthetic"
    m = build(all_gates(), [comp()])
    assert m.universal_qualification_ready is True
    gates = [x for x in all_gates() if x["gate_id"] != gid] + [gate(gid, kind="automated_synthetic")]
    assert build(gates, [comp()]).universal_qualification_ready is False


def test_crop_not_used_does_not_block():
    g = qm.evaluate_quality_gates([gate("G3", s10_02_crop_verified=False, uses_textbook_crop=False)])[0]
    assert g.status == "PASS"


def test_pass_without_evidence_becomes_not_tested():
    assert qm.evaluate_quality_gates([gate("G2", kind="missing")])[0].status == "NOT_TESTED"


def test_evidenced_na_requires_reason():
    assert qm.evaluate_quality_gates([gate("G5", status="EVIDENCED_NA", details="")])[0].status == "BLOCKED"
    assert qm.evaluate_quality_gates([gate("G5", status="EVIDENCED_NA", details="Drawing task.")])[0].status == "EVIDENCED_NA"


def test_gate_evaluation_instances_accepted():
    g = qm.GateEvaluation("G2", "iq", "english", "FAIL", "human_teacher_review", "wrong", ("d",))
    assert qm.evaluate_quality_gates([g])[0].status == "FAIL"


# ---------------------------------------------------------------------------------------------
# F2 comparisons
# ---------------------------------------------------------------------------------------------


def test_comparison_pass_kept():
    m = build(all_gates(), [comp()])
    assert m.comparisons[0].status == "PASS"


def test_comparison_missing_teacher_not_tested():
    m = build(all_gates(), [comp(teacher_preferred_version=None)])
    assert m.comparisons[0].status == "NOT_TESTED"
    assert m.universal_qualification_ready is False


def test_comparison_invalid_teacher_version():
    assert build(all_gates(), [comp(teacher_preferred_version="D")]).comparisons[0].status == "NOT_TESTED"


@pytest.mark.parametrize("v", ["version_a_status", "version_b_status", "version_c_status"])
def test_comparison_blocked_version_blocks(v):
    m = build(all_gates(), [comp(**{v: "BLOCKED"})])
    assert m.comparisons[0].status == "BLOCKED"


@pytest.mark.parametrize("v", ["version_a_status", "version_b_status", "version_c_status"])
def test_comparison_failed_version_fails(v):
    assert build(all_gates(), [comp(**{v: "FAIL"})]).comparisons[0].status == "FAIL"


def test_missing_voiced_evidence_is_not_a_pass():
    row = comp()
    del row["real_voiced"]
    assert not build(all_gates(), [row]).universal_qualification_ready


def test_comparison_not_real_voiced_blocked():
    assert build(all_gates(), [comp(real_voiced=False)]).comparisons[0].status == "BLOCKED"


def test_comparison_version_not_tested():
    assert build(all_gates(), [comp(version_a_status="NOT_TESTED")]).comparisons[0].status == "NOT_TESTED"


def test_comparison_to_dict_keys():
    c = build(all_gates(), [comp()]).comparisons[0]
    assert set(c.to_dict()) == {"case_id", "subject", "medium", "version_a_status", "version_b_status",
                                "version_c_status", "teacher_preferred_version", "status", "blocker_reason", "real_voiced"}


# ---------------------------------------------------------------------------------------------
# F2 matrix readiness
# ---------------------------------------------------------------------------------------------


def test_full_real_evidence_universal_ready():
    m = build(all_gates("mathematics") + all_gates("iq"), [comp(), comp("c2", "iq")])
    assert m.automated_suite_ready is True
    assert m.universal_qualification_ready is True


def test_matrix_to_dict_keys():
    d = build(all_gates(), [comp()]).to_dict()
    assert set(d) == {"schema_version", "gate_evaluations", "comparisons", "q132_q133_status",
                      "legacy_editor_regression_status", "automated_suite_ready",
                      "universal_qualification_ready", "human_gates_pending", "provenance_digest", "warnings"}
    json.dumps(d)


def test_empty_matrix_not_ready():
    m = build([], [], q="NOT_TESTED", legacy="NOT_TESTED")
    assert m.universal_qualification_ready is False
    assert m.automated_suite_ready is False


@pytest.mark.parametrize("bad", ["FAIL", "BLOCKED", "NOT_TESTED"])
def test_any_bad_gate_blocks_universal(bad):
    gates = [g for g in all_gates() if g["gate_id"] != "G7"] + [gate("G7", status=bad)]
    assert build(gates, [comp()]).universal_qualification_ready is False


def test_missing_gate_for_subject_blocks_universal():
    gates = [g for g in all_gates() if g["gate_id"] != "G6"]
    m = build(gates, [comp()])
    assert m.universal_qualification_ready is False
    assert any("missing" in w for w in m.warnings)


def test_subject_without_comparisons_blocks_universal():
    assert build(all_gates(), []).universal_qualification_ready is False


@pytest.mark.parametrize("bad", ["FAIL", "BLOCKED", "NOT_TESTED"])
def test_bad_comparison_blocks_universal(bad):
    assert build(all_gates(), [comp(status=bad)]).universal_qualification_ready is False


@pytest.mark.parametrize("bad", ["FAIL", "BLOCKED", "NOT_TESTED"])
def test_bad_q132_or_legacy_blocks_universal(bad):
    assert build(all_gates(), [comp()], q=bad).universal_qualification_ready is False
    assert build(all_gates(), [comp()], legacy=bad).universal_qualification_ready is False


def test_human_gates_pending_blocks_universal():
    m = build(all_gates(), [comp()], pending=["D8 owner visual review"])
    assert m.universal_qualification_ready is False
    assert m.human_gates_pending == ("D8 owner visual review",)


def test_synthetic_only_is_automated_ready_not_universal():
    m = build(synthetic_gates_real_audio(), [comp()])
    assert m.automated_suite_ready is True
    assert m.universal_qualification_ready is False


def test_evidenced_na_real_gate_allowed_for_universal():
    gates = [g for g in all_gates() if g["gate_id"] != "G5"] + [
        gate("G5", status="EVIDENCED_NA", kind="human_teacher_review", details="Drawing task, no MCQ.")]
    assert build(gates, [comp()]).universal_qualification_ready is True


def test_automated_not_ready_on_fail():
    gates = [g for g in all_gates() if g["gate_id"] != "G2"] + [gate("G2", status="FAIL")]
    assert build(gates, [comp()]).automated_suite_ready is False


def test_matrix_digest_deterministic_and_sensitive():
    a = build(all_gates(), [comp()])
    b = build(all_gates(), [comp()])
    c = build(all_gates(), [comp()], pending=["x"])
    assert a.provenance_digest == b.provenance_digest
    assert a.provenance_digest != c.provenance_digest
    assert len(a.provenance_digest) == 64


def test_render_markdown_separates_sections():
    m = build(synthetic_gates_real_audio(), [comp(status="BLOCKED", version_a_status="BLOCKED")])
    md = qm.render_matrix_markdown(m)
    assert "## Automated readiness (mechanics only)" in md
    assert "## Universal real-content qualification" in md
    assert "Automated suite ready: **YES**" in md
    assert "Universal qualification ready: **NO**" in md
    assert "| mathematics | marathi | G1b |" in md
    assert m.provenance_digest in md
    assert "गणित" not in md


def test_all_synthetic_including_g1b_not_automated_ready():
    m = build(all_gates(kind="automated_synthetic"), [comp()])
    assert next(g for g in m.gate_evaluations if g.gate_id == "G1b").status == "BLOCKED"
    assert m.automated_suite_ready is False
    assert m.universal_qualification_ready is False


def test_render_markdown_empty():
    md = qm.render_matrix_markdown(build([], []))
    assert "Universal qualification ready: **NO**" in md


def test_missing_inventory_or_scope_blocks_universal():
    assert not er.reconcile_exam_matrix([unit()]).summary.universal_qualification_met
    report = er.reconcile_exam_matrix([unit()], expected_scope_ids=[unit()["scope_id"], "other"])
    assert not report.summary.universal_qualification_met
    assert er.validate_reconciliation_report(report) == []


def test_comparisons_required_for_each_subject_medium():
    assert not build(all_gates() + all_gates("science"), [comp()]).universal_qualification_ready
    assert not build(all_gates(), [comp(medium="english")]).universal_qualification_ready
