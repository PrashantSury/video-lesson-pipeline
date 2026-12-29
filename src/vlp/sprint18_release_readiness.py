"""Sprint 18 (Phase F, Package F4): unified release-readiness packet.

Combines the F1 all-exam reconciliation, the F2 quality / regression matrix and the F3
production-readiness checks into one deterministic, honest release packet, plus a
plain-English operator handover report.

Honesty rules enforced here:

- Automated code readiness and universal real-content qualification are reported
  separately. Automated readiness is mechanics evidence only.
- ``universal_qualification_ready`` is True only when F1 universal qualification is met,
  F2 universal qualification is ready, the F3 security audit passed, backup / publish
  guardrails (and workload, if measured) pass, no scoped residual-risk item remains,
  the separate human gates are intact, and the owner recorded
  ``UNIVERSAL_RELEASE_APPROVED``. Scoped residual risk is never reported as universal.
- The owner decision defaults to ``PENDING_OWNER_REVIEW``; this module never approves,
  signs off or uploads anything. Episode verification, sign-off, approval and upload
  stay separate human-controlled gates.

Pure stdlib plus existing VLP modules. Zero new dependencies, zero paid cloud AI.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from vlp.lessons.exam_reconciliation import ExamReconciliationReport, validate_reconciliation_report
from vlp.qa.production_readiness import (
    HUMAN_GATES,
    BackupVerificationResult,
    SecurityAuditReport,
    WorkloadReport,
    contains_unredacted_secret,
    redact_secrets,
)
from vlp.qa.quality_regression_matrix import REAL_EVIDENCE_KINDS, QualityRegressionMatrix

RELEASE_PACKET_SCHEMA_VERSION = 1

OWNER_DECISIONS: tuple[str, ...] = (
    "PENDING_OWNER_REVIEW",
    "SCOPED_RESIDUAL_RISK_ACCEPTED",
    "UNIVERSAL_RELEASE_APPROVED",
    "REJECTED",
)
DEFAULT_OWNER_DECISION = "PENDING_OWNER_REVIEW"

DEFAULT_KNOWN_LIMITATIONS: tuple[str, ...] = (
    "Synthetic fixtures prove pipeline mechanics only; they are not real-content or curriculum evidence.",
    "Textbook-backed scopes stay blocked until the owner's real textbook PDFs are available and verified.",
    "Voiced audio quality needs a teacher to listen to real voiced renders; automated checks cannot replace that.",
    "Permitted textbook crops (S10-02) are verified by a human on real rendered frames.",
    "This packet never approves, signs off or uploads an episode; those stay separate human decisions.",
)


class ReleaseReadinessError(ValueError):
    """Raised for invalid release-readiness inputs."""


def _redact_obj(value: Any) -> Any:
    if isinstance(value, str):
        return redact_secrets(value)
    if isinstance(value, Mapping):
        return {str(k): _redact_obj(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact_obj(v) for v in value]
    return value


def _canonical_digest(value: Any) -> str:
    payload = json.dumps(_redact_obj(value), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _as_dict(obj: Any) -> dict[str, Any]:
    if obj is None:
        return {}
    if isinstance(obj, Mapping):
        return dict(obj)
    to_dict = getattr(obj, "to_dict", None)
    if callable(to_dict):
        result = to_dict()
        return dict(result) if isinstance(result, Mapping) else {}
    return {}


@dataclass(frozen=True)
class OwnerReleaseDecision:
    """The owner's release decision. Defaults to pending; code never auto-approves."""

    decision: str = DEFAULT_OWNER_DECISION
    decided_by: str | None = None
    decided_at_utc: str | None = None
    reviewed_revision: str = ""
    scope_note: str = ""
    human_gates_intact: bool = True

    def __post_init__(self) -> None:
        decision = str(self.decision or DEFAULT_OWNER_DECISION).strip().upper()
        if decision not in OWNER_DECISIONS:
            raise ReleaseReadinessError(
                f"unknown owner decision {self.decision!r}; expected one of {OWNER_DECISIONS}"
            )
        object.__setattr__(self, "decision", decision)
        object.__setattr__(self, "human_gates_intact", self.human_gates_intact is True)

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "decided_by": None if self.decided_by is None else redact_secrets(str(self.decided_by)),
            "decided_at_utc": self.decided_at_utc,
            "reviewed_revision": self.reviewed_revision,
            "scope_note": redact_secrets(str(self.scope_note)),
            "human_gates_intact": self.human_gates_intact,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> OwnerReleaseDecision:
        return cls(
            decision=str(data.get("decision") or DEFAULT_OWNER_DECISION),
            decided_by=None if data.get("decided_by") is None else str(data["decided_by"]),
            decided_at_utc=None if data.get("decided_at_utc") is None else str(data["decided_at_utc"]),
            reviewed_revision=str(data.get("reviewed_revision") or ""),
            scope_note=str(data.get("scope_note") or ""),
            human_gates_intact=data.get("human_gates_intact", True) is True,
        )


