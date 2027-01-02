"""Sprint 14 (B3): rich pedagogical plan, source-unit coverage ledger and visual intent.

A ``PedagogyPlan`` is the semantic teaching plan for one syllabus objective. It holds
ordered ``PedagogyBeat`` items following the six-stage arc
``hook -> concept -> guided_application -> misconception -> practice -> recap``,
a coverage ledger accounting for every input source unit (Q132-01: 100% of required
units accounted for, nothing silently dropped), per-beat pacing and visual intent
(Q132-04/05), and the depth profile budget it was planned against (FR-03/FR-21).

Deterministic and local-only. It does not render, approve or qualify anything:
findings are structured and human review stays with the existing gates.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from vlp.lessons.depth_profiles import STAGES, DepthProfile, DepthProfileError, check_duration, get_depth_profile

PLAN_SCHEMA_VERSION = 1

COVERAGE_STATUSES: tuple[str, ...] = ("covered", "omitted_with_reason", "missing")
PLAN_STATUSES: tuple[str, ...] = ("planned", "needs_review", "blocked", "not_applicable", "not_implemented")
PACING_KINDS: tuple[str, ...] = ("narration", "reading", "observation", "question", "pause", "answer", "reason")
VISUAL_KINDS: tuple[str, ...] = (
    "source_excerpt",
    "annotated_text",
    "phrase_highlight",
    "worked_steps",
    "number_array",
    "pattern_grid",
    "letter_grid",
    "classification_cards",
    "question_options",
    "process_diagram",
    "labelled_diagram",
    "recap_points",
    "structured_text",
    "text_only",
)
# Kinds whose content is programmatic/semantic: they must never require a textbook crop.
ORIGINAL_VISUAL_KINDS = frozenset(
    {"worked_steps", "number_array", "pattern_grid", "letter_grid", "classification_cards", "process_diagram"}
)
EVIDENCE_ORIGINS: tuple[str, ...] = ("source", "bank", "rule", "generated", "none")


class PedagogyPlanError(ValueError):
    """Malformed plan data."""


@dataclass(frozen=True)
class Finding:
    """Structured validation finding: ``blocking`` | ``review`` | ``info``."""

    code: str
    severity: str
    message: str
    beat_id: str = ""
    unit_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "beat_id": self.beat_id,
            "unit_id": self.unit_id,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Finding:
        return cls(
            code=str(data.get("code", "")),
            severity=str(data.get("severity", "info")),
            message=str(data.get("message", "")),
            beat_id=str(data.get("beat_id", "") or ""),
            unit_id=str(data.get("unit_id", "") or ""),
        )


def _str(value: object) -> str:
    return "" if value is None else str(value)


def _str_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str) or not isinstance(value, Iterable):
        raise PedagogyPlanError(f"Expected a list of strings, got {type(value).__name__}")
    return [str(v) for v in value]


@dataclass
class VisualIntent:
    """Per-beat visual purpose (Q132-05). Planning only; no asset is chosen or verified here.

    ``crop_required`` says a permitted verified source crop is needed; otherwise the beat
    uses original programmatic visuals, annotated/structured text or documented text-only.
    A text-only beat records why no visual is needed in ``fallback_reason``.
    ``semantic`` carries the values the visual must show (same semantic record as narration).
    """

    kind: str = "structured_text"
    purpose: str = ""
    source_unit_ids: list[str] = field(default_factory=list)
    crop_required: bool = False
    fallback_reason: str = ""
    semantic: dict[str, Any] = field(default_factory=dict)
    semantic_roles: dict[str, str] = field(default_factory=dict)
    renderer_requirements: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "kind": self.kind,
            "purpose": self.purpose,
            "source_unit_ids": list(self.source_unit_ids),
            "crop_required": bool(self.crop_required),
            "fallback_reason": self.fallback_reason,
            "semantic": json.loads(json.dumps(self.semantic, ensure_ascii=False, sort_keys=True)),
        }
        if self.semantic_roles:
            out["semantic_roles"] = dict(self.semantic_roles)
        if self.renderer_requirements:
            out["renderer_requirements"] = list(self.renderer_requirements)
        return out

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> VisualIntent:
        semantic = data.get("semantic") or {}
        if not isinstance(semantic, Mapping):
            raise PedagogyPlanError("visual_intent.semantic must be an object")
        roles_raw = data.get("semantic_roles") or {}
        roles = {str(k): _str(v) for k, v in roles_raw.items()} if isinstance(roles_raw, Mapping) else {}
        return cls(
            kind=_str(data.get("kind", "structured_text")),
            purpose=_str(data.get("purpose")),
            source_unit_ids=_str_list(data.get("source_unit_ids")),
            crop_required=bool(data.get("crop_required", False)),
            fallback_reason=_str(data.get("fallback_reason")),
            semantic=dict(semantic),
            semantic_roles=roles,
            renderer_requirements=_str_list(data.get("renderer_requirements")),
        )


@dataclass
class SemanticCue:
    """Timed semantic cue within a beat: reading/observation/question/pause/answer/reason."""

    cue_id: str
    kind: str
    text: str = ""
    seconds: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {"cue_id": self.cue_id, "kind": self.kind, "text": self.text, "seconds": self.seconds}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> SemanticCue:
        return cls(
            cue_id=_str(data.get("cue_id")),
            kind=_str(data.get("kind")),
            text=_str(data.get("text")),
            seconds=int(data.get("seconds", 0) or 0),
        )


@dataclass
class PedagogyBeat:
    """One teaching beat. ``literal_text`` keeps source/dialect text apart from explanation."""

    beat_id: str
    stage: str
    role: str
    title: str = ""
    teaching_text: str = ""
    literal_text: str = ""
    source_unit_ids: list[str] = field(default_factory=list)
    duration_seconds: int = 0
    pacing: str = "narration"
    visual_intent: VisualIntent = field(default_factory=VisualIntent)
    cues: list[SemanticCue] = field(default_factory=list)
    evidence_origin: str = "source"
    reasoning_steps: list[str] = field(default_factory=list)
    misconceptions: list[str] = field(default_factory=list)
    practice_states: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "beat_id": self.beat_id,
            "stage": self.stage,
            "role": self.role,
            "title": self.title,
            "teaching_text": self.teaching_text,
            "literal_text": self.literal_text,
            "source_unit_ids": list(self.source_unit_ids),
            "duration_seconds": self.duration_seconds,
            "pacing": self.pacing,
            "visual_intent": self.visual_intent.to_dict(),
            "cues": [c.to_dict() for c in self.cues],
            "evidence_origin": self.evidence_origin,
        }
        if self.reasoning_steps:
            out["reasoning_steps"] = list(self.reasoning_steps)
        if self.misconceptions:
            out["misconceptions"] = list(self.misconceptions)
        if self.practice_states:
            out["practice_states"] = json.loads(json.dumps(self.practice_states, ensure_ascii=False, sort_keys=True))
        return out

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PedagogyBeat:
        vi = data.get("visual_intent") or {}
        if not isinstance(vi, Mapping):
            raise PedagogyPlanError("visual_intent must be an object")
        ps_raw = data.get("practice_states") or {}
        practice_states = dict(ps_raw) if isinstance(ps_raw, Mapping) else {}
        return cls(
            beat_id=_str(data.get("beat_id")),
            stage=_str(data.get("stage")),
            role=_str(data.get("role")),
            title=_str(data.get("title")),
            teaching_text=_str(data.get("teaching_text")),
            literal_text=_str(data.get("literal_text")),
            source_unit_ids=_str_list(data.get("source_unit_ids")),
            duration_seconds=int(data.get("duration_seconds", 0) or 0),
            pacing=_str(data.get("pacing", "narration")),
            visual_intent=VisualIntent.from_dict(vi),
            cues=[SemanticCue.from_dict(c) for c in data.get("cues") or []],
            evidence_origin=_str(data.get("evidence_origin", "source")),
            reasoning_steps=_str_list(data.get("reasoning_steps")),
            misconceptions=_str_list(data.get("misconceptions")),
            practice_states=practice_states,
        )


@dataclass
class CoverageEntry:
    """Ledger row for one input source unit."""

    unit_id: str
    status: str
    reason: str = ""
    beat_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"unit_id": self.unit_id, "status": self.status, "reason": self.reason, "beat_ids": list(self.beat_ids)}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CoverageEntry:
        return cls(
            unit_id=_str(data.get("unit_id")),
            status=_str(data.get("status")),
            reason=_str(data.get("reason")),
            beat_ids=_str_list(data.get("beat_ids")),
        )


@dataclass
class PedagogyPlan:
    """Pedagogical plan for one objective (B1 -> B2/B3 contract fields preserved)."""

    objective_id: str
    depth_profile: str = "standard"
    exam_id: str = ""
    class_level: str = ""
    paper: str = ""
    subject: str = ""
    medium: str = ""
    topic_title: str = ""
    source_mode: str = ""
    strategy_id: str = ""
    strategy_version: str = ""
    status: str = "planned"
    provenance_digest: str = ""
    source_unit_ids: list[str] = field(default_factory=list)
    beats: list[PedagogyBeat] = field(default_factory=list)
    coverage: list[CoverageEntry] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    short_complete_note: str = ""
    seed: int | None = None
    schema_version: int = PLAN_SCHEMA_VERSION

    @property
    def total_duration_seconds(self) -> int:
        return sum(b.duration_seconds for b in self.beats)

    def beats_in_stage(self, stage: str) -> list[PedagogyBeat]:
        return [b for b in self.beats if b.stage == stage]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "objective_id": self.objective_id,
            "exam_id": self.exam_id,
            "class_level": self.class_level,
            "paper": self.paper,
            "subject": self.subject,
            "medium": self.medium,
            "topic_title": self.topic_title,
            "source_mode": self.source_mode,
            "depth_profile": self.depth_profile,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "status": self.status,
            "provenance_digest": self.provenance_digest,
            "source_unit_ids": list(self.source_unit_ids),
            "beats": [b.to_dict() for b in self.beats],
            "coverage": [c.to_dict() for c in self.coverage],
            "findings": [f.to_dict() for f in self.findings],
            "short_complete_note": self.short_complete_note,
            "seed": self.seed,
            "total_duration_seconds": self.total_duration_seconds,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True, indent=2)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PedagogyPlan:
        if not isinstance(data, Mapping):
            raise PedagogyPlanError("Plan data must be an object")
        seed = data.get("seed")
        return cls(
            objective_id=_str(data.get("objective_id")),
            depth_profile=_str(data.get("depth_profile", "standard")),
            exam_id=_str(data.get("exam_id")),
            class_level=_str(data.get("class_level")),
            paper=_str(data.get("paper")),
            subject=_str(data.get("subject")),
            medium=_str(data.get("medium")),
            topic_title=_str(data.get("topic_title")),
            source_mode=_str(data.get("source_mode")),
            strategy_id=_str(data.get("strategy_id")),
            strategy_version=_str(data.get("strategy_version")),
            status=_str(data.get("status", "planned")),
            provenance_digest=_str(data.get("provenance_digest")),
            source_unit_ids=_str_list(data.get("source_unit_ids")),
            beats=[PedagogyBeat.from_dict(b) for b in data.get("beats") or []],
            coverage=[CoverageEntry.from_dict(c) for c in data.get("coverage") or []],
            findings=[Finding.from_dict(f) for f in data.get("findings") or []],
            short_complete_note=_str(data.get("short_complete_note")),
            seed=None if seed is None else int(seed),
            schema_version=int(data.get("schema_version", PLAN_SCHEMA_VERSION) or PLAN_SCHEMA_VERSION),
        )

    @classmethod
    def from_json(cls, text: str) -> PedagogyPlan:
        return cls.from_dict(json.loads(text))


def build_coverage_ledger(
    unit_ids: Sequence[str],
    beats: Sequence[PedagogyBeat],
    *,
    omitted: Mapping[str, str] | None = None,
    missing: Mapping[str, str] | None = None,
) -> list[CoverageEntry]:
    """Account for every input unit: covered (referenced by a beat), omitted_with_reason, or missing.

    Units neither referenced nor given an omission/missing reason are recorded as ``missing``
    with an explicit reason so a dropped unit is always visible.
    """
    omitted = omitted or {}
    missing = missing or {}
    refs: dict[str, list[str]] = {u: [] for u in unit_ids}
    for beat in beats:
        for uid in beat.source_unit_ids:
            if uid in refs and beat.beat_id not in refs[uid]:
                refs[uid].append(beat.beat_id)
    ledger: list[CoverageEntry] = []
    for uid in unit_ids:
        if uid in missing:
            ledger.append(CoverageEntry(uid, "missing", missing[uid] or "required source unit unavailable"))
        elif refs[uid]:
            ledger.append(CoverageEntry(uid, "covered", "", list(refs[uid])))
        elif uid in omitted:
            ledger.append(CoverageEntry(uid, "omitted_with_reason", omitted[uid]))
        else:
            ledger.append(CoverageEntry(uid, "missing", "unit not referenced by any beat and no omission reason given"))
    return ledger


def _check_visual(beat: PedagogyBeat, known_units: set[str], out: list[Finding]) -> None:
    vi = beat.visual_intent
    if vi.kind not in VISUAL_KINDS:
        out.append(Finding("visual_kind_unknown", "blocking", f"unknown visual intent kind {vi.kind!r}", beat.beat_id))
    if not vi.purpose.strip():
        out.append(Finding("visual_purpose_missing", "blocking", "visual intent needs a teaching purpose", beat.beat_id))
    if vi.kind == "text_only" and not vi.fallback_reason.strip():
        out.append(
            Finding(
                "visual_fallback_reason_missing",
                "review",
                "text-only beat must record why no visual is needed",
                beat.beat_id,
            )
        )
    if vi.crop_required and vi.kind in ORIGINAL_VISUAL_KINDS:
        out.append(
            Finding(
                "visual_crop_conflict",
                "blocking",
                f"{vi.kind} is an original visual and cannot require a crop",
                beat.beat_id,
            )
        )
    if vi.crop_required and vi.kind == "text_only":
        out.append(Finding("visual_crop_conflict", "blocking", "text-only beat cannot require a crop", beat.beat_id))
    for uid in vi.source_unit_ids:
        if known_units and uid not in known_units:
            out.append(
                Finding(
                    "visual_unknown_unit",
                    "blocking",
                    f"visual intent references unknown unit {uid!r}",
                    beat.beat_id,
                    uid,
                )
            )


def validate_stage_order(beats: Sequence[PedagogyBeat], *, require_all_stages: bool = True) -> list[Finding]:
    """Strict six-stage ordering (non-decreasing stage index) and required stage presence."""
    out: list[Finding] = []
    last = -1
    for beat in beats:
        if beat.stage not in STAGES:
            out.append(Finding("stage_unknown", "blocking", f"unknown stage {beat.stage!r}", beat.beat_id))
            continue
        idx = STAGES.index(beat.stage)
        if idx < last:
            out.append(
                Finding("stage_out_of_order", "blocking", f"stage {beat.stage!r} appears after a later stage", beat.beat_id)
            )
        last = max(last, idx)
    if require_all_stages:
        present = {b.stage for b in beats}
        for stage in STAGES:
            if stage not in present:
                out.append(Finding("stage_missing", "blocking", f"required stage {stage!r} has no beat"))
    if beats and beats[0].stage in STAGES and beats[0].stage != "hook":
        out.append(Finding("stage_hook_not_first", "blocking", "plan must start with the hook stage", beats[0].beat_id))
    if beats and beats[-1].stage in STAGES and beats[-1].stage != "recap":
        out.append(Finding("stage_recap_not_last", "blocking", "plan must end with the recap stage", beats[-1].beat_id))
    return out


def validate_coverage(
    plan: PedagogyPlan,
    *,
    expected_unit_ids: Sequence[str] | None = None,
    allow_missing: bool = False,
    ordered_unit_kinds: Mapping[str, str] | None = None,
) -> list[Finding]:
    """Every input unit accounted for exactly once; no silent drops; ordered units keep source order."""
    out: list[Finding] = []
    expected = list(plan.source_unit_ids if expected_unit_ids is None else expected_unit_ids)
    seen: dict[str, CoverageEntry] = {}
    for entry in plan.coverage:
        if entry.unit_id in seen:
            out.append(Finding("coverage_duplicate", "blocking", f"unit {entry.unit_id!r} listed twice", unit_id=entry.unit_id))
            continue
        seen[entry.unit_id] = entry
        if entry.status not in COVERAGE_STATUSES:
            out.append(Finding("coverage_status_unknown", "blocking", f"unknown status {entry.status!r}", unit_id=entry.unit_id))
        if entry.status == "omitted_with_reason" and not entry.reason.strip():
            out.append(
                Finding(
                    "coverage_omission_reason_missing",
                    "blocking",
                    "omitted unit needs a reason",
                    unit_id=entry.unit_id,
                )
            )
        if entry.status == "missing":
            sev = "review" if allow_missing else "blocking"
            out.append(
                Finding(
                    "coverage_missing",
                    sev,
                    f"unit is missing: {entry.reason or 'no reason recorded'}",
                    unit_id=entry.unit_id,
                )
            )
    for uid in expected:
        if uid not in seen:
            out.append(Finding("coverage_unit_dropped", "blocking", "input unit is not in the coverage ledger", unit_id=uid))
    for uid in seen:
        if uid not in expected:
            out.append(Finding("coverage_unknown_unit", "blocking", "ledger entry is not an input unit", unit_id=uid))
    beat_ids = {b.beat_id for b in plan.beats}
    refs: dict[str, list[str]] = {}
    for beat in plan.beats:
        for uid in beat.source_unit_ids:
            refs.setdefault(uid, []).append(beat.beat_id)
            if uid not in expected:
                out.append(Finding("beat_unknown_unit", "blocking", f"beat references unknown unit {uid!r}", beat.beat_id, uid))
    for uid, entry in seen.items():
        if entry.status == "covered" and uid in expected and uid not in refs:
            out.append(
                Finding(
                    "coverage_covered_unreferenced",
                    "blocking",
                    "unit marked covered but no beat uses it",
                    unit_id=uid,
                )
            )
        for bid in entry.beat_ids:
            if bid not in beat_ids:
                out.append(Finding("coverage_unknown_beat", "blocking", f"ledger references unknown beat {bid!r}", unit_id=uid))
    if ordered_unit_kinds:
        _check_ordered_units(plan, expected, ordered_unit_kinds, out)
    return out


_ORDERED_KINDS = frozenset({"stanza", "line", "passage", "paragraph", "sentence", "step"})


def _check_ordered_units(
    plan: PedagogyPlan, expected: Sequence[str], kinds: Mapping[str, str], out: list[Finding]
) -> None:
    """Ordered units (lines, sentences, steps) must appear in source order.

    Within a beat the referenced units must be in source order. Across beats only first
    occurrences count, so a later stage may legitimately revisit an earlier unit (for example
    a practice question about line 1) without breaking order.
    """
    position = {uid: i for i, uid in enumerate(expected)}

    def ordered(uid: str) -> bool:
        return uid in position and kinds.get(uid, "") in _ORDERED_KINDS

    for beat in plan.beats:
        seq = [position[uid] for uid in beat.source_unit_ids if ordered(uid)]
        if seq != sorted(seq):
            out.append(
                Finding("source_order_violation", "blocking", "ordered units in the beat are not in source order", beat.beat_id)
            )
    seen: set[str] = set()
    last = -1
    last_uid = ""
    for beat in plan.beats:
        for uid in beat.source_unit_ids:
            if not ordered(uid) or uid in seen:
                continue
            seen.add(uid)
            if position[uid] < last:
                out.append(
                    Finding(
                        "source_order_violation",
                        "blocking",
                        f"ordered unit {uid!r} first appears after later unit {last_uid!r}",
                        beat.beat_id,
                        uid,
                    )
                )
            else:
                last, last_uid = position[uid], uid


def validate_budget(plan: PedagogyPlan, profile: DepthProfile | None = None) -> list[Finding]:
    """Total duration, beat count, per-beat duration and per-stage beat budgets."""
    out: list[Finding] = []
    try:
        prof = profile or get_depth_profile(plan.depth_profile)
    except DepthProfileError as exc:
        return [Finding("depth_profile_unknown", "blocking", str(exc))]
    if prof.name != plan.depth_profile:
        out.append(Finding("depth_profile_not_canonical", "review", f"depth profile {plan.depth_profile!r} is an alias"))
    total = plan.total_duration_seconds
    for msg in check_duration(prof, total, short_complete_note=plan.short_complete_note):
        out.append(Finding("duration_out_of_budget", "blocking", msg))
    if total < prof.min_seconds and plan.short_complete_note.strip():
        out.append(Finding("duration_short_complete", "info", f"short complete topic: {plan.short_complete_note}"))
    n = len(plan.beats)
    if not prof.contains_beat_count(n):
        out.append(
            Finding(
                "beat_count_out_of_budget",
                "blocking",
                f"{n} beats outside {prof.name} range {prof.min_beats}-{prof.max_beats}",
            )
        )
    for beat in plan.beats:
        if beat.duration_seconds <= 0:
            out.append(Finding("beat_duration_invalid", "blocking", "beat duration must be positive", beat.beat_id))
        elif beat.duration_seconds < prof.min_beat_seconds:
            out.append(
                Finding(
                    "beat_too_short",
                    "blocking",
                    f"beat {beat.duration_seconds}s below minimum {prof.min_beat_seconds}s",
                    beat.beat_id,
                )
            )
        elif beat.duration_seconds > prof.max_beat_seconds:
            out.append(
                Finding(
                    "beat_too_long",
                    "blocking",
                    f"beat {beat.duration_seconds}s above maximum {prof.max_beat_seconds}s",
                    beat.beat_id,
                )
            )
    for stage in STAGES:
        count = len(plan.beats_in_stage(stage))
        lo, hi = prof.stage_beats[stage]
        if count and not lo <= count <= hi:
            out.append(
                Finding(
                    "stage_beat_count_out_of_budget",
                    "blocking",
                    f"stage {stage!r} has {count} beats, budget {lo}-{hi}",
                )
            )
    return out


def _check_cues(beat: PedagogyBeat, out: list[Finding]) -> None:
    kinds = [c.kind for c in beat.cues]
    for cue in beat.cues:
        if cue.kind not in PACING_KINDS:
            out.append(Finding("cue_kind_unknown", "blocking", f"unknown cue kind {cue.kind!r}", beat.beat_id))
        if cue.seconds < 0:
            out.append(Finding("cue_seconds_invalid", "blocking", "cue seconds cannot be negative", beat.beat_id))
    if "answer" in kinds:
        ai = kinds.index("answer")
        if "question" not in kinds[:ai]:
            out.append(
                Finding(
                    "answer_without_question",
                    "blocking",
                    "answer reveal needs a preceding question cue",
                    beat.beat_id,
                )
            )
        elif "pause" not in kinds[kinds.index("question") : ai]:
            out.append(Finding("answer_without_pause", "blocking", "answer revealed before a thinking pause", beat.beat_id))
        if "reason" not in kinds[ai + 1 :]:
            out.append(Finding("answer_without_reason", "review", "answer needs a following reason/feedback cue", beat.beat_id))
    cue_total = sum(c.seconds for c in beat.cues)
    if beat.cues and cue_total > beat.duration_seconds:
        out.append(
            Finding(
                "cues_exceed_beat",
                "blocking",
                f"cues use {cue_total}s of a {beat.duration_seconds}s beat",
                beat.beat_id,
            )
        )


def validate_plan(
    plan: PedagogyPlan,
    *,
    expected_unit_ids: Sequence[str] | None = None,
    allow_missing: bool = False,
    ordered_unit_kinds: Mapping[str, str] | None = None,
) -> list[Finding]:
    """Full structural validation. Plans with status blocked/not_applicable/not_implemented carry no teaching beats."""
    out: list[Finding] = []
    if plan.status not in PLAN_STATUSES:
        out.append(Finding("plan_status_unknown", "blocking", f"unknown plan status {plan.status!r}"))
    if not plan.objective_id.strip():
        out.append(Finding("objective_id_missing", "blocking", "objective_id is required"))
    ids = [b.beat_id for b in plan.beats]
    if len(ids) != len(set(ids)):
        out.append(Finding("beat_id_duplicate", "blocking", "beat ids must be unique"))
    if plan.status in {"blocked", "not_applicable", "not_implemented"}:
        if plan.beats:
            out.append(Finding("non_planned_has_beats", "blocking", f"{plan.status} plan must not contain teaching beats"))
        if not plan.findings:
            out.append(Finding("non_planned_reason_missing", "blocking", f"{plan.status} plan must record a reason"))
        out.extend(validate_coverage(plan, expected_unit_ids=expected_unit_ids, allow_missing=True))
        return out
    out.extend(validate_stage_order(plan.beats))
    out.extend(validate_budget(plan))
    out.extend(
        validate_coverage(
            plan, expected_unit_ids=expected_unit_ids, allow_missing=allow_missing, ordered_unit_kinds=ordered_unit_kinds
        )
    )
    known = set(plan.source_unit_ids if expected_unit_ids is None else expected_unit_ids)
    for beat in plan.beats:
        if beat.pacing not in PACING_KINDS:
            out.append(Finding("pacing_unknown", "blocking", f"unknown pacing {beat.pacing!r}", beat.beat_id))
        if beat.evidence_origin not in EVIDENCE_ORIGINS:
            out.append(
                Finding(
                    "evidence_origin_unknown",
                    "blocking",
                    f"unknown evidence origin {beat.evidence_origin!r}",
                    beat.beat_id,
                )
            )
        if not (beat.teaching_text.strip() or beat.literal_text.strip()):
            out.append(Finding("beat_empty", "blocking", "beat has no teaching or literal text", beat.beat_id))
        if (
            beat.literal_text.strip()
            and beat.teaching_text.strip()
            and beat.literal_text.strip() == beat.teaching_text.strip()
            and beat.stage in {"concept", "guided_application"}
        ):
            out.append(
                Finding(
                    "bare_source_as_explanation",
                    "review",
                    "explanation repeats the literal source text",
                    beat.beat_id,
                )
            )
        _check_visual(beat, known, out)
        _check_cues(beat, out)
    return out


def is_valid(findings: Iterable[Finding]) -> bool:
    return not any(f.severity == "blocking" for f in findings)


def with_status(plan: PedagogyPlan, status: str) -> PedagogyPlan:
    return replace(plan, status=status)
