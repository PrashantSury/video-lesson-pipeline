"""Sprint 18 / F4 end-to-end integration tests: unified release-readiness packet (F1 + F2 + F3 + F4)."""

from __future__ import annotations

import ast
import dataclasses
import json
import sys
from pathlib import Path

import pytest

from vlp import sprint18_release_readiness as rr
from vlp.lessons import exam_reconciliation as er
from vlp.qa import production_readiness as pr
from vlp.qa import quality_regression_matrix as qm

REPO_ROOT = Path(__file__).resolve().parents[1]
GATES = qm.GATE_IDS

SEPARATE_GATES = {
    "gates": {
        "episode_verification": {"human_controlled": True, "automated": False},
        "signoff": {"human_controlled": True},
        "approve": {"human_controlled": True},
        "upload": {"human_controlled": True},
    }
}


# ---------------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------------


def unit(**over):
    base = {
        "scope_id": "m4-maths", "exam_id": "msce-scholarship", "level": "4", "paper": "paper1",
        "subject": "mathematics", "medium": "marathi", "source_mode": "textbook_backed",
        "rights_status": "permitted", "assessment_kind": "mcq", "objective_ids": ["o1"],
        "textbook_required": True, "has_verified_source": True, "evidence_status": "PASS",
    }
    base.update(over)
    return base


def iq_unit(**over):
    base = unit(scope_id="iq-5", exam_id="jnvst", level="5", subject="iq", source_mode="syllabus_only",
                textbook_required=False, rights_status="not_applicable")
    base.update(over)
    return base


def gate(gid, subject="mathematics", status="PASS", kind="real_voiced_render", **extra):
    d = {"gate_id": gid, "subject": subject, "medium": "marathi", "status": status,
         "evidence_kind": kind, "details": "ok"}
    d.update(extra)
    return d


def real_gates(subject="mathematics"):
    return [gate(g, subject) for g in GATES]


def synthetic_gates(subject="mathematics"):
    """Automated gates pass on synthetic evidence; G1b audio integrity uses real voiced audio."""
    return [gate(g, subject, kind="real_voiced_render" if g == "G1b" else "automated_synthetic") for g in GATES]


def comp(case_id="c1", subject="mathematics", **over):
    d = {"case_id": case_id, "subject": subject, "medium": "marathi", "version_a_status": "PASS",
         "version_b_status": "PASS", "version_c_status": "PASS", "teacher_preferred_version": "C",
         "status": "PASS", "blocker_reason": None, "real_voiced": True}
    d.update(over)
    return d


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    (ws / "config").mkdir(parents=True)
    (ws / "config" / "exam.yaml").write_text("exam: msce\nmedium: marathi\n", encoding="utf-8")
    (ws / "ledger.json").write_text('{"episodes": ["e1"]}\n', encoding="utf-8")
    (ws / "notes").mkdir()
    (ws / "notes" / "मराठी.txt").write_text("नमस्कार विद्यार्थ्यांनो\n", encoding="utf-8")
    return ws


@pytest.fixture
def backup_ok(workspace: Path, tmp_path: Path) -> pr.BackupVerificationResult:
    dest = tmp_path / "backup.tar.gz"
    pr.create_workspace_backup(workspace, dest)
    assert pr.verify_backup_manifest(dest).status == "PASS"
    restored = pr.restore_workspace_backup(dest, tmp_path / "restored")
    assert restored.status == "PASS"
    return restored


@pytest.fixture
def security_ok(workspace: Path) -> pr.SecurityAuditReport:
    report = pr.audit_security_boundaries(workspace, human_gate_config=SEPARATE_GATES)
    assert report.status == "PASS"
    return report


def publish_guardrails_hold() -> bool:
    """Exercise the real mock-publish guardrails and return True only if every guardrail behaves."""
    ledger = pr.PublishIdempotencyLedger(max_retries=2)
    blocked = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep-1", idempotency_key="k-1", verified=True, signed_off=True, approved=False)
    unverified = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep-1", idempotency_key="k-1", verified=False, signed_off=True, approved=True)
    first = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep-1", idempotency_key="k-1", verified=True, signed_off=True, approved=True)
    dup = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep-1", idempotency_key="k-1", verified=True, signed_off=True, approved=True)
    r1 = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep-2", idempotency_key="k-2", verified=True, signed_off=True, approved=True,
        simulate_transient_error=True)
    r2 = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep-2", idempotency_key="k-2", verified=True, signed_off=True, approved=True,
        simulate_transient_error=True)
    r3 = pr.evaluate_mock_publish_attempt(
        ledger, episode_id="ep-2", idempotency_key="k-2", verified=True, signed_off=True, approved=True)
    return (
        blocked.status == "BLOCKED" and unverified.status == "BLOCKED" and first.status == "PUBLISHED"
        and dup.status == "DUPLICATE_SKIPPED" and r1.status == "RETRY_ALLOWED"
        and r2.status == "RETRY_EXHAUSTED" and r3.status == "RETRY_EXHAUSTED"
        and all(rec.mode == "mock" for rec in ledger.records)
    )