@dataclass(frozen=True)
class ReleaseReadinessPacket:
    schema_version: int
    reconciliation: ExamReconciliationReport
    quality_matrix: QualityRegressionMatrix
    security_audit: SecurityAuditReport
    backup_verification: BackupVerificationResult | None
    workload_report: WorkloadReport | None
    ci_passed_revision: str
    publish_guardrail_verified: bool
    automated_code_ready: bool
    universal_qualification_ready: bool
    scoped_residual_risk_items: tuple[str, ...]
    known_limitations: tuple[str, ...]
    owner_decision: OwnerReleaseDecision
    provenance_digest: str
    human_gates_intact: bool = True
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "schema_version": self.schema_version,
            "reconciliation": self.reconciliation.to_dict(),
            "quality_matrix": self.quality_matrix.to_dict(),
            "security_audit": self.security_audit.to_dict(),
            "backup_verification": None if self.backup_verification is None else self.backup_verification.to_dict(),
            "workload_report": None if self.workload_report is None else self.workload_report.to_dict(),
            "ci_passed_revision": self.ci_passed_revision,
            "publish_guardrail_verified": self.publish_guardrail_verified,
            "automated_code_ready": self.automated_code_ready,
            "universal_qualification_ready": self.universal_qualification_ready,
            "scoped_residual_risk_items": list(self.scoped_residual_risk_items),
            "known_limitations": list(self.known_limitations),
            "owner_decision": self.owner_decision.to_dict(),
            "provenance_digest": self.provenance_digest,
            "human_gates": {g: "human_controlled" for g in HUMAN_GATES},
            "human_gates_intact": self.human_gates_intact,
            "warnings": list(self.warnings),
        }
        redacted = _redact_obj(data)
        assert isinstance(redacted, dict)
        return redacted


# ---------------------------------------------------------------------------------------------------
# Derivation helpers (work on serialized dicts, so validation can re-derive every claim)
# ---------------------------------------------------------------------------------------------------


def _security_passed(sec: Mapping[str, Any]) -> bool:
    return sec.get("status") == "PASS" and int(sec.get("checks_failed", 0) or 0) == 0


def _backup_passed(bk: Mapping[str, Any] | None) -> bool:
    return bk is not None and bk.get("status") == "PASS"


def _workload_ok(wl: Mapping[str, Any] | None) -> bool:
    return wl is not None and wl.get("within_budget") is True


def _derive_automated_ready(
    matrix: Mapping[str, Any],
    sec: Mapping[str, Any],
    bk: Mapping[str, Any] | None,
    wl: Mapping[str, Any] | None,
    publish_ok: bool,
) -> bool:
    return (
        matrix.get("automated_suite_ready") is True
        and _security_passed(sec)
        and _backup_passed(bk)
        and publish_ok is True
        and _workload_ok(wl)
    )


