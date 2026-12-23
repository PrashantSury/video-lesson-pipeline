"""Sprint 14 (Phase B, package B1): per-objective source-mode resolution with typed provenance.

VLP 2.0 decides, for every syllabus objective, *where its teaching content may come from*
(Q133 source modes). This module is deterministic and local-only: it never fetches, generates
or invents source material. It only classifies the evidence the caller supplies.

Resolved modes (``SourceResolution.source_mode``):

- ``textbook``:        textbook-driven (Q133 Mode A). A matching, permitted textbook is present.
- ``syllabus``:        syllabus-driven (Q133 Mode B) for a non-IQ subject, backed by an approved bank.
- ``combined``:        syllabus plus textbook/other permitted material (Q133 Mode C).
- ``textbookless_iq``: IQ/reasoning objective taught from a verified IQ syllabus plus an approved
                       concept/rule bank, with no textbook (legitimate textbook N/A).
- ``not_applicable``:  the objective does not apply to this exam/paper/subject.
- ``blocked``:         required evidence is missing, conflicting or mismatched. ``block_reasons``
                       says exactly what is wrong and ``action`` says what the owner must supply.

A missing *required* textbook is always ``blocked``; it is never silently replaced by generated
content and never reported as "textbook not applicable".
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

SOURCE_MODES: tuple[str, ...] = ("textbook", "syllabus", "combined", "textbookless_iq", "not_applicable", "blocked")
RESOLVED_MODES: frozenset[str] = frozenset({"textbook", "syllabus", "combined", "textbookless_iq"})
DEPTH_PROFILES: tuple[str, ...] = ("quick", "standard", "deep")

BLOCK_UNSUPPORTED_EXAM = "unsupported_exam"
BLOCK_UNSUPPORTED_SUBJECT = "unsupported_subject"
BLOCK_MISSING_SYLLABUS = "missing_syllabus"
BLOCK_SYLLABUS_UNVERIFIED = "syllabus_unverified"
BLOCK_MISSING_TEXTBOOK = "missing_required_textbook"
BLOCK_TEXTBOOK_UNVERIFIED = "textbook_unverified"
BLOCK_MISSING_BANK = "missing_concept_bank"
BLOCK_BANK_UNAPPROVED = "bank_unapproved"
BLOCK_BANK_STALE = "stale_bank"
BLOCK_EDITION_MISMATCH = "edition_mismatch"
BLOCK_SOURCE_CONFLICT = "source_conflict"
BLOCK_AMBIGUOUS_ALIAS = "ambiguous_alias"
BLOCK_UNKNOWN_MODE = "unknown_requested_mode"
BLOCK_MODE_INELIGIBLE = "requested_mode_ineligible"
BLOCK_UNSUPPORTED_STRATEGY = "unsupported_strategy"
BLOCK_RIGHTS = "source_permission_blocked"
BLOCK_INVALID_OBJECTIVE = "invalid_objective"

_ACTIONS: dict[str, str] = {
    BLOCK_UNSUPPORTED_EXAM: "Register the exam/level in the exam registry or correct the objective's exam_id.",
    BLOCK_UNSUPPORTED_SUBJECT: "Map the subject (or add its alias) for this exam/paper, or mark the objective not applicable.",
    BLOCK_MISSING_SYLLABUS: "Supply the verified official syllabus for this exam/level/medium/paper/objective.",
    BLOCK_SYLLABUS_UNVERIFIED: "Verify the syllabus edition/authority before generating content.",
    BLOCK_MISSING_TEXTBOOK: "Supply the required textbook (matching edition), or get owner approval for a syllabus-driven mode.",
    BLOCK_TEXTBOOK_UNVERIFIED: "Verify the textbook edition and permitted use.",
    BLOCK_MISSING_BANK: "Supply an approved, versioned concept/rule bank for this objective.",
    BLOCK_BANK_UNAPPROVED: "Have the concept/rule bank reviewed and approved by the owner.",
    BLOCK_BANK_STALE: "Refresh the bank against the current syllabus digest and re-approve it.",
    BLOCK_EDITION_MISMATCH: "Use sources from the objective's edition, or correct the recorded edition.",
    BLOCK_SOURCE_CONFLICT: "Resolve the conflicting source statements; do not pick one automatically.",
    BLOCK_AMBIGUOUS_ALIAS: "Disambiguate the alias so it maps to exactly one canonical name.",
    BLOCK_UNKNOWN_MODE: "Use one of: " + ", ".join(SOURCE_MODES) + ".",
    BLOCK_MODE_INELIGIBLE: "Choose a mode supported by the verified evidence for this objective.",
    BLOCK_UNSUPPORTED_STRATEGY: "Implement/approve a subject strategy for this objective; no generic fallback is qualified.",
    BLOCK_RIGHTS: "Obtain permission for the source or use a permitted source.",
    BLOCK_INVALID_OBJECTIVE: "Fix the objective record (objective_id, exam_id and subject are required).",
}

_REQUESTED_ALIASES: dict[str, str] = {
    "textbook": "textbook", "textbook_based": "textbook", "mode_a": "textbook",
    "syllabus": "syllabus", "syllabus_based": "syllabus", "mode_b": "syllabus",
    "combined": "combined", "combined_sources": "combined", "mode_c": "combined",
    "textbookless_iq": "textbookless_iq", "iq_textbookless": "textbookless_iq",
    "not_applicable": "not_applicable", "n/a": "not_applicable", "na": "not_applicable",
    "blocked": "blocked",
}

DEFAULT_SUBJECT_ALIASES: dict[str, tuple[str, ...]] = {
    "mathematics": ("maths", "math", "गणित"),
    "marathi": ("मराठी",),
    "english": ("इंग्रजी",),
    "science": ("विज्ञान", "evs", "परिसर अभ्यास"),
    "reasoning": ("iq", "intelligence", "mental ability", "mental_ability", "बुद्धिमत्ता", "बुद्धिमापन"),
}


class SourceModeError(ValueError):
    """Raised for malformed resolver inputs that cannot be represented as a resolution."""


def canonical_digest(value: Any) -> str:
    """SHA-256 over canonical JSON (sorted keys, UTF-8, unescaped Unicode). Deterministic across runs."""
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")


def is_digest(value: Any) -> bool:
    return isinstance(value, str) and bool(_DIGEST_RE.fullmatch(value))


def normalize_label(value: Any) -> str:
    """Case/space/punctuation-insensitive label key that keeps Devanagari letters and marks intact."""
    text = unicodedata.normalize("NFC", "" if value is None else str(value)).strip().casefold()
    out: list[str] = []
    for ch in text:
        cat = unicodedata.category(ch)
        if ch.isspace() or ch == "_" or cat[0] in "PS":
            out.append(" ")
        elif cat[0] == "C":
            continue
        else:
            out.append(ch)
    return " ".join("".join(out).split())


class AliasTable:
    """Maps aliases to canonical names. An alias claimed by two canonical names is ambiguous."""

    def __init__(self, mapping: Mapping[str, str | Iterable[str]] | None = None) -> None:
        self._table: dict[str, set[str]] = {}
        for canonical, aliases in (mapping or {}).items():
            names = [aliases] if isinstance(aliases, str) else list(aliases)
            self.add(canonical, [canonical, *names])

    def add(self, canonical: str, aliases: Iterable[str]) -> None:
        key_canonical = normalize_label(canonical)
        if not key_canonical:
            return
        for alias in aliases:
            key = normalize_label(alias)
            if key:
                self._table.setdefault(key, set()).add(key_canonical)
        self._table.setdefault(key_canonical, set()).add(key_canonical)

    def resolve(self, name: Any) -> tuple[str, bool]:
        """Return (canonical_key, ambiguous). Unknown names resolve to their own normalized key."""
        key = normalize_label(name)
        targets = self._table.get(key)
        if not targets:
            return key, False
        if len(targets) > 1:
            return key, True
        return next(iter(targets)), False

    def equivalent(self, a: Any, b: Any) -> tuple[bool, bool]:
        """Return (same_canonical_name, either_alias_ambiguous)."""
        ca, amb_a = self.resolve(a)
        cb, amb_b = self.resolve(b)
        return bool(ca) and ca == cb, amb_a or amb_b


def _opt_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


@dataclass(frozen=True)
class SourceUnit:
    """One typed piece of source evidence (syllabus line, chapter, stanza, bank rule, ...)."""

    unit_id: str
    kind: str
    title: str = ""
    text: str = ""
    page_ref: str | None = None
    provenance_digest: str = ""
    source_id: str = ""

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any], *, default_kind: str = "concept", source_id: str = "",
                     index: int = 1) -> SourceUnit:
        kind = _opt_str(data.get("kind")) or default_kind
        unit_id = _opt_str(data.get("unit_id") or data.get("id")) or f"{source_id or default_kind}#{index}"
        page = data.get("page_ref", data.get("page"))
        return cls(
            unit_id=unit_id,
            kind=kind,
            title=str(data.get("title") or ""),
            text=str(data.get("text") or ""),
            page_ref=None if page is None else str(page),
            provenance_digest=_opt_str(data.get("provenance_digest")) or "",
            source_id=_opt_str(data.get("source_id")) or source_id,
        )

    def with_digest(self) -> SourceUnit:
        if self.provenance_digest:
            return self
        digest = canonical_digest({
            "unit_id": self.unit_id, "kind": self.kind, "title": self.title, "text": self.text,
            "page_ref": self.page_ref, "source_id": self.source_id,
        })
        return SourceUnit(self.unit_id, self.kind, self.title, self.text, self.page_ref, digest, self.source_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "unit_id": self.unit_id,
            "kind": self.kind,
            "title": self.title,
            "text": self.text,
            "page_ref": self.page_ref,
            "provenance_digest": self.provenance_digest,
        }


def _units_from(raw: Any, default_kind: str, source_id: str) -> tuple[SourceUnit, ...]:
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        return ()
    units: list[SourceUnit] = []
    for index, item in enumerate(raw, 1):
        if isinstance(item, SourceUnit):
            units.append(item)
        elif isinstance(item, Mapping):
            units.append(SourceUnit.from_mapping(item, default_kind=default_kind, source_id=source_id, index=index))
    return tuple(units)


@dataclass(frozen=True)
class SourceEvidence:
    """Evidence record for one source (syllabus, textbook or concept/rule bank)."""

    kind: str  # "syllabus" | "textbook" | "bank"
    source_id: str = ""
    available: bool = False
    verified: bool = False
    approved: bool = False
    edition: str | None = None
    digest: str | None = None
    syllabus_digest: str | None = None  # bank only: syllabus digest the bank was approved against
    rights_blocked: bool = False
    units: tuple[SourceUnit, ...] = ()
    claims: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, kind: str, data: Mapping[str, Any] | SourceEvidence | None) -> SourceEvidence | None:
        if data is None:
            return None
        if isinstance(data, SourceEvidence):
            return data
        if not isinstance(data, Mapping):
            raise SourceModeError(f"{kind} evidence must be a mapping or None")
        source_id = _opt_str(data.get("source_id") or data.get("id")) or kind
        default_kind = {"syllabus": "syllabus_objective", "textbook": "textbook_section", "bank": "bank_entry"}[kind]
        claims = data.get("claims")
        return cls(
            kind=kind,
            source_id=source_id,
            available=bool(data.get("available", True)),
            verified=bool(data.get("verified", False)),
            approved=bool(data.get("approved", False)),
            edition=_opt_str(data.get("edition")),
            digest=_opt_str(data.get("digest") or data.get("sha256")),
            syllabus_digest=_opt_str(data.get("syllabus_digest")),
            rights_blocked=bool(data.get("rights_blocked", False)),
            units=_units_from(data.get("units"), default_kind, source_id),
            claims=dict(claims) if isinstance(claims, Mapping) else {},
        )

    def fingerprint(self) -> dict[str, Any]:
        return {
            "kind": self.kind, "source_id": self.source_id, "edition": self.edition, "digest": self.digest,
            "verified": self.verified, "approved": self.approved,
            "units": [u.with_digest().provenance_digest for u in self.units],
        }


@dataclass(frozen=True)
class BlockReason:
    code: str
    message: str
    action: str = ""

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message, "action": self.action}


def _reason(code: str, message: str) -> BlockReason:
    return BlockReason(code, message, _ACTIONS.get(code, ""))


@dataclass(frozen=True)
class ObjectiveSpec:
    """B1 -> B2 contract: what a subject strategy receives for one objective."""

    objective_id: str
    exam_id: str
    class_level: str | None
    paper: str | None
    subject: str
    medium: str | None
    topic_title: str
    source_mode: str
    source_units: tuple[SourceUnit, ...]
    provenance_digest: str
    depth_profile: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "objective_id": self.objective_id,
            "exam_id": self.exam_id,
            "class_level": self.class_level,
            "paper": self.paper,
            "subject": self.subject,
            "medium": self.medium,
            "topic_title": self.topic_title,
            "source_mode": self.source_mode,
            "source_units": [u.to_dict() for u in self.source_units],
            "provenance_digest": self.provenance_digest,
            "depth_profile": self.depth_profile,
        }


@dataclass(frozen=True)
class SourceResolution:
    objective_id: str
    source_mode: str
    spec: ObjectiveSpec
    block_reasons: tuple[BlockReason, ...] = ()
    textbook_status: str = "unknown"  # present | missing_required | not_applicable | unknown
    resolved_subject: str = ""
    resolved_exam: str = ""
    notes: tuple[str, ...] = ()

    @property
    def blocked(self) -> bool:
        return self.source_mode == "blocked"

    @property
    def provenance_digest(self) -> str:
        return self.spec.provenance_digest

    @property
    def reason_codes(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(r.code for r in self.block_reasons))

    @property
    def action(self) -> str:
        return " ".join(dict.fromkeys(r.action for r in self.block_reasons if r.action))

    def to_dict(self) -> dict[str, Any]:
        return {
            "objective_id": self.objective_id,
            "source_mode": self.source_mode,
            "textbook_status": self.textbook_status,
            "resolved_subject": self.resolved_subject,
            "resolved_exam": self.resolved_exam,
            "block_reasons": [r.to_dict() for r in self.block_reasons],
            "action": self.action,
            "notes": list(self.notes),
            "objective_spec": self.spec.to_dict(),
            "provenance_digest": self.provenance_digest,
        }


def _paper_path(paper: Any) -> str | None:
    if paper is None:
        return None
    if isinstance(paper, (list, tuple)):
        parts = [str(p).strip() for p in paper if str(p).strip()]
        return "/".join(parts) or None
    return _opt_str(paper)


def _supported(value: Any, candidates: Iterable[Any], table: AliasTable) -> tuple[bool, bool]:
    ambiguous = False
    for cand in candidates:
        same, amb = table.equivalent(value, cand)
        ambiguous = ambiguous or amb
        if same:
            return True, ambiguous
    _, amb_v = table.resolve(value)
    return False, ambiguous or amb_v


def resolve_source_mode(
    objective: Mapping[str, Any],
    *,
    syllabus: Mapping[str, Any] | SourceEvidence | None = None,
    textbook: Mapping[str, Any] | SourceEvidence | None = None,
    bank: Mapping[str, Any] | SourceEvidence | None = None,
    supported_exams: Iterable[str] | None = None,
    supported_subjects: Iterable[str] | None = None,
    exam_aliases: Mapping[str, str | Iterable[str]] | None = None,
    subject_aliases: Mapping[str, str | Iterable[str]] | None = None,
    supported_strategies: Iterable[str] | None = None,
) -> SourceResolution:
    """Resolve the source mode of one objective from the evidence supplied. Pure and deterministic."""
    if not isinstance(objective, Mapping):
        raise SourceModeError("objective must be a mapping")

    objective_id = _opt_str(objective.get("objective_id") or objective.get("id")) or ""
    exam_id = _opt_str(objective.get("exam_id") or objective.get("exam")) or ""
    subject_raw = _opt_str(objective.get("subject")) or ""
    class_level = _opt_str(objective.get("class_level") or objective.get("class") or objective.get("level"))
    paper = _paper_path(objective["paper_path"] if objective.get("paper_path") is not None else objective.get("paper"))
    medium = _opt_str(objective.get("medium"))
    topic_title = str(objective.get("topic_title") or objective.get("title") or objective.get("topic") or "")
    depth = _opt_str(objective.get("depth_profile"))
    edition = _opt_str(objective.get("edition"))

    subject_table = AliasTable(DEFAULT_SUBJECT_ALIASES)
    for canonical, aliases in (subject_aliases or {}).items():
        subject_table.add(canonical, [aliases] if isinstance(aliases, str) else list(aliases))
    exam_table = AliasTable(exam_aliases)
    subject_key, subject_ambiguous = subject_table.resolve(subject_raw)
    exam_key, exam_ambiguous = exam_table.resolve(exam_id)

    syl = SourceEvidence.from_mapping("syllabus", syllabus)
    txt = SourceEvidence.from_mapping("textbook", textbook)
    bnk = SourceEvidence.from_mapping("bank", bank)

    reasons: list[BlockReason] = []
    notes: list[str] = []

    def finish(mode: str, units: Iterable[SourceUnit], textbook_status: str) -> SourceResolution:
        resolved = mode in RESOLVED_MODES
        final_units = tuple(u.with_digest() for u in units) if resolved else ()
        digest = canonical_digest({
            "objective_id": objective_id, "exam": exam_key, "class_level": class_level, "paper": paper,
            "subject": subject_key, "medium": medium, "edition": edition, "depth_profile": depth,
            "source_mode": mode,
            "units": [u.to_dict() for u in final_units],
            "sources": [e.fingerprint() for e in (syl, txt, bnk) if e is not None and resolved],
            "block_reasons": sorted({r.code for r in reasons}) if mode == "blocked" else [],
        })
        spec = ObjectiveSpec(
            objective_id=objective_id, exam_id=exam_id, class_level=class_level, paper=paper,
            subject=subject_raw, medium=medium, topic_title=topic_title, source_mode=mode,
            source_units=final_units, provenance_digest=digest, depth_profile=depth,
        )
        return SourceResolution(
            objective_id=objective_id, source_mode=mode, spec=spec, block_reasons=tuple(reasons),
            textbook_status=textbook_status, resolved_subject=subject_key, resolved_exam=exam_key,
            notes=tuple(notes),
        )

    # 1. Explicit not-applicable.
    if objective.get("applicable", True) is False or objective.get("not_applicable") is True:
        notes.append(_opt_str(objective.get("not_applicable_reason")) or "objective marked not applicable for this scope")
        return finish("not_applicable", (), "not_applicable")

    # 2. Identity and support checks.
    if not objective_id or not exam_id or not subject_raw:
        reasons.append(_reason(BLOCK_INVALID_OBJECTIVE, "objective_id, exam_id and subject are required."))
    if subject_ambiguous:
        reasons.append(_reason(BLOCK_AMBIGUOUS_ALIAS, f"Subject alias {subject_raw!r} maps to more than one subject."))
    if exam_ambiguous:
        reasons.append(_reason(BLOCK_AMBIGUOUS_ALIAS, f"Exam alias {exam_id!r} maps to more than one exam."))
    if supported_exams is not None:
        ok, amb = _supported(exam_id, supported_exams, exam_table)
        if amb and not exam_ambiguous:
            reasons.append(_reason(BLOCK_AMBIGUOUS_ALIAS, f"Exam alias {exam_id!r} is ambiguous."))
        elif not ok and not amb:
            reasons.append(_reason(BLOCK_UNSUPPORTED_EXAM, f"Exam {exam_id!r} is not supported/verified."))
    if supported_subjects is not None:
        ok, amb = _supported(subject_raw, supported_subjects, subject_table)
        if amb and not subject_ambiguous:
            reasons.append(_reason(BLOCK_AMBIGUOUS_ALIAS, f"Subject alias {subject_raw!r} is ambiguous."))
        elif not ok and not amb:
            reasons.append(_reason(BLOCK_UNSUPPORTED_SUBJECT, f"Subject {subject_raw!r} is not supported for this scope."))
    if supported_strategies is not None:
        strategy = _opt_str(objective.get("strategy")) or subject_key
        ok, _ = _supported(strategy, supported_strategies, subject_table)
        if not ok:
            reasons.append(_reason(BLOCK_UNSUPPORTED_STRATEGY, f"No approved strategy for {strategy!r}."))

    requested_raw = _opt_str(objective.get("requested_mode") or objective.get("source_mode"))
    requested: str | None = None
    if requested_raw is not None:
        requested = _REQUESTED_ALIASES.get(requested_raw.strip().casefold().replace(" ", "_").replace("-", "_"))
        if requested is None and requested_raw.strip().casefold() in ("n/a",):
            requested = "not_applicable"
        if requested is None:
            reasons.append(_reason(BLOCK_UNKNOWN_MODE, f"Unknown requested source mode {requested_raw!r}."))
        elif requested == "not_applicable":
            notes.append("requested mode not_applicable")
            return finish("not_applicable", (), "not_applicable")
        elif requested == "blocked":
            reasons.append(_reason(BLOCK_SOURCE_CONFLICT, "Objective is explicitly marked blocked."))

    # 3. Source presence, verification and rights.
    syl_ok = syl is not None and syl.available
    txt_ok = txt is not None and txt.available
    bank_ok = bnk is not None and bnk.available
    if not syl_ok:
        reasons.append(_reason(BLOCK_MISSING_SYLLABUS, "No syllabus evidence supplied for this objective."))
    elif syl is not None and not syl.verified:
        reasons.append(_reason(BLOCK_SYLLABUS_UNVERIFIED, f"Syllabus {syl.source_id!r} is present but not verified."))
    if txt_ok and txt is not None and not txt.verified:
        reasons.append(_reason(BLOCK_TEXTBOOK_UNVERIFIED, f"Textbook {txt.source_id!r} is present but not verified."))
    for ev in (syl, txt, bnk):
        if ev is not None and ev.available and ev.rights_blocked:
            reasons.append(_reason(BLOCK_RIGHTS, f"Use of {ev.kind} {ev.source_id!r} is not permitted."))

    # 4. Edition mismatch.
    if edition:
        for ev in (syl, txt, bnk):
            if ev is not None and ev.available and ev.edition and normalize_label(ev.edition) != normalize_label(edition):
                reasons.append(_reason(
                    BLOCK_EDITION_MISMATCH,
                    f"{ev.kind} {ev.source_id!r} edition {ev.edition!r} does not match objective edition {edition!r}.",
                ))

    # 5. Conflicts: explicit, or sources disagreeing with the objective scope / each other.
    explicit_conflicts = objective.get("conflicts") or ()
    if isinstance(explicit_conflicts, str):
        explicit_conflicts = (explicit_conflicts,)
    for conflict in explicit_conflicts:
        reasons.append(_reason(BLOCK_SOURCE_CONFLICT, f"Source conflict: {conflict}"))
    claims: dict[str, dict[str, str]] = {}
    for ev in (syl, txt, bnk):
        if ev is None or not ev.available:
            continue
        for key, value in ev.claims.items():
            if value is not None:
                claims.setdefault(str(key), {})[ev.kind] = str(value)
    scope: dict[str, str | None] = {"paper": paper, "subject": subject_raw, "medium": medium,
                                    "edition": edition, "exam": exam_id}

    def claim_key(key: str, value: str) -> str:
        if key == "subject":
            return subject_table.resolve(value)[0]
        if key == "exam":
            return exam_table.resolve(value)[0]
        norm = normalize_label(value)
        return norm.replace(" ", "") if key == "paper" else norm

    for key, by_source in sorted(claims.items()):
        expected = scope.get(key)
        if expected is not None:
            for src_kind, val in sorted(by_source.items()):
                if claim_key(key, val) != claim_key(key, expected):
                    reasons.append(_reason(
                        BLOCK_SOURCE_CONFLICT, f"{src_kind} claims {key}={val!r} but the objective is {key}={expected!r}.",
                    ))
        if len({claim_key(key, v) for v in by_source.values()}) > 1:
            detail = ", ".join(f"{k}={v!r}" for k, v in sorted(by_source.items()))
            reasons.append(_reason(BLOCK_SOURCE_CONFLICT, f"Sources disagree on {key}: {detail}."))

    # 6. Textbook / bank requirements.
    iq = objective.get("iq") is True or subject_key == "reasoning"
    declared = objective.get("textbook_required")
    if declared is None:
        textbook_required = requested in ("textbook", "combined") or not (
            iq or requested in ("syllabus", "textbookless_iq") or objective.get("textbook_optional") is True
        )
    else:
        textbook_required = bool(declared)

    needs_bank = (not txt_ok) or requested in ("syllabus", "textbookless_iq")
    if needs_bank:
        if not bank_ok:
            reasons.append(_reason(BLOCK_MISSING_BANK,
                                   "No approved concept/rule bank supplied for syllabus-driven teaching."))
        elif bnk is not None and not bnk.approved:
            reasons.append(_reason(BLOCK_BANK_UNAPPROVED, f"Concept/rule bank {bnk.source_id!r} is not approved."))
    if (bank_ok and bnk is not None and syl is not None and bnk.syllabus_digest and syl.digest
            and bnk.syllabus_digest != syl.digest):
        reasons.append(_reason(BLOCK_BANK_STALE, f"Bank {bnk.source_id!r} was approved against a different syllabus digest."))
    if not txt_ok and textbook_required:
        reasons.append(_reason(BLOCK_MISSING_TEXTBOOK, f"Required textbook for objective {objective_id!r} is missing."))

    # 7. Requested-mode eligibility.
    if requested in ("textbook", "combined") and not txt_ok and textbook_required is False:
        reasons.append(_reason(BLOCK_MISSING_TEXTBOOK, f"{requested} mode requested but no textbook is available."))
    if requested == "textbookless_iq" and not iq:
        reasons.append(_reason(BLOCK_MODE_INELIGIBLE, f"textbookless_iq requested for non-IQ subject {subject_raw!r}."))
    if requested in ("syllabus", "textbookless_iq") and txt_ok and declared is True:
        reasons.append(_reason(BLOCK_MODE_INELIGIBLE,
                               "Objective requires its textbook; a syllabus-only mode is not eligible."))

    if reasons:
        if any(r.code == BLOCK_MISSING_TEXTBOOK for r in reasons):
            status = "missing_required"
        elif txt_ok:
            status = "present"
        elif not textbook_required:
            status = "not_applicable"
        else:
            status = "unknown"
        return finish("blocked", (), status)

    # 8. Eligible: choose the mode.
    units: list[SourceUnit] = list(syl.units) if syl is not None else []
    bank_units = list(bnk.units) if bnk is not None and bank_ok else []
    text_units = list(txt.units) if txt is not None and txt_ok else []
    if requested == "textbook":
        mode = "textbook"
        units += text_units
    elif requested == "combined":
        mode = "combined"
        units += text_units + bank_units
    elif requested == "textbookless_iq":
        mode = "textbookless_iq"
        units += bank_units
    elif requested == "syllabus":
        mode = "textbookless_iq" if iq and not txt_ok else "syllabus"
        units += bank_units
    elif txt_ok and (bank_ok or objective.get("combined") is True):
        mode = "combined"
        units += text_units + bank_units
    elif txt_ok:
        mode = "textbook"
        units += text_units
    elif iq:
        mode = "textbookless_iq"
        units += bank_units
    else:
        mode = "syllabus"
        units += bank_units

    if txt_ok:
        status = "present"
    elif textbook_required:
        status = "missing_required"
    else:
        status = "not_applicable"
        notes.append("textbook not applicable: syllabus-driven objective with approved bank")
    return finish(mode, units, status)


def resolve_objectives(objectives: Iterable[Mapping[str, Any]], **shared: Any) -> list[SourceResolution]:
    """Resolve many objectives with shared evidence/registry arguments (input order preserved)."""
    return [resolve_source_mode(obj, **shared) for obj in objectives]
