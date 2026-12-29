"""Sprint 14 B1: deterministic objective ledger (paper structures, denominator integrity, serialization)."""

from __future__ import annotations

import json

import pytest

from vlp.lessons.objective_ledger import (
    LedgerError,
    ObjectiveEntry,
    ObjectiveLedger,
    infer_paper_structure,
    normalize_status,
    summarize,
)
from vlp.sources.source_mode import resolve_source_mode

D1 = "1" * 64


def entry(oid, status="NOT_TESTED", paper=None, **kw):
    data = {"objective_id": oid, "coverage_status": status, "subject": kw.pop("subject", "mathematics")}
    if paper is not None:
        data["paper_path"] = paper
    data.update(kw)
    return data


def test_denominator_excludes_blocked_and_not_applicable():
    led = ObjectiveLedger("MSCE", "4")
    for oid, st in [("a", "PASS"), ("b", "PASS"), ("c", "FAIL"), ("d", "NOT_TESTED"),
                    ("e", "BLOCKED"), ("f", "NOT_APPLICABLE"), ("g", "BLOCKED")]:
        led.add(entry(oid, st))
    s = led.summary()
    assert s["total"] == 7
    assert s["denominator"] == 4
    assert s["passed"] == 2
    assert s["pass_ratio"] == 0.5
    assert s["excluded"] == {"BLOCKED": 2, "NOT_APPLICABLE": 1}
    assert s["complete"] is False


def test_all_blocked_has_no_ratio_and_is_not_complete():
    led = ObjectiveLedger("MSCE")
    led.add(entry("a", "BLOCKED"))
    led.add(entry("b", "NOT_APPLICABLE"))
    s = led.summary()
    assert s["denominator"] == 0 and s["pass_ratio"] is None and s["complete"] is False


def test_empty_ledger_summary():
    s = ObjectiveLedger("MSCE").summary()
    assert s["total"] == 0 and s["pass_ratio"] is None


def test_complete_when_every_applicable_objective_passes():
    led = ObjectiveLedger("MSCE")
    led.add(entry("a", "PASS"))
    led.add(entry("b", "BLOCKED"))
    assert led.summary()["complete"] is True


def test_single_paper_structure():
    led = ObjectiveLedger("MSCE")
    led.add(entry("a", paper="paper-1"))
    led.add(entry("b", paper="paper-1"))
    assert led.structure() == "single"


def test_multi_paper_structure_and_grouping():
    led = ObjectiveLedger("JNVST")
    led.add(entry("a", "PASS", paper="paper-1"))
    led.add(entry("b", "FAIL", paper="paper-2"))
    led.add(entry("c", "BLOCKED", paper="paper-2"))
    assert led.structure() == "multi"
    by = led.by_paper()
    assert by["paper-1"]["denominator"] == 1
    assert by["paper-2"]["total"] == 2 and by["paper-2"]["denominator"] == 1


def test_nested_paper_aggregation_includes_prefixes():
    led = ObjectiveLedger("NMMS")
    led.add(entry("a", "PASS", paper=["paper-1", "section-A"]))
    led.add(entry("b", "FAIL", paper=["paper-1", "section-B"]))
    led.add(entry("c", "NOT_APPLICABLE", paper=["paper-2", "section-A"]))
    assert led.structure() == "nested"
    by = led.by_paper()
    assert by["paper-1"]["total"] == 2 and by["paper-1"]["denominator"] == 2
    assert by["paper-1/section-A"]["passed"] == 1
    assert by["paper-2"]["denominator"] == 0
    assert led.entries[0].paper == "paper-1/section-A"


def test_explicit_structure_validated():
    led = ObjectiveLedger("X", paper_structure="nested")
    assert led.structure() == "nested"
    with pytest.raises(LedgerError):
        ObjectiveLedger("X", paper_structure="weird").structure()