def _collect_residual_items(
    recon: Mapping[str, Any],
    matrix: Mapping[str, Any],
    sec: Mapping[str, Any],
    bk: Mapping[str, Any] | None,
    wl: Mapping[str, Any] | None,
    publish_ok: bool,
    owner: Mapping[str, Any],
    human_gates_intact: bool,
) -> list[str]:
    items: list[str] = []

    summary = dict(recon.get("summary") or {})
    blockers = list(recon.get("blockers") or [])
    for raw in blockers:
        b = dict(raw)
        items.append(
            f"Exam scope {b.get('scope_id')} ({b.get('exam_id') or 'unspecified exam'}, "
            f"{b.get('subject') or 'unspecified subject'}) is {b.get('status')}: {b.get('reason')}."
        )
    if not recon.get("entries"):
        items.append("No exam scope units were reconciled.")
    elif summary.get("universal_qualification_met") is not True and not blockers:
        items.append("All-exam reconciliation does not meet universal qualification.")

    expected_ids = set(recon.get("expected_scope_ids") or ())
    present_ids = {e.get("scope_id") for e in recon.get("entries", [])}
    if not expected_ids:
        items.append("Configured exam scope inventory is missing.")
    elif expected_ids != present_ids:
        items.append(f"Missing configured scopes: {sorted(expected_ids - present_ids)}. "
                     f"Unexpected scopes: {sorted(present_ids - expected_ids)}.")
    required = {(e.get("subject"), e.get("medium")) for e in recon.get("entries", [])
                if e.get("evidence_status") == "PASS"}
    compared = {(c.get("subject"), c.get("medium")) for c in matrix.get("comparisons", [])
                if c.get("status") == "PASS"}
    for subject, medium in sorted(required - compared):
        items.append(f"Missing passing teacher comparison for {subject} ({medium}).")
    matrix_start = len(items)
    gates = list(matrix.get("gate_evaluations") or [])
    for raw in gates:
        g = dict(raw)
        label = f"Quality gate {g.get('gate_id')} for {g.get('subject') or 'unspecified'} ({g.get('medium') or '-'})"
        status = g.get("status")
        if status not in ("PASS", "EVIDENCED_NA"):
            defects = g.get("defects") or []
            detail = f" Defects: {'; '.join(str(x) for x in defects)}." if defects else ""
            items.append(f"{label} is {status}.{detail}")
        elif g.get("evidence_kind") not in REAL_EVIDENCE_KINDS:
            items.append(
                f"{label} is {status} on {g.get('evidence_kind')} evidence only; real voiced render or "
                "teacher review evidence is still needed."
            )
    if not gates:
        items.append("No quality gate evaluations were supplied.")
    comparisons = list(matrix.get("comparisons") or [])
    for raw in comparisons:
        c = dict(raw)
        if c.get("status") != "PASS" or c.get("real_voiced") is not True:
            items.append(
                f"Voiced A/B/C comparison {c.get('case_id')} ({c.get('subject') or 'unspecified'}) is "
                f"{c.get('status')}: {c.get('blocker_reason') or 'not passed'}."
            )
    if not comparisons:
        items.append("No voiced A/B/C teacher comparisons were supplied.")
    for label, key in (
        ("Q132/Q133 regression", "q132_q133_status"),
        ("Legacy/editor regression", "legacy_editor_regression_status"),
    ):
        if matrix.get(key) != "PASS":
            items.append(f"{label} is {matrix.get(key)}.")
    for h in matrix.get("human_gates_pending") or []:
        items.append(f"Human review pending: {h}.")
    if matrix.get("universal_qualification_ready") is not True and len(items) == matrix_start:
        items.append("Quality and regression matrix is not universally qualified.")

    if not _security_passed(sec):
        fails = [dict(f) for f in (sec.get("findings") or []) if dict(f).get("severity") == "FAIL"]
        if fails:
            for f in fails:
                items.append(f"Security check failed ({f.get('category')}): {f.get('message')}.")
        else:
            items.append(f"Security boundary audit is {sec.get('status')}.")

    if bk is None:
        items.append("Backup and restore verification has not been run.")
    elif bk.get("status") != "PASS":
        items.append(f"Backup verification is {bk.get('status')}.")
    if publish_ok is not True:
        items.append("Mock-publish human-gate, duplicate and retry guardrails have not been verified.")
    if wl is None:
        items.append("Workload measurement missing.")
    elif not _workload_ok(wl):
        items.append("Workload measurement exceeded its budget.")

    if not human_gates_intact or owner.get("human_gates_intact") is not True:
        items.append(
            "Separate human-controlled gates (episode verification, sign-off, approval, upload) are not intact."
        )

    decision = owner.get("decision", DEFAULT_OWNER_DECISION)
    if decision == DEFAULT_OWNER_DECISION:
        items.append("Owner release decision is pending owner review.")
    elif decision == "REJECTED":
        items.append("Owner rejected the release.")
    elif decision == "UNIVERSAL_RELEASE_APPROVED" and not str(owner.get("decided_by") or "").strip():
        items.append("Owner universal release approval has no recorded decision maker.")

    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        redacted = redact_secrets(item)
        if redacted not in seen:
            seen.add(redacted)
            out.append(redacted)
    return out


