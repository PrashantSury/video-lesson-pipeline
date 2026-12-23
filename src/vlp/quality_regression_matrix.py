"""Sprint 18 (Phase F, Package F2 / R-11.4-6, 12.1-3): Unified quality & regression matrix.

Combines hard-gate evaluations (G1a, G1b, G2-G7), voiced A/B/C teacher comparisons,
Q132/Q133 status and legacy/editor regression status, and keeps two verdicts apart:

- **Automated readiness**: synthetic / automated checks are green. This proves
  mechanics only and never qualifies real content.
- **Universal real-content qualification**: true only when every required gate has
  real voiced render or human teacher evidence and is PASS (or evidenced N/A), every
  voiced A/B/C teacher comparison is PASS, Q132/Q133 and legacy/editor regression
  are PASS, and no human gate is pending. Scoped residual risk is never reported as
  universal qualification.

Pure stdlib plus existing VLP helpers.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

GATE_IDS: tuple[str, ...] = ("G1a", "G1b", "G2", "G3", "G4", "G5", "G6", "G7")
GATE_STATUSES: tuple[str, ...] = ("PASS", "FAIL", "BLOCKED", "NOT_TESTED", "EVIDENCED_NA")
COMPARISON_STATUSES: tuple[str, ...] = ("PASS", "FAIL", "BLOCKED", "NOT_TESTED")
EVIDENCE_KINDS: tuple[str, ...] = (
    "automated_synthetic", "real_voiced_render", "human_teacher_review", "missing",
)
REAL_EVIDENCE_KINDS: frozenset[str] = frozenset({"real_voiced_render", "human_teacher_review"})
VERSIONS: tuple[str, ...] = ("A", "B", "C")
MATRIX_SCHEMA_VERSION = 1

GATE_NAMES: dict[str, str] = {
    "G1a": "Script/scene semantic integrity",
    "G1b": "Actual audio integrity",
    "G2": "Answer and explanation correctness",
    "G3": "Readable rendering",
    "G4": "Rights/provenance",
    "G5": "Assessment order",
    "G6": "Safety and human gates",
    "G7": "Curriculum integrity",
}

_STATUS_ALIASES: dict[str, str] = {
    "pass": "PASS", "passed": "PASS", "ok": "PASS",
    "fail": "FAIL", "failed": "FAIL",
    "blocked": "BLOCKED",
    "not_tested": "NOT_TESTED", "not tested": "NOT_TESTED", "untested": "NOT_TESTED",
    "pending": "NOT_TESTED", "review_required": "NOT_TESTED", "review required": "NOT_TESTED",
    "": "NOT_TESTED",
    "evidenced_na": "EVIDENCED_NA", "evidenced n/a": "EVIDENCED_NA", "not_applicable": "EVIDENCED_NA",
    "n/a": "EVIDENCED_NA", "na": "EVIDENCED_NA",
}
_KIND_ALIASES: dict[str, str] = {
    "automated_synthetic": "automated_synthetic", "synthetic": "automated_synthetic",
    "automated": "automated_synthetic",
    "real_voiced_render": "real_voiced_render", "real_voiced": "real_voiced_render",
    "voiced": "real_voiced_render",
    "human_teacher_review": "human_teacher_review", "teacher": "human_teacher_review",
    "human": "human_teacher_review",
    "missing": "missing", "": "missing",
}


class QualityMatrixError(ValueError):
    """Raised for malformed quality-matrix inputs."""


def canonical_digest(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def normalize_status(value: Any, allowed: Sequence[str] = GATE_STATUSES) -> str:
    if value is None:
        return "NOT_TESTED"
    key = str(value).strip().lower().replace("-", "_")
    status = key.upper() if key.upper() in GATE_STATUSES else _STATUS_ALIASES.get(key)
    if status is None or status not in allowed:
        if status == "EVIDENCED_NA" and "EVIDENCED_NA" not in allowed:
            return "NOT_TESTED"
        raise QualityMatrixError(f"unknown status {value!r}; expected one of {tuple(allowed)}")
    return status


def normalize_evidence_kind(value: Any) -> str:
    key = str(value if value is not None else "missing").strip().lower().replace("-", "_")
    if key in _KIND_ALIASES:
        return _KIND_ALIASES[key]
    raise QualityMatrixError(f"unknown evidence_kind {value!r}; expected one of {EVIDENCE_KINDS}")


def _as_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    key = str(value).strip().lower()
    if key in {"true", "yes", "1"}:
        return True
    if key in {"false", "no", "0"}:
        return False
    return None


def _tuple_str(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,) if value else ()
    return tuple(str(v) for v in value)


@dataclass(frozen=True)
class GateEvaluation:
    gate_id: str
    subject: str
    medium: str
    status: str
    evidence_kind: str
    details: str
    defects: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.gate_id not in GATE_IDS:
            raise QualityMatrixError(f"unknown gate_id {self.gate_id!r}; expected one of {GATE_IDS}")
        object.__setattr__(self, "status", normalize_status(self.status))
        object.__setattr__(self, "evidence_kind", normalize_evidence_kind(self.evidence_kind))
        object.__setattr__(self, "defects", _tuple_str(self.defects))

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate_id": self.gate_id,
            "subject": self.subject,
            "medium": self.medium,
            "status": self.status,
            "evidence_kind": self.evidence_kind,
            "details": self.details,
            "defects": list(self.defects),
        }


@dataclass(frozen=True)
class ComparisonCell:
    case_id: str
    subject: str
    medium: str
    version_a_status: str
    version_b_status: str
    version_c_status: str
    teacher_preferred_version: str | None
    status: str
    blocker_reason: str | None
    real_voiced: bool | None = None

    def __post_init__(self) -> None:
        for name in ("version_a_status", "version_b_status", "version_c_status", "status"):
            object.__setattr__(self, name, normalize_status(getattr(self, name), COMPARISON_STATUSES))
        if self.teacher_preferred_version is not None:
            pref = str(self.teacher_preferred_version).strip().upper()
            object.__setattr__(self, "teacher_preferred_version", pref or None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "subject": self.subject,
            "medium": self.medium,
            "version_a_status": self.version_a_status,
            "version_b_status": self.version_b_status,
            "version_c_status": self.version_c_status,
            "teacher_preferred_version": self.teacher_preferred_version,
            "status": self.status,
            "blocker_reason": self.blocker_reason,
            "real_voiced": self.real_voiced,
        }


@dataclass(frozen=True)
class QualityRegressionMatrix:
    schema_version: int
    gate_evaluations: tuple[GateEvaluation, ...]
    comparisons: tuple[ComparisonCell, ...]
    q132_q133_status: str
    legacy_editor_regression_status: str
    automated_suite_ready: bool
    universal_qualification_ready: bool
    human_gates_pending: tuple[str, ...]
    provenance_digest: str
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "gate_evaluations": [g.to_dict() for g in self.gate_evaluations],
            "comparisons": [c.to_dict() for c in self.comparisons],
            "q132_q133_status": self.q132_q133_status,
            "legacy_editor_regression_status": self.legacy_editor_regression_status,
            "automated_suite_ready": self.automated_suite_ready,
            "universal_qualification_ready": self.universal_qualification_ready,
            "human_gates_pending": list(self.human_gates_pending),
            "provenance_digest": self.provenance_digest,
            "warnings": list(self.warnings),
        }


def _append(details: str, extra: str) -> str:
    return f"{details} {extra}".strip() if details else extra


def _evaluate_one(raw: Mapping[str, Any] | GateEvaluation) -> GateEvaluation:
    if isinstance(raw, GateEvaluation):
        data: dict[str, Any] = raw.to_dict()
        extra: Mapping[str, Any] = {}
    elif isinstance(raw, Mapping):
        data = dict(raw)
        extra = raw
    else:
        raise QualityMatrixError(f"unsupported gate input type {type(raw).__name__}")

    gate_id = str(data.get("gate_id") or data.get("gate") or "")
    status = normalize_status(data.get("status"))
    kind = normalize_evidence_kind(data.get("evidence_kind"))
    defects = list(_tuple_str(data.get("defects")))
    details = str(data.get("details") or "")

    # If a Sprint 16 voiced G1b report is attached, derive status/defects from it.
    report = extra.get("voiced_g1b_report")
    if report is not None:
        rdict = report.to_dict() if hasattr(report, "to_dict") else dict(report)
        rstatus = normalize_status(rdict.get("status"))
        if gate_id == "G1b":
            status = rstatus
            if rstatus == "PASS" and kind not in REAL_EVIDENCE_KINDS:
                kind = "real_voiced_render" if _as_bool(extra.get("has_real_voiced_audio")) is not False else kind
            for d in rdict.get("defects") or []:
                text = d.get("message") or d.get("code") if isinstance(d, Mapping) else str(d)
                if text and str(text) not in defects:
                    defects.append(str(text))

    ev = GateEvaluation(
        gate_id=gate_id,
        subject=str(data.get("subject") or ""),
        medium=str(data.get("medium") or ""),
        status=status,
        evidence_kind=kind,
        details=details,
        defects=tuple(defects),
    )

    def downgrade(new_status: str, why: str, defect: str | None = None) -> GateEvaluation:
        new_defects = ev.defects + ((defect,) if defect and defect not in ev.defects else ())
        return replace(ev, status=new_status, details=_append(ev.details, why), defects=new_defects)

    if ev.gate_id == "G1b":
        has_audio = _as_bool(extra.get("has_real_voiced_audio"))
        silent = _as_bool(extra.get("audio_silent")) is True
        ref2 = _as_bool(extra.get("ref2_defect")) is True
        if silent and ev.status != "FAIL":
            return downgrade("FAIL", "Silent audio can never pass voiced G1b.", "silent_audio")
        if ref2 and ev.status != "FAIL":
            return downgrade("FAIL", "Ref2 spoken-vs-displayed number defect.", "ref2_numeric_mismatch")
        if ev.status == "PASS":
            if has_audio is False or ev.evidence_kind in ("missing",):
                return downgrade("BLOCKED", "G1b has no real voiced audio evidence; script checks cannot pass audio.",
                                 "missing_real_voiced_audio")
            if ev.evidence_kind == "automated_synthetic" and has_audio is not True:
                return downgrade("BLOCKED", "Synthetic checks alone cannot establish G1b audio correctness.",
                                 "synthetic_only_g1b")
            if ev.defects:
                return downgrade("FAIL", "G1b reported defects.", None)

    if ev.gate_id in ("G3", "G4"):
        crop_verified = _as_bool(extra.get("s10_02_crop_verified"))
        crop_status = str(extra.get("crop_review_status") or "").strip().lower()
        uses_crop = _as_bool(extra.get("uses_textbook_crop"))
        unverified = crop_verified is False or crop_status in {
            "unverified", "pending", "rejected", "restricted", "missing", "ambiguous", "blocked",
        }
        if unverified and uses_crop is not False and ev.status == "PASS" and ev.evidence_kind != "automated_synthetic":
            return downgrade(
                "BLOCKED",
                "Assigned textbook crop is not S10-02 human-verified; real-content visual pass is not allowed.",
                "s10_02_crop_unverified",
            )
        if unverified and uses_crop is not False and ev.status == "PASS":
            return replace(ev, details=_append(
                ev.details, "Synthetic-only pass; assigned crop is not S10-02 verified, so not real-content evidence."))

    if ev.status == "PASS" and ev.evidence_kind == "missing":
        return downgrade("NOT_TESTED", "PASS claimed without any evidence.")
    if ev.status == "EVIDENCED_NA" and not ev.details.strip():
        return downgrade("BLOCKED", "Evidenced N/A requires a reason.")
    return ev


def evaluate_quality_gates(
    gate_inputs: Iterable[Mapping[str, Any] | GateEvaluation],
) -> tuple[GateEvaluation, ...]:
    """Normalize gate inputs and enforce strict no-false-pass rules."""
    return tuple(_evaluate_one(raw) for raw in gate_inputs)


def _coerce_comparison(raw: Mapping[str, Any] | ComparisonCell) -> ComparisonCell:
    if isinstance(raw, ComparisonCell):
        data = raw.to_dict()
    elif isinstance(raw, Mapping):
        data = dict(raw)
    else:
        raise QualityMatrixError(f"unsupported comparison type {type(raw).__name__}")
    cell = ComparisonCell(
        real_voiced=_as_bool(data.get("real_voiced")),
        case_id=str(data.get("case_id") or ""),
        subject=str(data.get("subject") or ""),
        medium=str(data.get("medium") or ""),
        version_a_status=normalize_status(data.get("version_a_status"), COMPARISON_STATUSES),
        version_b_status=normalize_status(data.get("version_b_status"), COMPARISON_STATUSES),
        version_c_status=normalize_status(data.get("version_c_status"), COMPARISON_STATUSES),
        teacher_preferred_version=data.get("teacher_preferred_version"),
        status=normalize_status(data.get("status"), COMPARISON_STATUSES),
        blocker_reason=None if data.get("blocker_reason") in (None, "") else str(data["blocker_reason"]),
    )
    versions = (cell.version_a_status, cell.version_b_status, cell.version_c_status)
    voiced = cell.real_voiced
    if cell.status == "PASS":
        if "FAIL" in versions:
            return replace(cell, status="FAIL", blocker_reason=cell.blocker_reason or "version_failed")
        if "BLOCKED" in versions or voiced is not True:
            return replace(cell, status="BLOCKED",
                           blocker_reason=cell.blocker_reason or "missing_real_voiced_baseline_or_version")
        if "NOT_TESTED" in versions:
            return replace(cell, status="NOT_TESTED", blocker_reason=cell.blocker_reason or "version_not_tested")
        if cell.teacher_preferred_version is None:
            return replace(cell, status="NOT_TESTED", blocker_reason=cell.blocker_reason or "teacher_review_missing")
        if cell.teacher_preferred_version not in VERSIONS:
            return replace(cell, status="NOT_TESTED", blocker_reason="unknown_teacher_preferred_version")
    return cell


def _digest_payload(m: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in m.items() if k not in ("provenance_digest", "warnings")}


def build_quality_regression_matrix(
    *,
    gate_evaluations: Iterable[Mapping[str, Any] | GateEvaluation],
    comparisons: Iterable[Mapping[str, Any] | ComparisonCell],
    q132_q133_status: str,
    legacy_editor_regression_status: str,
    human_gates_pending: Iterable[str] = (),
) -> QualityRegressionMatrix:
    gates = evaluate_quality_gates(gate_evaluations)
    cells = tuple(_coerce_comparison(c) for c in comparisons)
    q_status = normalize_status(q132_q133_status)
    legacy_status = normalize_status(legacy_editor_regression_status)
    pending = tuple(str(h) for h in human_gates_pending)
    warnings: list[str] = []

    contexts = {(g.subject, g.medium) for g in gates} | {(c.subject, c.medium) for c in cells}
    missing_comparisons = contexts - {(c.subject, c.medium) for c in cells}
    missing_gates: list[str] = []
    for subject, medium in sorted(contexts):
        present = {g.gate_id for g in gates if (g.subject, g.medium) == (subject, medium)}
        for gid in GATE_IDS:
            if gid not in present:
                missing_gates.append(f"{subject or 'unspecified'}:{gid}")
    if not gates:
        missing_gates = [f"*:{gid}" for gid in GATE_IDS]
    if missing_gates:
        warnings.append("Required gate evaluations missing (treated as NOT_TESTED): " + ", ".join(missing_gates))
    if not cells:
        warnings.append("No voiced A/B/C teacher comparisons supplied (treated as NOT_TESTED).")

    automated_bad = any(g.status not in ("PASS", "EVIDENCED_NA") for g in gates)
    automated_suite_ready = (
        bool(gates)
        and not automated_bad
        and not missing_gates
        and q_status == "PASS"
        and legacy_status == "PASS"
        and not any(c.status in ("FAIL",) for c in cells)
    )

    universal = True
    reasons: list[str] = []
    if missing_gates or not gates:
        universal = False
        reasons.append("required gates missing")
    for g in gates:
        if g.status in ("FAIL", "BLOCKED", "NOT_TESTED"):
            universal = False
            reasons.append(f"{g.subject}:{g.gate_id} {g.status}")
        elif g.status in ("PASS", "EVIDENCED_NA") and g.evidence_kind not in REAL_EVIDENCE_KINDS:
            universal = False
            reasons.append(f"{g.subject}:{g.gate_id} {g.status} on {g.evidence_kind} evidence only")
    if missing_comparisons:
        reasons.append(f"missing voiced comparisons for {sorted(missing_comparisons)}")
        universal = False
    if not cells:
        universal = False
    for c in cells:
        if c.status != "PASS":
            universal = False
            reasons.append(f"comparison {c.case_id} {c.status}")
    for label, st in (("Q132/Q133", q_status), ("legacy/editor regression", legacy_status)):
        if st != "PASS":
            universal = False
            reasons.append(f"{label} {st}")
    if pending:
        universal = False
        reasons.append("human gates pending: " + ", ".join(pending))
    if not universal:
        warnings.append(
            "Universal real-content qualification is not ready ("
            + "; ".join(dict.fromkeys(reasons))
            + "). Automated readiness, if green, is mechanics evidence only."
        )
    synthetic_pass = [g for g in gates if g.status == "PASS" and g.evidence_kind == "automated_synthetic"]
    if synthetic_pass:
        warnings.append(
            f"{len(synthetic_pass)} gate PASS result(s) rely on automated synthetic evidence; "
            "synthetic fixtures prove mechanics only, never curriculum or real-content verification."
        )

    matrix = QualityRegressionMatrix(
        schema_version=MATRIX_SCHEMA_VERSION,
        gate_evaluations=gates,
        comparisons=cells,
        q132_q133_status=q_status,
        legacy_editor_regression_status=legacy_status,
        automated_suite_ready=automated_suite_ready,
        universal_qualification_ready=universal,
        human_gates_pending=pending,
        provenance_digest="",
        warnings=tuple(warnings),
    )
    digest = canonical_digest(_digest_payload(matrix.to_dict()))
    return replace(matrix, provenance_digest=digest)


def _yn(value: bool) -> str:
    return "YES" if value else "NO"


def render_matrix_markdown(matrix: QualityRegressionMatrix) -> str:
    """Plain-English Markdown summary separating automated readiness from universal qualification."""
    lines = [
        "# Sprint 18 quality and regression matrix",
        "",
        "## Automated readiness (mechanics only)",
        "",
        f"- Automated suite ready: **{_yn(matrix.automated_suite_ready)}**",
        f"- Q132/Q133 status: {matrix.q132_q133_status}",
        f"- Legacy/editor regression status: {matrix.legacy_editor_regression_status}",
        "",
        "## Universal real-content qualification",
        "",
        f"- Universal qualification ready: **{_yn(matrix.universal_qualification_ready)}**",
        "- Human gates pending: " + (", ".join(matrix.human_gates_pending) if matrix.human_gates_pending else "none recorded"),
        "- Scoped residual risk is never reported as universal qualification.",
        "",
        "## Hard gates",
        "",
        "| Subject | Medium | Gate | Status | Evidence | Details |",
        "|---|---|---|---|---|---|",
    ]
    for g in matrix.gate_evaluations:
        detail = g.details.replace("|", "/")
        if g.defects:
            detail = (detail + " Defects: " + "; ".join(g.defects)).strip()
        lines.append(f"| {g.subject} | {g.medium} | {g.gate_id} | {g.status} | {g.evidence_kind} | {detail} |")
    lines += [
        "",
        "## Voiced A/B/C teacher comparisons",
        "",
        "| Case | Subject | Medium | A | B | C | Teacher preferred | Status | Blocker |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for c in matrix.comparisons:
        lines.append(
            f"| {c.case_id} | {c.subject} | {c.medium} | {c.version_a_status} | {c.version_b_status} | "
            f"{c.version_c_status} | {c.teacher_preferred_version or '-'} | {c.status} | {c.blocker_reason or '-'} |"
        )
    if matrix.warnings:
        lines += ["", "## Warnings", ""]
        lines += [f"- {w}" for w in matrix.warnings]
    lines += ["", f"Provenance digest: `{matrix.provenance_digest}`", ""]
    return "\n".join(lines)