def test_infer_structure_helper():
    assert infer_paper_structure([]) == "single"
    assert infer_paper_structure([("p1",), ("p2",)]) == "multi"
    assert infer_paper_structure([("p1", "s1")]) == "nested"


def test_by_subject():
    led = ObjectiveLedger("MSCE")
    led.add(entry("a", "PASS", subject="marathi"))
    led.add(entry("b", "BLOCKED", subject="iq"))
    by = led.by_subject()
    assert by["marathi"]["passed"] == 1 and by["iq"]["denominator"] == 0


def test_serialization_round_trip(tmp_path):
    led = ObjectiveLedger("MSCE", "4", edition="2025", profile="scholarship", medium="mr")
    led.add(entry("a", "PASS", paper=["paper-1", "s1"], source_mode="textbook", provenance_digest=D1,
                  depth_profile="deep"))
    led.add(entry("b", "BLOCKED", source_mode="blocked", reason="missing textbook"))
    path = led.save(tmp_path / "ledger.json")
    loaded = ObjectiveLedger.load(path)
    assert loaded.to_dict() == led.to_dict()
    assert ObjectiveLedger.from_dict(json.loads(json.dumps(led.to_dict()))).entries[0].depth_profile == "deep"
    assert loaded.edition == "2025" and loaded.profile == "scholarship"


def test_ledger_digest_is_order_independent_and_status_sensitive():
    a = ObjectiveLedger("MSCE")
    a.add(entry("x", "PASS"))
    a.add(entry("y", "FAIL"))
    b = ObjectiveLedger("MSCE")
    b.add(entry("y", "FAIL"))
    b.add(entry("x", "PASS"))
    assert a.ledger_digest() == b.ledger_digest()
    b.set_status("x", "FAIL")
    assert a.ledger_digest() != b.ledger_digest()


def test_backward_compatible_old_json():
    old = {
        "exam": "MSCE",
        "class": "4",
        "entries": [
            {"id": "o1", "status": "passed", "subject": "marathi", "paper": "paper-1", "legacy_note": "keep"},
            {"id": "o2", "status": "not tested"},
            {"id": "o3", "status": "N/A"},
        ],
        "generated_by": "old-tool",
    }
    led = ObjectiveLedger.from_dict(old)
    assert led.exam_id == "MSCE" and led.class_level == "4"
    assert [e.coverage_status for e in led.entries] == ["PASS", "NOT_TESTED", "NOT_APPLICABLE"]
    assert led.entries[0].extra["legacy_note"] == "keep"
    assert led.extra["generated_by"] == "old-tool"
    assert led.to_dict()["objectives"][0]["extra"]["legacy_note"] == "keep"


def test_status_aliases_and_unknown_status():
    assert normalize_status(None) == "NOT_TESTED"
    assert normalize_status("not-applicable") == "NOT_APPLICABLE"
    assert normalize_status("blocked") == "BLOCKED"
    with pytest.raises(LedgerError):
        normalize_status("maybe")


def test_invalid_entries_rejected():
    with pytest.raises(LedgerError):
        ObjectiveEntry.from_dict({"subject": "x"})
    with pytest.raises(LedgerError):
        ObjectiveEntry.from_dict({"objective_id": "a", "source_mode": "magic"})
    with pytest.raises(LedgerError):
        ObjectiveEntry.from_dict({"objective_id": "a", "depth_profile": "huge"})
    with pytest.raises(LedgerError):
        ObjectiveEntry.from_dict({"objective_id": "a", "provenance_digest": "short"})
    with pytest.raises(LedgerError):
        ObjectiveEntry.from_dict("nope")  # type: ignore[arg-type]