def _revision_blockers(owner: Mapping[str, Any], revision: Any) -> list[str]:
    if not isinstance(revision, str) or len(revision) != 40 or any(c not in "0123456789abcdef" for c in revision):
        return ["Full CI pass for a specific Git revision is missing."]
    if owner.get("decision") == "UNIVERSAL_RELEASE_APPROVED" and owner.get("reviewed_revision") != revision:
        return ["Owner review and passing CI must refer to the same revision."]
    return []


def _derive_universal(
    recon: Mapping[str, Any],
    matrix: Mapping[str, Any],
    sec: Mapping[str, Any],
    owner: Mapping[str, Any],
    residual: list[str],
    automated_ready: bool,
    human_gates_intact: bool,
) -> bool:
    summary = dict(recon.get("summary") or {})
    return (
        summary.get("universal_qualification_met") is True
        and matrix.get("universal_qualification_ready") is True
        and _security_passed(sec)
        and automated_ready
        and human_gates_intact
        and owner.get("human_gates_intact") is True
        and owner.get("decision") == "UNIVERSAL_RELEASE_APPROVED"
        and bool(str(owner.get("decided_by") or "").strip())
        and not residual
    )


def _coerce_owner(owner_decision: OwnerReleaseDecision | Mapping[str, Any] | None) -> OwnerReleaseDecision:
    if owner_decision is None:
        return OwnerReleaseDecision()
    if isinstance(owner_decision, OwnerReleaseDecision):
        return owner_decision
    if isinstance(owner_decision, Mapping):
        return OwnerReleaseDecision.from_dict(owner_decision)
    raise ReleaseReadinessError("owner_decision must be an OwnerReleaseDecision, a mapping, or None")


