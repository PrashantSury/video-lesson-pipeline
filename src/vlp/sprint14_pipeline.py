"""Sprint 14 (Phase B, package B4): end-to-end wiring of B1 -> B2/B3 -> B4 for one objective.

Deterministic and local-only (no network, no paid cloud AI). For each syllabus objective:

1. **B1** ``source_mode.resolve_source_mode`` decides where the teaching content may come from and
   returns an ``ObjectiveSpec`` (the B1 -> B2 contract).
2. **B2/B3** ``subject_strategies.plan_objective`` builds the subject-specific ``PedagogyPlan`` using the
   requested depth profile (``None`` -> ``standard``). ``blocked`` / ``not_applicable`` objectives are
   handed to the strategy gate, which returns a non-teaching plan with **no beats**.
3. **B4** ``educational_qa`` runs Hard Gate G1a (spoken vs displayed numbers) and reports G1b (actual
   rendered audio; ``NOT_TESTED`` unless a real transcript exists), plus provenance consistency, and the
   result is recorded in the ``ObjectiveLedger``.

Contract adapters applied here (B1 and B2 keep their own public contracts unchanged):

- B1 passes the medium through as supplied (often ``mr``/``en``/``hi``); B2 expects
  ``marathi``/``english``/``hindi``. Known ISO codes are translated; unknown values are left as-is so
  B2 still blocks them (no implicit language substitution).
- In ``textbook`` mode B1 prepends the syllabus scope units (``syllabus_objective``). They are syllabus
  references, not textbook content, and B2 rejects them in textbook mode. They are kept as scope
  context (recorded in ``scope_unit_ids``) but are not passed as teaching units.

Ledger status honesty: a planned objective is ``NOT_TESTED`` until its rendered lesson is checked; a
plan that needs review, a G1a/provenance failure or a lesson that cannot be compared never becomes
``PASS``. ``BLOCKED`` and ``NOT_APPLICABLE`` objectives are recorded exactly and stay out of the
coverage denominator.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vlp.lessons.depth_profiles import DEFAULT_DEPTH_PROFILE, DepthProfileError, get_depth_profile, normalize_depth_profile
from vlp.lessons.objective_ledger import ObjectiveLedger
from vlp.lessons.pedagogy_plan import PedagogyPlan
from vlp.qa.educational_qa import (
    GateResult,
    check_g1a_numeric_consistency,
    check_g1b_actual_audio,
    check_provenance_consistency,
    evaluate_educational_qa,
)
from vlp.sources.source_mode import SourceResolution, resolve_source_mode
from vlp.subject_strategies import plan_objective
from vlp.subject_strategies.base import SYLLABUS_UNIT_KINDS

MEDIUM_ALIASES: dict[str, str] = {
    "mr": "marathi", "mar": "marathi", "mr-in": "marathi", "मराठी": "marathi",
    "en": "english", "eng": "english", "en-in": "english", "en-us": "english", "en-gb": "english",
    "hi": "hindi", "hin": "hindi", "hi-in": "hindi", "हिन्दी": "hindi", "हिंदी": "hindi",
}
NON_TEACHING_MODES = frozenset({"blocked", "not_applicable"})


def normalize_medium(medium: str | None) -> str | None:
    """Translate ISO-style medium codes to the B2 medium names; unknown values pass through."""
    if medium is None:
        return None
    return MEDIUM_ALIASES.get(medium.strip().lower(), medium)


def strategy_input_from_spec(
    spec_dict: Mapping[str, Any], depth_profile: str | None = None
) -> tuple[dict[str, Any], list[str]]:
    """Adapt a B1 ``ObjectiveSpec`` dict to the B2 input, returning (input, scope_unit_ids)."""
    data = dict(spec_dict)
    data["medium"] = normalize_medium(data.get("medium"))
    requested = depth_profile if depth_profile is not None else data.get("depth_profile")
    data["depth_profile"] = normalize_depth_profile(requested)
    scope_ids: list[str] = []
    if data.get("source_mode") == "textbook":
        units = list(data.get("source_units") or [])
        scope_ids = [str(u.get("unit_id")) for u in units if str(u.get("kind", "")).lower() in SYLLABUS_UNIT_KINDS]
        if scope_ids:
            drop = set(scope_ids)
            data["source_units"] = [u for u in units if str(u.get("unit_id")) not in drop]
    return data, scope_ids


@dataclass
class ObjectiveOutcome:
    """Everything Sprint 14 knows about one objective after B1 -> B2/B3 -> B4."""

    objective_id: str
    resolution: SourceResolution
    plan: PedagogyPlan | None
    depth_profile: str
    ledger_status: str
    scope_unit_ids: list[str] = field(default_factory=list)
    g1a: GateResult | None = None
    g1b: GateResult | None = None
    provenance: GateResult | None = None
    qa_release_allowed: bool | None = None
    reasons: list[str] = field(default_factory=list)

    @property
    def source_mode(self) -> str:
        return self.resolution.source_mode

    @property
    def teaching_beats(self) -> int:
        return len(self.plan.beats) if self.plan is not None else 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "objective_id": self.objective_id,
            "source_mode": self.source_mode,
            "depth_profile": self.depth_profile,
            "ledger_status": self.ledger_status,
            "plan_status": self.plan.status if self.plan is not None else None,
            "strategy_id": self.plan.strategy_id if self.plan is not None else None,
            "teaching_beats": self.teaching_beats,
            "scope_unit_ids": list(self.scope_unit_ids),
            "g1a": self.g1a.to_dict() if self.g1a else None,
            "g1b": self.g1b.to_dict() if self.g1b else None,
            "provenance": self.provenance.to_dict() if self.provenance else None,
            "qa_release_allowed": self.qa_release_allowed,
            "reasons": list(self.reasons),
            "block_reasons": [r.to_dict() for r in self.resolution.block_reasons],
        }


def _script_text(lesson: Mapping[str, Any]) -> str | None:
    from vlp.qa.educational_qa import _narration_texts

    lang = str(lesson.get("language", "mr"))
    text = " ".join(
        t for sl in lesson.get("slides") or [] if isinstance(sl, dict) for t in _narration_texts(sl, lang)
    )
    return text or None


def run_objective(
    objective: Mapping[str, Any],
    *,
    syllabus: Mapping[str, Any] | None = None,
    textbook: Mapping[str, Any] | None = None,
    bank: Mapping[str, Any] | None = None,
    depth_profile: str | None = None,
    lesson: dict[str, Any] | None = None,
    audio_transcript: str | None = None,
    current_provenance: Mapping[str, Any] | None = None,
    ledger: ObjectiveLedger | None = None,
    **resolver_options: Any,
) -> ObjectiveOutcome:
    """Run B1 -> B2/B3 -> B4 for one objective and (optionally) record it in ``ledger``."""
    resolution = resolve_source_mode(objective, syllabus=syllabus, textbook=textbook, bank=bank, **resolver_options)
    spec = resolution.spec
    reasons: list[str] = []

    try:
        requested = depth_profile if depth_profile is not None else spec.depth_profile
        depth = normalize_depth_profile(requested)
        get_depth_profile(depth)
    except DepthProfileError as exc:
        depth = DEFAULT_DEPTH_PROFILE
        reasons.append(f"invalid depth profile: {exc}")
        outcome = ObjectiveOutcome(spec.objective_id, resolution, None, depth, "BLOCKED", reasons=reasons)
        _record(ledger, outcome)
        return outcome

    if resolution.source_mode in NON_TEACHING_MODES:
        # Hand the blocked / not_applicable spec straight to the strategy gate: it returns a
        # non-teaching plan (no beats). Never build pedagogy content for these objectives.
        data = spec.to_dict()
        data["depth_profile"] = depth
        data["medium"] = normalize_medium(data.get("medium"))
        plan = plan_objective(data)
        if plan.beats:  # defensive: a non-teaching objective must never carry teaching beats
            plan.beats = []
        if resolution.source_mode == "blocked":
            status = "BLOCKED"
            reasons.extend(r.message for r in resolution.block_reasons)
        else:
            status = "NOT_APPLICABLE"
            reasons.extend(resolution.notes)
        outcome = ObjectiveOutcome(spec.objective_id, resolution, plan, depth, status, reasons=reasons)
        _record(ledger, outcome)
        return outcome

    data, scope_ids = strategy_input_from_spec(spec.to_dict(), depth)
    plan = plan_objective(data)

    if plan.status in ("blocked", "not_implemented"):
        reasons.extend(f.message for f in plan.findings if f.severity == "blocking")
        if plan.status == "not_implemented" and not reasons:
            reasons.append(f"strategy {plan.strategy_id} is NOT_IMPLEMENTED")
        outcome = ObjectiveOutcome(spec.objective_id, resolution, plan, depth, "BLOCKED", scope_ids, reasons=reasons)
        _record(ledger, outcome)
        return outcome

    recorded = {"provenance_digest": spec.provenance_digest}
    current = dict(current_provenance) if current_provenance is not None else {
        "provenance_digest": plan.provenance_digest}
    provenance = check_provenance_consistency(recorded, current)

    g1a: GateResult | None = None
    release: bool | None = None
    if lesson is not None:
        g1a = check_g1a_numeric_consistency(lesson)
        g1b = check_g1b_actual_audio(audio_transcript=audio_transcript, script_text=_script_text(lesson))
        report = evaluate_educational_qa(
            lesson=lesson, audio_transcript=audio_transcript,
            provenance_recorded=recorded, provenance_current=current,
        )
        release = report.release_allowed
    else:
        g1b = check_g1b_actual_audio(audio_transcript=audio_transcript)

    if provenance.status == "FAIL":
        status = "FAIL"
        reasons.append(provenance.reason)
    elif plan.status == "needs_review":
        status = "NOT_TESTED"
        reasons.append("pedagogy plan needs review before qualification")
    elif lesson is None:
        status = "NOT_TESTED"
        reasons.append("no rendered lesson supplied; educational QA not run")
    elif g1a is not None and g1a.status == "FAIL":
        status = "FAIL"
        reasons.append(g1a.reason)
    elif g1b.status == "FAIL":
        status = "FAIL"
        reasons.append(g1b.reason)
    elif release is False:
        status = "FAIL"
        reasons.append("educational QA blocked release")
    elif g1a is not None and g1a.status == "PASS" and g1b.status == "PASS" and provenance.status == "PASS":
        status = "PASS"
    else:
        status = "NOT_TESTED"
        if g1a is not None and g1a.status != "PASS":
            reasons.append(f"G1a {g1a.status}: {g1a.reason}")
        if g1b.status != "PASS":
            reasons.append(f"G1b {g1b.status}: {g1b.reason}")
        if provenance.status != "PASS":
            reasons.append(f"provenance {provenance.status}: {provenance.reason}")

    outcome = ObjectiveOutcome(spec.objective_id, resolution, plan, depth, status, scope_ids,
                               g1a=g1a, g1b=g1b, provenance=provenance, qa_release_allowed=release, reasons=reasons)
    _record(ledger, outcome)
    return outcome


def _record(ledger: ObjectiveLedger | None, outcome: ObjectiveOutcome) -> None:
    if ledger is None:
        return
    entry = ledger.add_resolution(outcome.resolution)
    if entry.depth_profile is None:
        entry.depth_profile = outcome.depth_profile
    if outcome.ledger_status != entry.coverage_status:
        ledger.set_status(entry.objective_id, outcome.ledger_status, paper=entry.paper or None,
                          reason="; ".join(outcome.reasons) or None)
    elif outcome.reasons and entry.reason is None:
        entry.reason = "; ".join(outcome.reasons)
    entry.extra.setdefault("plan_status", outcome.plan.status if outcome.plan is not None else None)
    entry.extra.setdefault("strategy_id", outcome.plan.strategy_id if outcome.plan is not None else None)
    if outcome.scope_unit_ids:
        entry.extra.setdefault("scope_unit_ids", list(outcome.scope_unit_ids))


def run_objectives(
    items: Iterable[Mapping[str, Any]],
    *,
    ledger: ObjectiveLedger,
    **shared: Any,
) -> list[ObjectiveOutcome]:
    """Run several objectives and record each in ``ledger``.

    Each item is ``{"objective": {...}, "syllabus": ..., "textbook": ..., "bank": ..., "lesson": ...}``;
    ``shared`` supplies defaults for every item.
    """
    outcomes: list[ObjectiveOutcome] = []
    for item in items:
        kwargs = dict(shared)
        kwargs.update({k: v for k, v in item.items() if k != "objective"})
        outcomes.append(run_objective(item["objective"], ledger=ledger, **kwargs))
    return outcomes


def save_ledger(ledger: ObjectiveLedger, path: Path | str) -> Path:
    return ledger.save(path)