def test_invalid_ledgers_rejected(tmp_path):
    with pytest.raises(LedgerError):
        ObjectiveLedger.from_dict({"objectives": []})
    with pytest.raises(LedgerError):
        ObjectiveLedger.from_dict({"exam_id": "X", "schema_version": 99})
    with pytest.raises(LedgerError):
        ObjectiveLedger.from_dict({"exam_id": "X", "objectives": {}})
    with pytest.raises(LedgerError):
        ObjectiveLedger.from_dict([])  # type: ignore[arg-type]
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(LedgerError):
        ObjectiveLedger.load(bad)
    with pytest.raises(LedgerError):
        ObjectiveLedger.load(tmp_path / "missing.json")


def test_duplicate_objective_in_same_paper_rejected_but_other_paper_allowed():
    led = ObjectiveLedger("MSCE")
    led.add(entry("a", paper="paper-1"))
    led.add(entry("a", paper="paper-2"))
    with pytest.raises(LedgerError):
        led.add(entry("a", paper="paper-1"))


def test_add_resolution_maps_modes_to_statuses():
    led = ObjectiveLedger("MSCE")
    syl = {"verified": True}
    book = {"verified": True}
    bank = {"approved": True}
    base = {"exam_id": "MSCE", "subject": "Mathematics", "paper": "paper-1"}
    led.add_resolution(resolve_source_mode({**base, "objective_id": "t"}, syllabus=syl, textbook=book))
    led.add_resolution(resolve_source_mode({**base, "objective_id": "m"}, syllabus=syl))
    led.add_resolution(resolve_source_mode({**base, "objective_id": "n", "applicable": False}))
    led.add_resolution(resolve_source_mode({**base, "objective_id": "i", "subject": "IQ"}, syllabus=syl, bank=bank),
                       coverage_status="PASS")
    statuses = {e.objective_id: (e.source_mode, e.coverage_status) for e in led.entries}
    assert statuses == {
        "t": ("textbook", "NOT_TESTED"),
        "m": ("blocked", "BLOCKED"),
        "n": ("not_applicable", "NOT_APPLICABLE"),
        "i": ("textbookless_iq", "PASS"),
    }
    assert "missing" in (next(e for e in led.entries if e.objective_id == "m").reason or "")
    assert led.summary()["denominator"] == 2


def test_blocked_resolution_cannot_be_recorded_as_pass():
    led = ObjectiveLedger("MSCE")
    blocked = resolve_source_mode({"objective_id": "m", "exam_id": "MSCE", "subject": "Mathematics"},
                                  syllabus={"verified": True})
    with pytest.raises(LedgerError):
        led.add_resolution(blocked, coverage_status="PASS")
    na = resolve_source_mode({"objective_id": "n", "exam_id": "MSCE", "subject": "Mathematics", "applicable": False})
    with pytest.raises(LedgerError):
        led.add_resolution(na, coverage_status="PASS")


def test_set_status_rules():
    led = ObjectiveLedger("MSCE")
    led.add(entry("a"))
    led.add(entry("b", source_mode="blocked", coverage_status="BLOCKED"))
    led.set_status("a", "pass", reason="teacher ok")
    assert led.entries[0].coverage_status == "PASS" and led.entries[0].reason == "teacher ok"
    with pytest.raises(LedgerError):
        led.set_status("b", "PASS")
    with pytest.raises(LedgerError):
        led.set_status("zzz", "PASS")
    led.set_status("b", "BLOCKED")


def test_summarize_helper_counts_all_statuses():
    s = summarize([])
    assert set(s["counts"]) == {"PASS", "FAIL", "BLOCKED", "NOT_TESTED", "NOT_APPLICABLE"}


def test_not_applicable_cannot_be_counted_as_pass():
    from vlp.lessons.objective_ledger import LedgerError, ObjectiveEntry, ObjectiveLedger

    ledger = ObjectiveLedger("demo")
    ledger.add(ObjectiveEntry("x", source_mode="not_applicable", coverage_status="NOT_APPLICABLE"))
    with pytest.raises(LedgerError):
        ledger.set_status("x", "PASS")
    assert ledger.summary()["denominator"] == 0