def build_release_readiness_packet(
    *,
    reconciliation: ExamReconciliationReport,
    quality_matrix: QualityRegressionMatrix,
    security_audit: SecurityAuditReport,
    backup_verification: BackupVerificationResult | None = None,
    workload_report: WorkloadReport | None = None,
    publish_guardrail_verified: bool = False,
    known_limitations: Iterable[str] = (),
    ci_passed_revision: str = "",
    owner_decision: OwnerReleaseDecision | Mapping[str, Any] | None = None,
) -> ReleaseReadinessPacket:
    """Assemble the unified Phase F release-readiness packet (never auto-approves a release)."""
    if not isinstance(reconciliation, ExamReconciliationReport):
        raise ReleaseReadinessError("reconciliation must be an ExamReconciliationReport")
    if not isinstance(quality_matrix, QualityRegressionMatrix):
        raise ReleaseReadinessError("quality_matrix must be a QualityRegressionMatrix")
    if not isinstance(security_audit, SecurityAuditReport):
        raise ReleaseReadinessError("security_audit must be a SecurityAuditReport")
    if backup_verification is not None and not isinstance(backup_verification, BackupVerificationResult):
        raise ReleaseReadinessError("backup_verification must be a BackupVerificationResult or None")
    if workload_report is not None and not isinstance(workload_report, WorkloadReport):
        raise ReleaseReadinessError("workload_report must be a WorkloadReport or None")

    owner = _coerce_owner(owner_decision)
    publish_ok = publish_guardrail_verified is True
    recon_d = reconciliation.to_dict()
    matrix_d = quality_matrix.to_dict()
    sec_d = security_audit.to_dict()
    bk_d = None if backup_verification is None else backup_verification.to_dict()
    wl_d = None if workload_report is None else workload_report.to_dict()
    owner_d = owner.to_dict()

    gates_intact = owner.human_gates_intact
    automated = _derive_automated_ready(matrix_d, sec_d, bk_d, wl_d, publish_ok)
    residual = _collect_residual_items(recon_d, matrix_d, sec_d, bk_d, wl_d, publish_ok, owner_d, gates_intact)
    residual.extend(_revision_blockers(owner_d, ci_passed_revision))
    universal = _derive_universal(recon_d, matrix_d, sec_d, owner_d, residual, automated, gates_intact)

    limitations = list(DEFAULT_KNOWN_LIMITATIONS)
    for lim in known_limitations:
        text = redact_secrets(str(lim))
        if text and text not in limitations:
            limitations.append(text)

    warnings: list[str] = []
    if automated and not universal:
        warnings.append(
            "Automated code readiness is green, but universal real-content qualification is not met; "
            "any partial result is scoped residual risk only."
        )
    if owner.decision == "SCOPED_RESIDUAL_RISK_ACCEPTED":
        warnings.append("Owner accepted scoped residual risk; this is not universal qualification.")

    packet = ReleaseReadinessPacket(
        schema_version=RELEASE_PACKET_SCHEMA_VERSION,
        reconciliation=reconciliation,
        quality_matrix=quality_matrix,
        security_audit=security_audit,
        backup_verification=backup_verification,
        workload_report=workload_report,
        ci_passed_revision=ci_passed_revision,
        publish_guardrail_verified=publish_ok,
        automated_code_ready=automated,
        universal_qualification_ready=universal,
        scoped_residual_risk_items=tuple(residual),
        known_limitations=tuple(limitations),
        owner_decision=owner,
        provenance_digest="",
        human_gates_intact=gates_intact,
        warnings=tuple(warnings),
    )
    digest_payload = packet.to_dict()
    digest_payload.pop("provenance_digest", None)
    return replace(packet, provenance_digest=_canonical_digest(digest_payload))