@pytest.fixture
def workload_ok() -> pr.WorkloadReport:
    return pr.measure_workload_budget("packet-assembly", lambda: sum(range(1000)), iterations=3,
                                      max_wall_time_ms=60_000)


def current_state_recon() -> er.ExamReconciliationReport:
    """Today's real situation: textbookless IQ evidenced N/A for textbook, Maths blocked on real PDFs."""
    return er.reconcile_exam_matrix([
        iq_unit(evidence_status="EVIDENCED_NA"),
        unit(scope_id="m4-maths", has_verified_source=False, evidence_status="BLOCKED",
             blocker_reason="missing_verified_source"),
        unit(scope_id="m7-maths", level="7", evidence_status="PASS"),
    ])


def current_state_matrix() -> qm.QualityRegressionMatrix:
    return qm.build_quality_regression_matrix(
        gate_evaluations=synthetic_gates("mathematics") + synthetic_gates("iq"),
        comparisons=[comp("maths-cmp", real_voiced=False, status="BLOCKED")],
        q132_q133_status="NOT_TESTED",
        legacy_editor_regression_status="PASS",
        human_gates_pending=["teacher listening review of real voiced renders"],
    )


def universal_recon() -> er.ExamReconciliationReport:
    return er.reconcile_exam_matrix([
        iq_unit(evidence_status="PASS"),
        unit(scope_id="m4-maths"),
        unit(scope_id="m7-science", level="7", subject="science"),
    ], expected_scope_ids=["iq-5", "m4-maths", "m7-science"])


def universal_matrix() -> qm.QualityRegressionMatrix:
    return qm.build_quality_regression_matrix(
        gate_evaluations=real_gates("mathematics") + real_gates("iq") + real_gates("science"),
        comparisons=[comp("maths-cmp"), comp("iq-cmp", "iq"), comp("sci-cmp", "science")],
        q132_q133_status="PASS", legacy_editor_regression_status="PASS", human_gates_pending=(),
    )


def owner_approved() -> rr.OwnerReleaseDecision:
    return rr.OwnerReleaseDecision(decision="UNIVERSAL_RELEASE_APPROVED", decided_by="Prashant Suryawanshi",
                                   decided_at_utc="2026-12-23T08:00:00Z", reviewed_revision="a" * 40,
                                   scope_note="all configured exams")


def build_current(security_ok, backup_ok, workload_ok, **over):
    kwargs = dict(reconciliation=current_state_recon(), quality_matrix=current_state_matrix(),
                  security_audit=security_ok, backup_verification=backup_ok, workload_report=workload_ok,
                  publish_guardrail_verified=publish_guardrails_hold())
    kwargs.update(over)
    return rr.build_release_readiness_packet(**kwargs)


def build_universal(security_ok, backup_ok, workload_ok, **over):
    kwargs = dict(reconciliation=universal_recon(), quality_matrix=universal_matrix(),
                  security_audit=security_ok, backup_verification=backup_ok, workload_report=workload_ok,
                  publish_guardrail_verified=True, ci_passed_revision="a" * 40, owner_decision=owner_approved())
    kwargs.update(over)
    return rr.build_release_readiness_packet(**kwargs)


# ---------------------------------------------------------------------------------------------------
# 1. Owner decision defaults and validation
# ---------------------------------------------------------------------------------------------------


def test_owner_decision_defaults_to_pending():
    d = rr.OwnerReleaseDecision()
    assert d.decision == "PENDING_OWNER_REVIEW"
    assert d.decided_by is None and d.decided_at_utc is None
    assert d.human_gates_intact is True
    assert d.to_dict()["decision"] == "PENDING_OWNER_REVIEW"


def test_owner_decision_constants():
    assert rr.OWNER_DECISIONS == (
        "PENDING_OWNER_REVIEW", "SCOPED_RESIDUAL_RISK_ACCEPTED", "UNIVERSAL_RELEASE_APPROVED", "REJECTED")
    assert rr.DEFAULT_OWNER_DECISION == "PENDING_OWNER_REVIEW"


