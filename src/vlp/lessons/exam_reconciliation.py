"""Sprint 18 (Phase F, Package F1 / R-11.1-3): All-exam reconciliation engine.

Reconciles every configured exam / level / paper / subject / assessment / objective
scope unit against its verified source, source mode and rights evidence, with honest
denominators:

- Evidence statuses: PASS, FAIL, BLOCKED, NOT_TESTED, EVIDENCED_NA.
- `applicable_units = total_units - evidenced_na_count`; EVIDENCED_NA units never
  inflate (or enter) the denominator.
- Legitimate textbookless IQ (`source_mode == "syllabus_only"` and
  `textbook_required is False`) is never failed or blocked for a missing textbook:
  the textbook requirement is EVIDENCED_NA when a verified syllabus / rule bank
  exists, and the unit is BLOCKED only if that syllabus / rule bank is missing too.
- Restricted / unknown rights or a missing verified source on a textbook-required
  unit -> BLOCKED (never PASS).

Pure stdlib plus existing VLP helpers. No approvals, sign-off or upload decisions are
made here; human gates stay human.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

EVIDENCE_STATUSES: tuple[str, ...] = ("PASS", "FAIL", "BLOCKED", "NOT_TESTED", "EVIDENCED_NA")
RECONCILIATION_SOURCE_MODES: tuple[str, ...] = ("textbook_backed", "syllabus_only", "mixed")
RIGHTS_STATUSES: tuple[str, ...] = ("permitted", "restricted", "unknown", "not_applicable")
RECONCILIATION_SCHEMA_VERSION = 1

DENOMINATOR_NOTE = (
    "Pass rate is calculated only over applicable units (total units minus evidenced N/A). "
    "Evidenced N/A units are reported separately and never inflate the denominator."
)
HUMAN_GATE_NOTE = (
    "Reconciliation is evidence tracking only; approval, sign-off, upload and owner release "
    "decisions remain human-controlled."
)

_STATUS_ALIASES: dict[str, str] = {
    "pass": "PASS", "passed": "PASS", "ok": "PASS", "ready": "PASS",
    "fail": "FAIL", "failed": "FAIL",
    "blocked": "BLOCKED",
    "not_tested": "NOT_TESTED", "not tested": "NOT_TESTED", "untested": "NOT_TESTED",
    "pending": "NOT_TESTED", "": "NOT_TESTED",
    "evidenced_na": "EVIDENCED_NA", "evidenced n/a": "EVIDENCED_NA", "evidenced na": "EVIDENCED_NA",
    "not_applicable": "EVIDENCED_NA", "n/a": "EVIDENCED_NA", "na": "EVIDENCED_NA",
}

_MODE_ALIASES: dict[str, str] = {
    "textbook_backed": "textbook_backed", "textbook": "textbook_backed",
    "syllabus_only": "syllabus_only", "syllabus": "syllabus_only",
    "textbookless_iq": "syllabus_only", "textbookless": "syllabus_only",
    "mixed": "mixed", "combined": "mixed",
}

_RIGHTS_ALIASES: dict[str, str] = {
    "permitted": "permitted", "allowed": "permitted", "approved": "permitted",
    "restricted": "restricted", "denied": "restricted", "prohibited": "restricted",
    "unknown": "unknown", "": "unknown",
    "not_applicable": "not_applicable", "n/a": "not_applicable", "na": "not_applicable",
}

# Blocker reasons that describe only a missing textbook; legitimate textbookless IQ is
# never failed/blocked for these.
_TEXTBOOK_ONLY_REASONS: frozenset[str] = frozenset({
    "missing_textbook", "missing_required_textbook", "textbook_missing", "no_textbook",
    "missing_textbook_pdf", "textbook_pdf_missing",
})

BLOCK_RESTRICTED_RIGHTS = "restricted_rights"
BLOCK_UNKNOWN_RIGHTS = "unknown_rights"
BLOCK_MISSING_SOURCE = "missing_verified_source"
BLOCK_MISSING_SYLLABUS = "missing_verified_syllabus_or_rule_bank"
BLOCK_NOT_APPLICABLE_WITHOUT_EVIDENCE = "not_applicable_without_evidence"
BLOCK_TEXTBOOK_REQUIRED_UNDER_SYLLABUS = "textbook_required_in_syllabus_only_mode"


class ReconciliationError(ValueError):
    """Raised for malformed reconciliation inputs."""


def canonical_digest(value: Any) -> str:
    """SHA-256 over canonical JSON (sorted keys, UTF-8, unescaped Unicode)."""
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def normalize_evidence_status(value: Any) -> str:
    if value is None:
        return "NOT_TESTED"
    key = str(value).strip().lower().replace("-", "_")
    if key.upper() in EVIDENCE_STATUSES:
        return key.upper()
    if key in _STATUS_ALIASES:
        return _STATUS_ALIASES[key]
    raise ReconciliationError(f"unknown evidence status {value!r}; expected one of {EVIDENCE_STATUSES}")


def normalize_source_mode(value: Any) -> str:
    key = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if key in _MODE_ALIASES:
        return _MODE_ALIASES[key]
    raise ReconciliationError(
        f"unknown source_mode {value!r}; expected one of {RECONCILIATION_SOURCE_MODES}"
    )


def normalize_rights_status(value: Any) -> str:
    key = str(value if value is not None else "unknown").strip().lower().replace("-", "_")
    if key in _RIGHTS_ALIASES:
        return _RIGHTS_ALIASES[key]
    raise ReconciliationError(f"unknown rights_status {value!r}; expected one of {RIGHTS_STATUSES}")


def _as_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    key = str(value).strip().lower()
    if key in {"true", "yes", "1", "y"}:
        return True
    if key in {"false", "no", "0", "n"}:
        return False
    raise ReconciliationError(f"expected boolean, got {value!r}")


def _tuple_str(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,) if value else ()
    return tuple(str(v) for v in value)


def _paper_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return "/".join(str(v) for v in value)
    return str(value)


@dataclass(frozen=True)
class ExamScopeUnit:
    """One configured exam/level/paper/subject/assessment scope unit with its evidence."""

    scope_id: str
    exam_id: str
    level: str
    paper: str
    subject: str
    medium: str
    source_mode: str
    rights_status: str
    assessment_kind: str
    objective_ids: tuple[str, ...]
    textbook_required: bool
    has_verified_source: bool
    evidence_status: str
    blocker_reason: str | None = None
    notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not str(self.scope_id).strip():
            raise ReconciliationError("ExamScopeUnit.scope_id must be non-empty")
        object.__setattr__(self, "scope_id", str(self.scope_id))
        object.__setattr__(self, "paper", _paper_str(self.paper))
        object.__setattr__(self, "source_mode", normalize_source_mode(self.source_mode))
        object.__setattr__(self, "rights_status", normalize_rights_status(self.rights_status))
        object.__setattr__(self, "evidence_status", normalize_evidence_status(self.evidence_status))
        object.__setattr__(self, "objective_ids", _tuple_str(self.objective_ids))
        object.__setattr__(self, "notes", _tuple_str(self.notes))
        object.__setattr__(self, "textbook_required", _as_bool(self.textbook_required, True))
        object.__setattr__(self, "has_verified_source", _as_bool(self.has_verified_source, False))
        if self.blocker_reason is not None:
            object.__setattr__(self, "blocker_reason", str(self.blocker_reason))

    @property
    def is_textbookless_iq(self) -> bool:
        return self.source_mode == "syllabus_only" and not self.textbook_required

    def to_dict(self) -> dict[str, Any]:
        return {
            "scope_id": self.scope_id,
            "exam_id": self.exam_id,
            "level": self.level,
            "paper": self.paper,
            "subject": self.subject,
            "medium": self.medium,
            "source_mode": self.source_mode,
            "rights_status": self.rights_status,
            "assessment_kind": self.assessment_kind,
            "objective_ids": list(self.objective_ids),
            "textbook_required": self.textbook_required,
            "has_verified_source": self.has_verified_source,
            "evidence_status": self.evidence_status,
            "blocker_reason": self.blocker_reason,
            "notes": list(self.notes),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ExamScopeUnit:
        mode_raw = data.get("source_mode", "textbook_backed")
        mode = normalize_source_mode(mode_raw)
        raw_mode_key = str(mode_raw or "").strip().lower()
        default_tb = not (mode == "syllabus_only" or raw_mode_key in {"not_applicable"})
        scope_id = data.get("scope_id") or data.get("id")
        if scope_id is None:
            raise ReconciliationError("scope unit requires scope_id")
        status = data["evidence_status"] if "evidence_status" in data else data.get("status")
        return cls(
            scope_id=str(scope_id),
            exam_id=str(data.get("exam_id") or data.get("exam") or ""),
            level=str(data.get("level") or data.get("class_level") or ""),
            paper=_paper_str(data.get("paper") if data.get("paper") is not None else data.get("paper_path")),
            subject=str(data.get("subject") or ""),
            medium=str(data.get("medium") or ""),
            source_mode=mode,
            rights_status=normalize_rights_status(data.get("rights_status", "unknown")),
            assessment_kind=str(data.get("assessment_kind") or ""),
            objective_ids=_tuple_str(data.get("objective_ids")),
            textbook_required=_as_bool(data.get("textbook_required"), default_tb),
            has_verified_source=_as_bool(data.get("has_verified_source"), False),
            evidence_status=normalize_evidence_status(status),
            blocker_reason=None if data.get("blocker_reason") in (None, "") else str(data["blocker_reason"]),
            notes=_tuple_str(data.get("notes")),
        )


@dataclass(frozen=True)
class ReconciliationSummary:
    total_units: int
    applicable_units: int
    pass_count: int
    fail_count: int
    blocked_count: int
    not_tested_count: int
    evidenced_na_count: int
    pass_rate_applicable: float
    universal_qualification_met: bool
    scoped_residual_risk: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_units": self.total_units,
            "applicable_units": self.applicable_units,
            "pass_count": self.pass_count,
            "fail_count": self.fail_count,
            "blocked_count": self.blocked_count,
            "not_tested_count": self.not_tested_count,
            "evidenced_na_count": self.evidenced_na_count,
            "pass_rate_applicable": self.pass_rate_applicable,
            "universal_qualification_met": self.universal_qualification_met,
            "scoped_residual_risk": self.scoped_residual_risk,
            "denominator_note": DENOMINATOR_NOTE,
        }


@dataclass(frozen=True)
class ExamReconciliationReport:
    schema_version: int
    expected_scope_ids: tuple[str, ...]
    entries: tuple[ExamScopeUnit, ...]
    summary: ReconciliationSummary
    by_exam: dict[str, dict[str, int]]
    by_subject: dict[str, dict[str, int]]
    blockers: tuple[dict[str, str], ...]
    provenance_digest: str
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "expected_scope_ids": list(self.expected_scope_ids),
            "entries": [e.to_dict() for e in self.entries],
            "summary": self.summary.to_dict(),
            "by_exam": {k: dict(v) for k, v in self.by_exam.items()},
            "by_subject": {k: dict(v) for k, v in self.by_subject.items()},
            "blockers": [dict(b) for b in self.blockers],
            "provenance_digest": self.provenance_digest,
            "warnings": list(self.warnings),
            "human_gate_note": HUMAN_GATE_NOTE,
        }


def _coerce_unit(unit: ExamScopeUnit | Mapping[str, Any]) -> ExamScopeUnit:
    if isinstance(unit, ExamScopeUnit):
        return unit
    if isinstance(unit, Mapping):
        return ExamScopeUnit.from_dict(unit)
    raise ReconciliationError(f"unsupported scope unit type {type(unit).__name__}")


def _reason_is_textbook_only(reason: str | None) -> bool:
    if not reason:
        return False
    key = reason.strip().lower().replace("-", "_").replace(" ", "_")
    return key in _TEXTBOOK_ONLY_REASONS


def _evaluate_unit(unit: ExamScopeUnit) -> ExamScopeUnit:
    """Apply the no-false-pass and textbookless-IQ rules to one unit."""
    notes = list(unit.notes)
    status = unit.evidence_status
    reason = unit.blocker_reason

    def blocked(code: str, note: str) -> ExamScopeUnit:
        if note not in notes:
            notes.append(note)
        return replace(unit, evidence_status="BLOCKED", blocker_reason=code, notes=tuple(notes))

    if unit.is_textbookless_iq:
        if unit.rights_status == "restricted":
            return blocked(BLOCK_RESTRICTED_RIGHTS, "Syllabus / rule-bank rights are restricted.")
        if not unit.has_verified_source:
            return blocked(
                BLOCK_MISSING_SYLLABUS,
                "Textbookless IQ needs a verified syllabus / rule bank; it is missing, so the unit is blocked.",
            )
        # Verified syllabus / rule bank exists: a missing textbook is evidenced N/A, never a failure.
        na_note = "Textbook requirement is evidenced N/A: legitimate textbookless IQ with verified syllabus / rule bank."
        if status in ("FAIL", "BLOCKED") and _reason_is_textbook_only(reason):
            status = "PASS"
            reason = None
            notes.append("Cleared a missing-textbook failure: missing textbook does not fail textbookless IQ.")
        if na_note not in notes:
            notes.append(na_note)
        if status == "BLOCKED":
            return replace(unit, evidence_status="BLOCKED", blocker_reason=reason or "blocked", notes=tuple(notes))
        if status == "FAIL":
            return replace(unit, evidence_status="FAIL", blocker_reason=reason, notes=tuple(notes))
        if unit.rights_status == "unknown" and status == "PASS":
            return blocked(BLOCK_UNKNOWN_RIGHTS, "Syllabus / rule-bank rights are unknown; cannot pass.")
        return replace(unit, evidence_status=status, blocker_reason=None if status != "FAIL" else reason,
                       notes=tuple(notes))

    if unit.source_mode == "syllabus_only" and unit.textbook_required:
        return blocked(
            BLOCK_TEXTBOOK_REQUIRED_UNDER_SYLLABUS,
            "Syllabus-only mode but a textbook is marked required; resolve the source mode before passing.",
        )

    if status == "EVIDENCED_NA":
        if not unit.notes and not unit.blocker_reason:
            return blocked(
                BLOCK_NOT_APPLICABLE_WITHOUT_EVIDENCE,
                "Evidenced N/A claimed without a reason or evidence note.",
            )
        return unit

    if unit.textbook_required:
        if unit.rights_status == "restricted":
            return blocked(BLOCK_RESTRICTED_RIGHTS, "Source rights are restricted; cannot pass.")
        if unit.rights_status == "unknown":
            return blocked(BLOCK_UNKNOWN_RIGHTS, "Source rights are unknown; cannot pass.")
        if not unit.has_verified_source:
            return blocked(BLOCK_MISSING_SOURCE, "Required verified textbook/source is missing; cannot pass.")
    else:
        if unit.rights_status == "restricted":
            return blocked(BLOCK_RESTRICTED_RIGHTS, "Source rights are restricted; cannot pass.")
        if not unit.has_verified_source:
            return blocked(BLOCK_MISSING_SOURCE, "Required verified source is missing; cannot pass.")

    if status == "BLOCKED":
        return replace(unit, blocker_reason=reason or "blocked")
    return unit


def summarize_reconciliation(
    entries: Iterable[ExamScopeUnit | Mapping[str, Any]], *, expected_scope_ids: Iterable[str] = (),
) -> ReconciliationSummary:
    """Count statuses with an honest denominator that excludes EVIDENCED_NA units."""
    counts = dict.fromkeys(EVIDENCE_STATUSES, 0)
    total = 0
    seen: set[str] = set()
    for raw in entries:
        unit = _coerce_unit(raw)
        if unit.scope_id in seen:
            raise ReconciliationError(f"Duplicate scope_id {unit.scope_id!r}")
        seen.add(unit.scope_id)
        counts[unit.evidence_status] += 1
        total += 1
    applicable = total - counts["EVIDENCED_NA"]
    rate = (counts["PASS"] / applicable) if applicable > 0 else 0.0
    universal = (
        applicable > 0 and seen == set(expected_scope_ids)
        and counts["FAIL"] == 0
        and counts["BLOCKED"] == 0
        and counts["NOT_TESTED"] == 0
    )
    residual = (not universal) and (counts["PASS"] > 0 or applicable == 0)
    return ReconciliationSummary(
        total_units=total,
        applicable_units=applicable,
        pass_count=counts["PASS"],
        fail_count=counts["FAIL"],
        blocked_count=counts["BLOCKED"],
        not_tested_count=counts["NOT_TESTED"],
        evidenced_na_count=counts["EVIDENCED_NA"],
        pass_rate_applicable=round(rate, 6),
        universal_qualification_met=universal,
        scoped_residual_risk=residual,
    )


def _breakdown(entries: Iterable[ExamScopeUnit], key: str) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for unit in entries:
        name = str(getattr(unit, key) or "unspecified")
        bucket = out.setdefault(name, {**dict.fromkeys(EVIDENCE_STATUSES, 0), "total": 0, "applicable": 0})
        bucket[unit.evidence_status] += 1
        bucket["total"] += 1
        if unit.evidence_status != "EVIDENCED_NA":
            bucket["applicable"] += 1
    return {k: out[k] for k in sorted(out)}


def _report_digest_payload(
    entries: Iterable[ExamScopeUnit], summary: ReconciliationSummary, expected_ids: tuple[str, ...],
) -> dict[str, Any]:
    return {
        "schema_version": RECONCILIATION_SCHEMA_VERSION,
        "expected_scope_ids": list(expected_ids),
        "entries": [e.to_dict() for e in entries],
        "summary": {k: v for k, v in summary.to_dict().items() if k != "denominator_note"},
    }


def reconcile_exam_matrix(
    units: Iterable[ExamScopeUnit | Mapping[str, Any]], *, expected_scope_ids: Iterable[str] = (),
) -> ExamReconciliationReport:
    """Reconcile configured scope units into an honest all-exam evidence report."""
    evaluated: list[ExamScopeUnit] = []
    warnings: list[str] = []
    seen: set[str] = set()
    for raw in units:
        unit = _coerce_unit(raw)
        if unit.scope_id in seen:
            raise ReconciliationError(f"Duplicate scope_id {unit.scope_id!r}")
        seen.add(unit.scope_id)
        evaluated.append(_evaluate_unit(unit))
    expected_ids = tuple(sorted(expected_scope_ids))
    if len(set(expected_ids)) != len(expected_ids) or any(not i.strip() for i in expected_ids):
        raise ReconciliationError("Configured scope IDs must be unique and nonempty")
    if not expected_ids:
        warnings.append("Configured scope inventory missing; only supplied rows were assessed.")
    elif seen != set(expected_ids):
        warnings.append(f"Missing scopes: {sorted(set(expected_ids) - seen)}. Unexpected: {sorted(seen - set(expected_ids))}.")
    summary = summarize_reconciliation(evaluated, expected_scope_ids=expected_ids)
    blockers = tuple(
        {
            "scope_id": u.scope_id,
            "exam_id": u.exam_id,
            "subject": u.subject,
            "status": u.evidence_status,
            "reason": u.blocker_reason or ("failed" if u.evidence_status == "FAIL" else "not_tested"),
        }
        for u in evaluated
        if u.evidence_status in ("BLOCKED", "FAIL", "NOT_TESTED")
    )
    if summary.evidenced_na_count:
        warnings.append(
            f"{summary.evidenced_na_count} evidenced N/A unit(s) excluded from the applicable denominator."
        )
    if not summary.universal_qualification_met:
        warnings.append(
            "Universal all-exam qualification is not met; any partial result is scoped residual risk only."
        )
    digest = canonical_digest(_report_digest_payload(evaluated, summary, expected_ids))
    return ExamReconciliationReport(
        schema_version=RECONCILIATION_SCHEMA_VERSION,
        expected_scope_ids=expected_ids,
        entries=tuple(evaluated),
        summary=summary,
        by_exam=_breakdown(evaluated, "exam_id"),
        by_subject=_breakdown(evaluated, "subject"),
        blockers=blockers,
        provenance_digest=digest,
        warnings=tuple(warnings),
    )


def _summary_from_mapping(data: Mapping[str, Any]) -> dict[str, Any]:
    return dict(data)


def validate_reconciliation_report(
    report: ExamReconciliationReport | Mapping[str, Any],
) -> list[str]:
    """Return a list of problems (empty list = valid)."""
    data = report.to_dict() if isinstance(report, ExamReconciliationReport) else dict(report)
    problems: list[str] = []
    entries_raw = data.get("entries")
    if not isinstance(entries_raw, list):
        return ["report.entries must be a list"]
    entries: list[ExamScopeUnit] = []
    for i, e in enumerate(entries_raw):
        try:
            entries.append(_coerce_unit(e))
        except (ReconciliationError, KeyError, TypeError) as exc:
            problems.append(f"entries[{i}]: {exc}")
    summary = _summary_from_mapping(data.get("summary") or {})
    expected_ids = tuple(data.get("expected_scope_ids") or ())
    if len(set(expected_ids)) != len(expected_ids):
        problems.append("Duplicate configured scope IDs")
    try:
        expected = summarize_reconciliation(entries, expected_scope_ids=expected_ids)
    except ReconciliationError as exc:
        return [str(exc)]
    for field in (
        "total_units", "applicable_units", "pass_count", "fail_count", "blocked_count",
        "not_tested_count", "evidenced_na_count", "universal_qualification_met",
    ):
        if field in summary and summary[field] != getattr(expected, field):
            problems.append(
                f"summary.{field} is {summary[field]!r} but entries imply {getattr(expected, field)!r}"
            )
    if (
        "applicable_units" in summary
        and "total_units" in summary
        and "evidenced_na_count" in summary
        and summary["applicable_units"] != summary["total_units"] - summary["evidenced_na_count"]
    ):
        problems.append("denominator dishonest: applicable_units must equal total_units - evidenced_na_count")
    if "pass_rate_applicable" in summary and abs(
        float(summary["pass_rate_applicable"]) - expected.pass_rate_applicable
    ) > 1e-6:
        problems.append("summary.pass_rate_applicable does not match pass_count / applicable_units")
    if summary.get("universal_qualification_met") and not expected.universal_qualification_met:
        problems.append("universal_qualification_met is True but applicable units are not all PASS")
    for u in entries:
        if u.evidence_status != "PASS":
            continue
        if u.is_textbookless_iq:
            if not u.has_verified_source:
                problems.append(f"{u.scope_id}: PASS textbookless IQ without verified syllabus / rule bank")
            if u.rights_status == "restricted":
                problems.append(f"{u.scope_id}: PASS with restricted rights")
            continue
        if u.textbook_required and u.rights_status in ("restricted", "unknown"):
            problems.append(f"{u.scope_id}: PASS with {u.rights_status} rights on a textbook-required unit")
        if u.rights_status == "restricted":
            problems.append(f"{u.scope_id}: PASS with restricted rights")
        if not u.has_verified_source:
            problems.append(f"{u.scope_id}: PASS without a verified required source")
    digest = data.get("provenance_digest")
    recomputed = canonical_digest(_report_digest_payload(entries, expected, expected_ids))
    if digest != recomputed:
        problems.append("provenance_digest does not match canonical SHA-256 of entries and summary")
    return problems