def validate_release_readiness_packet(
    packet: ReleaseReadinessPacket | Mapping[str, Any],
) -> list[str]:
    """Return problems with a packet (empty list = valid). Detects forged readiness claims and secret leaks."""
    data = packet.to_dict() if isinstance(packet, ReleaseReadinessPacket) else _as_dict(packet)
    problems: list[str] = []
    if data.get("schema_version") != RELEASE_PACKET_SCHEMA_VERSION:
        problems.append(f"schema_version must be {RELEASE_PACKET_SCHEMA_VERSION}")

    recon = _as_dict(data.get("reconciliation"))
    matrix = _as_dict(data.get("quality_matrix"))
    sec = _as_dict(data.get("security_audit"))
    bk_raw = data.get("backup_verification")
    bk = None if bk_raw is None else _as_dict(bk_raw)
    wl_raw = data.get("workload_report")
    wl = None if wl_raw is None else _as_dict(wl_raw)
    owner = _as_dict(data.get("owner_decision"))
    publish_ok = data.get("publish_guardrail_verified") is True
    gates_intact = data.get("human_gates_intact", True) is True and owner.get("human_gates_intact") is True

    for p in validate_reconciliation_report(recon):
        problems.append(f"reconciliation: {p}")

    decision = owner.get("decision")
    if decision not in OWNER_DECISIONS:
        problems.append(f"owner_decision.decision {decision!r} is not a recognised owner decision")

    expected_auto = _derive_automated_ready(matrix, sec, bk, wl, publish_ok)
    if data.get("automated_code_ready") is not expected_auto:
        problems.append(
            f"automated_code_ready is {data.get('automated_code_ready')!r} but evidence implies {expected_auto!r}"
        )
    residual = _collect_residual_items(recon, matrix, sec, bk, wl, publish_ok, owner, gates_intact)
    residual.extend(_revision_blockers(owner, data.get("ci_passed_revision")))
    expected_universal = _derive_universal(recon, matrix, sec, owner, residual, expected_auto, gates_intact)

    if data.get("universal_qualification_ready") is True:
        if not expected_universal:
            problems.append(
                "universal_qualification_ready is True but blockers, human gates or evidence do not allow it"
            )
        if residual:
            problems.append("universal_qualification_ready is True while scoped residual-risk items exist")
        if decision != "UNIVERSAL_RELEASE_APPROVED":
            problems.append(f"universal_qualification_ready is True while owner decision is {decision!r}")
        if dict(recon.get("summary") or {}).get("universal_qualification_met") is not True:
            problems.append(
                "universal_qualification_ready is True but all-exam reconciliation is not universally met"
            )
        if matrix.get("universal_qualification_ready") is not True:
            problems.append("universal_qualification_ready is True but the quality matrix is not universally ready")
    elif data.get("universal_qualification_ready") is not expected_universal:
        problems.append("universal_qualification_ready is False but all universal conditions are met")

    listed = [str(x) for x in (data.get("scoped_residual_risk_items") or [])]
    missing = [r for r in residual if r not in listed]
    if missing:
        problems.append(f"scoped_residual_risk_items omits {len(missing)} open blocker/human-gate item(s)")

    gates = data.get("human_gates")
    if not isinstance(gates, Mapping) or any(gates.get(g) != "human_controlled" for g in HUMAN_GATES):
        problems.append(
            "separate human-controlled gates (episode verification, sign-off, approval, upload) are not intact"
        )
    if not gates_intact:
        problems.append("human gates are marked as not intact")

    serialized = json.dumps(data, sort_keys=True, ensure_ascii=False)
    if contains_unredacted_secret(serialized):
        problems.append("packet contains an unredacted secret")

    digest_payload = dict(data)
    recorded = digest_payload.pop("provenance_digest", None)
    if recorded != _canonical_digest(digest_payload):
        problems.append("provenance_digest does not match canonical SHA-256 of the packet")
    return problems


def _yn(value: Any) -> str:
    return "YES" if value is True else "NO"