@pytest.mark.parametrize("raw", ["pending_owner_review", " Rejected ", "scoped_residual_risk_accepted"])
def test_owner_decision_normalizes_case(raw):
    assert rr.OwnerReleaseDecision(decision=raw).decision == raw.strip().upper()


def test_owner_decision_unknown_rejected():
    with pytest.raises(rr.ReleaseReadinessError):
        rr.OwnerReleaseDecision(decision="AUTO_APPROVED")


def test_owner_decision_non_true_human_gates_flag_is_not_intact():
    assert rr.OwnerReleaseDecision(human_gates_intact="yes").human_gates_intact is False  # type: ignore[arg-type]


def test_owner_decision_roundtrip():
    d = owner_approved()
    assert rr.OwnerReleaseDecision.from_dict(d.to_dict()) == d


# ---------------------------------------------------------------------------------------------------
# 2. End-to-end current state: automated readiness vs universal qualification
# ---------------------------------------------------------------------------------------------------


def test_current_state_packet_valid(security_ok, backup_ok, workload_ok):
    p = build_current(security_ok, backup_ok, workload_ok)
    assert rr.validate_release_readiness_packet(p) == []
    assert rr.validate_release_readiness_packet(p.to_dict()) == []


def test_current_state_untested_q132_blocks_readiness(security_ok, backup_ok, workload_ok):
    p = build_current(security_ok, backup_ok, workload_ok)
    assert p.automated_code_ready is False
    assert p.universal_qualification_ready is False
    assert p.owner_decision.decision == "PENDING_OWNER_REVIEW"


def test_current_state_iq_evidenced_na_excluded_from_denominator(security_ok, backup_ok, workload_ok):
    p = build_current(security_ok, backup_ok, workload_ok)
    s = p.reconciliation.summary
    assert s.evidenced_na_count == 1
    assert s.applicable_units == s.total_units - 1
    iq = next(e for e in p.reconciliation.entries if e.subject == "iq")
    assert iq.evidence_status == "EVIDENCED_NA"
    assert iq.is_textbookless_iq


def test_current_state_residual_items_populated(security_ok, backup_ok, workload_ok):
    p = build_current(security_ok, backup_ok, workload_ok)
    text = "\n".join(p.scoped_residual_risk_items)
    assert "m4-maths" in text and "BLOCKED" in text
    assert "teacher listening review" in text
    assert "automated_synthetic evidence only" in text
    assert "Q132/Q133" in text
    assert "Owner release decision is pending owner review." in text
    assert "iq-5" not in text  # evidenced N/A is not a blocker


def test_current_state_packet_serializes_to_json(security_ok, backup_ok, workload_ok):
    p = build_current(security_ok, backup_ok, workload_ok)
    d = json.loads(json.dumps(p.to_dict(), ensure_ascii=False))
    for key in ("schema_version", "reconciliation", "quality_matrix", "security_audit", "backup_verification",
                "workload_report", "publish_guardrail_verified", "automated_code_ready",
                "universal_qualification_ready", "scoped_residual_risk_items", "known_limitations",
                "owner_decision", "provenance_digest"):
        assert key in d
    assert d["schema_version"] == rr.RELEASE_PACKET_SCHEMA_VERSION


def test_default_owner_decision_is_pending_when_omitted(security_ok, backup_ok, workload_ok):
    p = build_current(security_ok, backup_ok, workload_ok)
    assert p.owner_decision == rr.OwnerReleaseDecision()


def test_owner_decision_mapping_accepted(security_ok, backup_ok, workload_ok):
    p = build_current(security_ok, backup_ok, workload_ok,
                      owner_decision={"decision": "SCOPED_RESIDUAL_RISK_ACCEPTED", "decided_by": "owner"})
    assert p.owner_decision.decision == "SCOPED_RESIDUAL_RISK_ACCEPTED"
    assert p.universal_qualification_ready is False


def test_scoped_residual_risk_acceptance_never_universal(security_ok, backup_ok, workload_ok):
    p = build_current(security_ok, backup_ok, workload_ok,
                      owner_decision=rr.OwnerReleaseDecision(decision="SCOPED_RESIDUAL_RISK_ACCEPTED",
                                                             decided_by="owner"))
    assert p.universal_qualification_ready is False
    assert any("scoped residual risk" in w for w in p.warnings)


def test_owner_rejection_listed(security_ok, backup_ok, workload_ok):
    p = build_universal(security_ok, backup_ok, workload_ok,
                        owner_decision=rr.OwnerReleaseDecision(decision="REJECTED", decided_by="owner"))
    assert p.universal_qualification_ready is False
    assert "Owner rejected the release." in p.scoped_residual_risk_items


def test_known_limitations_defaults_and_extra(security_ok, backup_ok, workload_ok):
    p = build_current(security_ok, backup_ok, workload_ok, known_limitations=["Extra note", ""])
    assert set(rr.DEFAULT_KNOWN_LIMITATIONS) <= set(p.known_limitations)
    assert "Extra note" in p.known_limitations


def test_wrong_input_types_rejected(security_ok, backup_ok, workload_ok):
    with pytest.raises(rr.ReleaseReadinessError):
        build_current(security_ok, backup_ok, workload_ok, reconciliation={})
    with pytest.raises(rr.ReleaseReadinessError):
        build_current(security_ok, backup_ok, workload_ok, backup_verification={"status": "PASS"})


# ---------------------------------------------------------------------------------------------------
# 3. Universal path (only reachable with real evidence and a recorded owner approval)
# ---------------------------------------------------------------------------------------------------


def test_universal_ready_only_with_real_evidence_and_owner_approval(security_ok, backup_ok, workload_ok):
    p = build_universal(security_ok, backup_ok, workload_ok)
    assert p.reconciliation.summary.universal_qualification_met is True
    assert p.quality_matrix.universal_qualification_ready is True
    assert p.automated_code_ready is True
    assert p.scoped_residual_risk_items == ()
    assert p.universal_qualification_ready is True
    assert rr.validate_release_readiness_packet(p) == []


def test_universal_evidence_but_owner_pending_is_not_universal(security_ok, backup_ok, workload_ok):
    p = build_universal(security_ok, backup_ok, workload_ok, owner_decision=None)
    assert p.universal_qualification_ready is False
    assert "Owner release decision is pending owner review." in p.scoped_residual_risk_items


def test_universal_approval_without_decider_not_universal(security_ok, backup_ok, workload_ok):
    p = build_universal(security_ok, backup_ok, workload_ok,
                        owner_decision=rr.OwnerReleaseDecision(decision="UNIVERSAL_RELEASE_APPROVED"))
    assert p.universal_qualification_ready is False


def test_universal_approval_cannot_override_blockers(security_ok, backup_ok, workload_ok):
    p = build_current(security_ok, backup_ok, workload_ok, owner_decision=owner_approved())
    assert p.universal_qualification_ready is False


def test_owner_gates_not_intact_blocks_universal(security_ok, backup_ok, workload_ok):
    p = build_universal(security_ok, backup_ok, workload_ok,
                        owner_decision=dataclasses.replace(owner_approved(), human_gates_intact=False))
    assert p.universal_qualification_ready is False
    assert p.human_gates_intact is False


# ---------------------------------------------------------------------------------------------------
# 4. F3 guardrails feeding automated readiness
# ---------------------------------------------------------------------------------------------------


def test_mock_publish_guardrails_hold():
    assert publish_guardrails_hold() is True


def test_publish_guardrail_unverified_blocks_automated_ready(security_ok, backup_ok, workload_ok):
    p = build_current(security_ok, backup_ok, workload_ok, publish_guardrail_verified=False)
    assert p.automated_code_ready is False
    assert any("Mock-publish" in i for i in p.scoped_residual_risk_items)


def test_missing_backup_blocks_automated_ready(security_ok, workload_ok):
    p = build_current(security_ok, None, workload_ok)
    assert p.automated_code_ready is False
    assert "Backup and restore verification has not been run." in p.scoped_residual_risk_items


def test_tampered_backup_fails_and_blocks_automated_ready(workspace, security_ok, workload_ok, tmp_path):
    dest = tmp_path / "dirbak"
    pr.create_workspace_backup(workspace, dest, archive=False)
    (dest / "ledger.json").write_text('{"episodes": ["tampered"]}\n', encoding="utf-8")
    bad = pr.verify_backup_manifest(dest)
    assert bad.status == "FAIL"
    p = build_current(security_ok, bad, workload_ok)
    assert p.automated_code_ready is False
    assert any(i.startswith("Backup verification is FAIL") for i in p.scoped_residual_risk_items)


def test_directory_backup_dry_run_restore(workspace, tmp_path):
    dest = tmp_path / "dirbak"
    pr.create_workspace_backup(workspace, dest, archive=False)
    target = tmp_path / "dry"
    res = pr.restore_workspace_backup(dest, target, dry_run=True)
    assert res.status == "PASS" and res.dry_run is True
    assert not target.exists() or not any(target.iterdir())