def render_release_handover_markdown(packet: ReleaseReadinessPacket) -> str:
    """Plain-English operator handover and release-review report (no terminal commands, no secrets)."""
    d = packet.to_dict()
    recon = _as_dict(d["reconciliation"])
    summary = _as_dict(recon.get("summary"))
    matrix = _as_dict(d["quality_matrix"])
    sec = _as_dict(d["security_audit"])
    bk = None if d["backup_verification"] is None else _as_dict(d["backup_verification"])
    wl = None if d["workload_report"] is None else _as_dict(d["workload_report"])
    owner = _as_dict(d["owner_decision"])

    lines: list[str] = [
        "# VLP 2.0 Phase F release handover and review summary",
        "",
        "This report separates what the automated checks proved from what still needs real content "
        "and a human decision.",
        "",
        "## Automated Readiness",
        "",
        f"- Automated code readiness: **{_yn(d['automated_code_ready'])}**",
        f"- Passing CI revision: {d.get('ci_passed_revision') or 'missing'}",
        f"- Owner-reviewed revision: {owner.get('reviewed_revision') or 'pending'}",
        f"- Quality suite mechanically ready: {_yn(matrix.get('automated_suite_ready'))}",
        f"- Q132/Q133 status: {matrix.get('q132_q133_status')}",
        f"- Legacy/editor regression status: {matrix.get('legacy_editor_regression_status')}",
        f"- Mock-publish guardrails verified: {_yn(d['publish_guardrail_verified'])}",
        "- Automated readiness proves pipeline mechanics only; it is not curriculum or real-content qualification.",
        "",
        "## Universal Real-Content Qualification",
        "",
        f"- Universal qualification ready: **{_yn(d['universal_qualification_ready'])}**",
        f"- All-exam reconciliation universally met: {_yn(summary.get('universal_qualification_met'))}",
        f"- Quality matrix universally ready: {_yn(matrix.get('universal_qualification_ready'))}",
        (
            f"- Exam scopes: {summary.get('total_units')} total, {summary.get('applicable_units')} applicable, "
            f"{summary.get('pass_count')} passed, {summary.get('blocked_count')} blocked, "
            f"{summary.get('fail_count')} failed, {summary.get('not_tested_count')} not tested, "
            f"{summary.get('evidenced_na_count')} evidenced not applicable."
        ),
        "- Scoped residual risk is never reported as universal qualification.",
        "",
        "## Scoped Residual-Risk Items",
        "",
    ]
    items = list(d["scoped_residual_risk_items"])
    lines += [f"- {i}" for i in items] if items else ["- None recorded."]
    lines += [
        "",
        "## Backup/Recovery & Security Checks",
        "",
        f"- Security boundary audit: {sec.get('status')} "
        f"({sec.get('checks_passed')} checks passed, {sec.get('checks_failed')} failed)",
    ]
    for raw in sec.get("findings") or []:
        f = dict(raw)
        if f.get("severity") in ("WARN", "FAIL"):
            lines.append(f"  - {f.get('severity')}: {f.get('category')} - {f.get('message')}")
    if bk is None:
        lines.append("- Backup verification: not run")
    else:
        mode = " (dry run)" if bk.get("dry_run") else ""
        lines.append(f"- Backup verification: {bk.get('status')}{mode}, {bk.get('verified_files')} file(s) verified")
    if wl is None:
        lines.append("- Workload measurement: not run")
    else:
        lines.append(
            f"- Workload measurement ({wl.get('workload_name')}): within budget {_yn(wl.get('within_budget'))}, "
            f"peak memory {wl.get('peak_rss_kb')} KiB"
        )
    lines += [
        "- Separate human-controlled gates (episode verification, sign-off, approval, upload) intact: "
        + _yn(d.get("human_gates_intact")),
        "",
        "## Known Limitations",
        "",
    ]
    lines += [f"- {x}" for x in d["known_limitations"]]
    lines += [
        "",
        "## Owner Release Decision",
        "",
        f"- Decision: **{owner.get('decision')}**",
        f"- Decided by: {owner.get('decided_by') or 'not yet recorded'}",
        f"- Decided at (UTC): {owner.get('decided_at_utc') or 'not yet recorded'}",
        f"- Scope note: {owner.get('scope_note') or 'none'}",
        "- Only the owner can record a release decision; nothing in this report approves a release.",
    ]
    if d.get("warnings"):
        lines += ["", "## Warnings", ""] + [f"- {w}" for w in d["warnings"]]
    lines += ["", f"Provenance digest: {d['provenance_digest']}", ""]
    return redact_secrets("\n".join(lines))


__all__ = [
    "DEFAULT_KNOWN_LIMITATIONS",
    "DEFAULT_OWNER_DECISION",
    "OWNER_DECISIONS",
    "RELEASE_PACKET_SCHEMA_VERSION",
    "OwnerReleaseDecision",
    "ReleaseReadinessError",
    "ReleaseReadinessPacket",
    "build_release_readiness_packet",
    "render_release_handover_markdown",
    "validate_release_readiness_packet",
]