def test_security_failure_blocks_automated_and_universal(workspace, backup_ok, workload_ok):
    bad = pr.audit_security_boundaries(
        workspace, paths=[workspace / ".." / "outside.txt"],
        human_gate_config={"gates": {"approve": {"automated": True}}})
    assert bad.status == "FAIL"
    p = build_universal(bad, backup_ok, workload_ok)
    assert p.automated_code_ready is False
    assert p.universal_qualification_ready is False
    assert any(i.startswith("Security check failed") for i in p.scoped_residual_risk_items)


def test_workload_over_budget_blocks_automated_ready(security_ok, backup_ok):
    over = pr.measure_workload_budget("slow", lambda: None, max_peak_rss_kb=1)
    assert over.within_budget is False
    p = build_current(security_ok, backup_ok, over)
    assert p.automated_code_ready is False
    assert "Workload measurement exceeded its budget." in p.scoped_residual_risk_items


def test_missing_workload_blocks_readiness(security_ok, backup_ok):
    p = build_universal(security_ok, backup_ok, None)
    assert p.workload_report is None
    assert not p.automated_code_ready
    assert not p.universal_qualification_ready


def test_failed_automated_regression_blocks_automated_ready(security_ok, backup_ok, workload_ok):
    failing = qm.build_quality_regression_matrix(
        gate_evaluations=[gate(g, status="FAIL" if g == "G2" else "PASS") for g in GATES],
        comparisons=[comp()], q132_q133_status="PASS", legacy_editor_regression_status="PASS")
    p = build_current(security_ok, backup_ok, workload_ok, quality_matrix=failing)
    assert p.automated_code_ready is False
    assert any("Quality gate G2" in i and "FAIL" in i for i in p.scoped_residual_risk_items)


# ---------------------------------------------------------------------------------------------------
# 5. Forgery detection
# ---------------------------------------------------------------------------------------------------


def _resign(d):
    payload = dict(d)
    payload.pop("provenance_digest", None)
    d["provenance_digest"] = rr._canonical_digest(payload)
    return d


def test_forged_universal_flag_with_blockers_detected(security_ok, backup_ok, workload_ok):
    d = build_current(security_ok, backup_ok, workload_ok).to_dict()
    d["universal_qualification_ready"] = True
    problems = rr.validate_release_readiness_packet(_resign(d))
    assert any("universal_qualification_ready is True" in p for p in problems)
    assert any("scoped residual-risk items exist" in p for p in problems)


def test_forged_universal_flag_with_pending_owner_detected(security_ok, backup_ok, workload_ok):
    d = build_universal(security_ok, backup_ok, workload_ok, owner_decision=None).to_dict()
    d["universal_qualification_ready"] = True
    problems = rr.validate_release_readiness_packet(_resign(d))
    assert any("owner decision is 'PENDING_OWNER_REVIEW'" in p for p in problems)


def test_forged_automated_ready_detected(security_ok, backup_ok, workload_ok):
    d = build_current(security_ok, backup_ok, workload_ok, publish_guardrail_verified=False).to_dict()
    d["automated_code_ready"] = True
    assert any("automated_code_ready" in p for p in rr.validate_release_readiness_packet(_resign(d)))


def test_omitted_residual_items_detected(security_ok, backup_ok, workload_ok):
    d = build_current(security_ok, backup_ok, workload_ok).to_dict()
    d["scoped_residual_risk_items"] = []
    assert any("omits" in p for p in rr.validate_release_readiness_packet(_resign(d)))


def test_tampered_digest_detected(security_ok, backup_ok, workload_ok):
    d = build_current(security_ok, backup_ok, workload_ok).to_dict()
    d["provenance_digest"] = "0" * 64
    assert any("provenance_digest" in p for p in rr.validate_release_readiness_packet(d))


def test_collapsed_human_gates_detected(security_ok, backup_ok, workload_ok):
    d = build_current(security_ok, backup_ok, workload_ok).to_dict()
    d["human_gates"] = {"approve": "automated"}
    problems = rr.validate_release_readiness_packet(_resign(d))
    assert any("human-controlled gates" in p for p in problems)


def test_forged_reconciliation_summary_detected(security_ok, backup_ok, workload_ok):
    d = build_current(security_ok, backup_ok, workload_ok).to_dict()
    d["reconciliation"]["summary"]["universal_qualification_met"] = True
    assert any(p.startswith("reconciliation:") for p in rr.validate_release_readiness_packet(_resign(d)))


# ---------------------------------------------------------------------------------------------------
# 6. Human gates, secrets, handover report
# ---------------------------------------------------------------------------------------------------


def test_separate_human_gates_intact_in_packet(security_ok, backup_ok, workload_ok):
    d = build_current(security_ok, backup_ok, workload_ok).to_dict()
    assert d["human_gates"] == {g: "human_controlled" for g in
                                ("episode_verification", "signoff", "approve", "upload")}
    assert d["human_gates_intact"] is True


def test_secret_redaction_in_packet_and_handover(security_ok, backup_ok, workload_ok):
    secret = "sk-abcdef1234567890XYZ"
    p = build_current(
        security_ok, backup_ok, workload_ok,
        known_limitations=[f"api_key={secret}"],
        owner_decision=rr.OwnerReleaseDecision(scope_note=f"password=hunter2secret token: {secret}"),
    )
    blob = json.dumps(p.to_dict(), ensure_ascii=False)
    md = rr.render_release_handover_markdown(p)
    for leak in (secret, "hunter2secret"):
        assert leak not in blob
        assert leak not in md
    assert "[REDACTED]" in blob
    assert rr.validate_release_readiness_packet(p) == []


def test_handover_sections_present(security_ok, backup_ok, workload_ok):
    md = rr.render_release_handover_markdown(build_current(security_ok, backup_ok, workload_ok))
    for section in ("## Automated Readiness", "## Scoped Residual-Risk Items",
                    "## Backup/Recovery & Security Checks", "## Known Limitations",
                    "## Owner Release Decision"):
        assert section in md
    assert "Automated code readiness: **NO**" in md
    assert "Q132/Q133 status: NOT_TESTED" in md
    assert "Universal qualification ready: **NO**" in md
    assert "PENDING_OWNER_REVIEW" in md
    assert "m4-maths" in md


def test_handover_has_no_terminal_commands(security_ok, backup_ok, workload_ok):
    md = rr.render_release_handover_markdown(build_universal(security_ok, backup_ok, workload_ok))
    for cmd in ("pytest", "python ", "pip ", "git ", "$ ", "```"):
        assert cmd not in md
    assert "Universal qualification ready: **YES**" in md


def test_handover_reports_missing_backup_honestly(security_ok, workload_ok):
    md = rr.render_release_handover_markdown(build_current(security_ok, None, workload_ok))
    assert "Backup verification: not run" in md


# ---------------------------------------------------------------------------------------------------
# 7. Determinism and packaging
# ---------------------------------------------------------------------------------------------------


def test_digest_deterministic_for_same_inputs(security_ok, backup_ok):
    a = build_current(security_ok, backup_ok, None)
    b = build_current(security_ok, backup_ok, None)
    assert a.provenance_digest == b.provenance_digest
    assert len(a.provenance_digest) == 64


def test_digest_changes_when_owner_decision_changes(security_ok, backup_ok):
    a = build_current(security_ok, backup_ok, None)
    b = build_current(security_ok, backup_ok, None,
                      owner_decision=rr.OwnerReleaseDecision(decision="REJECTED", decided_by="owner"))
    assert a.provenance_digest != b.provenance_digest


def test_sprint18_adds_zero_new_third_party_dependencies():
    allowed_third_party = {"yaml", "PIL", "numpy", "filelock", "platformdirs"}
    stdlib = set(sys.stdlib_module_names)
    for rel in ("src/vlp/sprint18_release_readiness.py", "src/vlp/exam_reconciliation.py",
                "src/vlp/quality_regression_matrix.py", "src/vlp/production_readiness.py"):
        tree = ast.parse((REPO_ROOT / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module.split(".")[0]]
            for name in names:
                assert name in stdlib or name == "vlp" or name in allowed_third_party, f"{rel}: {name}"
    src = (REPO_ROOT / "src/vlp/sprint18_release_readiness.py").read_text(encoding="utf-8").lower()
    for forbidden in ("import openai", "import anthropic", "google.genai", "import requests", "httpx"):
        assert forbidden not in src


@pytest.mark.parametrize("revision", ["", "b" * 40])
def test_ci_must_match_owner_review(security_ok, backup_ok, workload_ok, revision):
    packet = build_universal(security_ok, backup_ok, workload_ok, ci_passed_revision=revision)
    assert not packet.universal_qualification_ready
    assert rr.validate_release_readiness_packet(packet) == []
