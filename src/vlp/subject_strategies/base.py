"""Sprint 14 (B2): subject strategy contract, B1 -> B2 input contract and shared plan builder.

The B1 -> B2 input contract (agreed for post-merge wiring, no dependency on B1 modules)::

    objective_id, exam_id, class_level, paper, subject, medium, topic_title,
    source_mode in {textbook, syllabus, combined, textbookless_iq, not_applicable, blocked},
    source_units: [{unit_id, kind, title, text, page_ref, provenance_digest}],
    provenance_digest, depth_profile in {quick, standard, deep}

Strategies turn that input into a :class:`~vlp.pedagogy_plan.PedagogyPlan`. They are
deterministic and local-only: no network, no AI provider. Content comes only from the
input source units (literal source kept apart from explanation) and from values computed
by bounded deterministic solvers. Nothing is fabricated when the source mode is
``blocked``/``not_applicable`` or when required evidence is missing.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from vlp.lessons.depth_profiles import STAGES, DepthProfile, allocate_stage_seconds, get_depth_profile, normalize_depth_profile
from vlp.lessons.pedagogy_plan import (
    CoverageEntry,
    Finding,
    PedagogyBeat,
    PedagogyPlan,
    SemanticCue,
    VisualIntent,
    build_coverage_ledger,
    is_valid,
    validate_plan,
)

SOURCE_MODES: tuple[str, ...] = ("textbook", "syllabus", "combined", "textbookless_iq", "not_applicable", "blocked")
MEDIA: tuple[str, ...] = ("marathi", "english", "hindi")
TEXTBOOK_UNIT_KINDS = frozenset({"stanza", "line", "passage", "paragraph", "sentence", "chapter"})
SYLLABUS_UNIT_KINDS = frozenset({"syllabus", "syllabus_objective", "objective", "bank", "rule", "concept_bank"})
CONTRACT_FIELDS: tuple[str, ...] = (
    "objective_id",
    "exam_id",
    "class_level",
    "paper",
    "subject",
    "medium",
    "topic_title",
    "source_mode",
    "source_units",
    "provenance_digest",
    "depth_profile",
)


class StrategyError(ValueError):
    """Invalid strategy input."""


class StrategyNotImplementedError(NotImplementedError):
    """Subject has only an explicit NOT_IMPLEMENTED scaffold."""

    def __init__(self, subject: str, strategy_id: str) -> None:
        super().__init__(f"Strategy for subject {subject!r} is NOT_IMPLEMENTED ({strategy_id})")
        self.subject = subject
        self.strategy_id = strategy_id


def _s(value: object) -> str:
    return "" if value is None else str(value).strip()


@dataclass
class SourceUnit:
    """One ordered source/teaching unit from B1."""

    unit_id: str
    kind: str = ""
    title: str = ""
    text: str = ""
    page_ref: str = ""
    provenance_digest: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "unit_id": self.unit_id,
            "kind": self.kind,
            "title": self.title,
            "text": self.text,
            "page_ref": self.page_ref,
            "provenance_digest": self.provenance_digest,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | SourceUnit) -> SourceUnit:
        if isinstance(data, SourceUnit):
            return data
        if not isinstance(data, Mapping):
            raise StrategyError("source unit must be an object")
        return cls(
            unit_id=_s(data.get("unit_id")),
            kind=_s(data.get("kind")).lower(),
            title=_s(data.get("title")),
            text="" if data.get("text") is None else str(data.get("text")),
            page_ref=_s(data.get("page_ref")),
            provenance_digest=_s(data.get("provenance_digest")),
        )


@dataclass
class StrategyInput:
    """B1 -> B2 objective input contract."""

    objective_id: str
    exam_id: str = ""
    class_level: str = ""
    paper: str = ""
    subject: str = ""
    medium: str = ""
    topic_title: str = ""
    source_mode: str = ""
    source_units: list[SourceUnit] = field(default_factory=list)
    provenance_digest: str = ""
    depth_profile: str = "standard"
    # Optional B2 hints outside the agreed contract (kept when present).
    genre: str = ""
    iq_type: str = ""
    seed: int | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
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
        if self.genre:
            data["genre"] = self.genre
        if self.iq_type:
            data["iq_type"] = self.iq_type
        if self.seed is not None:
            data["seed"] = self.seed
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | StrategyInput) -> StrategyInput:
        if isinstance(data, StrategyInput):
            return data
        to_dict = getattr(data, "to_dict", None)
        if not isinstance(data, Mapping) and callable(to_dict):  # dataclass-like B1 object
            data = to_dict()
        if not isinstance(data, Mapping):
            raise StrategyError("strategy input must be a mapping or StrategyInput")
        units_raw = data.get("source_units") or []
        if isinstance(units_raw, str | bytes) or not isinstance(units_raw, Sequence):
            raise StrategyError("source_units must be a list")
        seed = data.get("seed")
        return cls(
            objective_id=_s(data.get("objective_id")),
            exam_id=_s(data.get("exam_id")),
            class_level=_s(data.get("class_level")),
            paper=_s(data.get("paper")),
            subject=_s(data.get("subject")),
            medium=_s(data.get("medium")).lower(),
            topic_title=_s(data.get("topic_title")),
            source_mode=_s(data.get("source_mode")).lower(),
            source_units=[SourceUnit.from_dict(u) for u in units_raw],
            provenance_digest=_s(data.get("provenance_digest")),
            depth_profile=normalize_depth_profile(data.get("depth_profile")),
            genre=_s(data.get("genre")).lower(),
            iq_type=_s(data.get("iq_type")).lower(),
            seed=None if seed is None else int(seed),
        )

    @property
    def unit_ids(self) -> list[str]:
        return [u.unit_id for u in self.source_units]

    def derived_seed(self) -> int:
        if self.seed is not None:
            return self.seed
        basis = "|".join([self.objective_id, self.provenance_digest, self.topic_title])
        return int(hashlib.sha256(basis.encode("utf-8")).hexdigest()[:8], 16)


def coerce_input(data: Mapping[str, Any] | StrategyInput | Any) -> StrategyInput:
    """Accept the contract dict, ``StrategyInput`` or any B1 object exposing ``to_dict()``."""
    return StrategyInput.from_dict(data)


def contract_blockers(inp: StrategyInput) -> list[Finding]:
    """Input-level blockers shared by all strategies."""
    out: list[Finding] = []
    if not inp.objective_id:
        out.append(Finding("objective_id_missing", "blocking", "objective_id is required"))
    if inp.source_mode not in SOURCE_MODES:
        out.append(Finding("source_mode_unknown", "blocking", f"unknown source_mode {inp.source_mode!r}"))
    if inp.medium and inp.medium not in MEDIA:
        out.append(Finding("medium_unknown", "blocking", f"unknown medium {inp.medium!r}; expected marathi/english/hindi"))
    if not inp.medium:
        out.append(Finding("medium_missing", "blocking", "medium is required; no implicit language substitution"))
    ids = inp.unit_ids
    if any(not u for u in ids):
        out.append(Finding("unit_id_missing", "blocking", "every source unit needs a unit_id"))
    if len(ids) != len(set(ids)):
        out.append(Finding("unit_id_duplicate", "blocking", "source unit ids must be unique"))
    return out


# --- Localized teaching phrases (deterministic, medium-aware) ---------------------------------

PHRASES: dict[str, dict[str, str]] = {
    "marathi": {
        "hook": "आज आपण शिकणार आहोत",
        "concept": "संकल्पना समजून घेऊया",
        "guided": "एकत्र सोडवून पाहूया",
        "misconception": "सामान्य चूक",
        "practice": "आता तुमची पाळी, विचार करण्यासाठी वेळ घ्या",
        "recap": "उजळणी",
        "answer": "उत्तर",
        "reason": "कारण",
    },
    "english": {
        "hook": "Today we will learn",
        "concept": "Let us understand the idea",
        "guided": "Let us work through it together",
        "misconception": "Common mistake",
        "practice": "Now your turn; take time to think",
        "recap": "Recap",
        "answer": "Answer",
        "reason": "Reason",
    },
    "hindi": {
        "hook": "आज हम सीखेंगे",
        "concept": "अवधारणा समझते हैं",
        "guided": "आइए साथ मिलकर हल करें",
        "misconception": "सामान्य गलती",
        "practice": "अब आपकी बारी, सोचने के लिए समय लीजिए",
        "recap": "पुनरावृत्ति",
        "answer": "उत्तर",
        "reason": "कारण",
    },
}


def phrases(medium: str) -> dict[str, str]:
    return PHRASES.get(medium, PHRASES["english"])


# --- Beat specification used by strategies ----------------------------------------------------


@dataclass
class BeatSpec:
    """Strategy-level beat description before durations are assigned."""

    stage: str
    role: str
    teaching_text: str = ""
    literal_text: str = ""
    title: str = ""
    source_unit_ids: list[str] = field(default_factory=list)
    pacing: str = "narration"
    visual: VisualIntent | None = None
    cues: list[tuple[str, str, float]] = field(default_factory=list)  # (kind, text, share of beat)
    evidence_origin: str = "source"
    weight: float = 1.0


@dataclass
class StrategyProfileRules:
    """Which optional beats a depth profile adds for a strategy."""

    @staticmethod
    def extra_concept(depth: str) -> int:
        return {"quick": 0, "standard": 1, "deep": 2}[depth]

    @staticmethod
    def extra_guided(depth: str) -> int:
        return {"quick": 0, "standard": 1, "deep": 2}[depth]

    @staticmethod
    def extra_practice(depth: str) -> int:
        return {"quick": 0, "standard": 0, "deep": 1}[depth]


def _split(total: int, weights: Sequence[float]) -> list[int]:
    if not weights:
        return []
    s = sum(weights) or 1.0
    raw = [total * w / s for w in weights]
    vals = [int(r) for r in raw]
    rem = total - sum(vals)
    order = sorted(range(len(weights)), key=lambda i: (-(raw[i] - vals[i]), i))
    for i in order[:rem]:
        vals[i] += 1
    return vals


def assign_durations(specs: Sequence[BeatSpec], profile: DepthProfile) -> list[int]:
    """Distribute the profile target across beats by stage share, clamped to per-beat limits."""
    stage_seconds = allocate_stage_seconds(profile, profile.target_seconds)
    durations = [0] * len(specs)
    for stage in STAGES:
        idx = [i for i, sp in enumerate(specs) if sp.stage == stage]
        if not idx:
            continue
        parts = _split(stage_seconds[stage], [specs[i].weight for i in idx])
        for i, part in zip(idx, parts, strict=True):
            durations[i] = min(max(part, profile.min_beat_seconds), profile.max_beat_seconds)
    return durations


def _cues(spec: BeatSpec, beat_id: str, duration: int) -> list[SemanticCue]:
    if not spec.cues:
        return []
    secs = _split(duration, [c[2] for c in spec.cues])
    return [
        SemanticCue(f"{beat_id}-c{n}", kind, text, sec)
        for n, ((kind, text, _), sec) in enumerate(zip(spec.cues, secs, strict=True), 1)
    ]


def build_plan(
    inp: StrategyInput,
    *,
    strategy_id: str,
    strategy_version: str,
    specs: Sequence[BeatSpec],
    omitted: Mapping[str, str] | None = None,
    missing: Mapping[str, str] | None = None,
    findings: Sequence[Finding] = (),
) -> PedagogyPlan:
    """Assemble beats, assign durations, build the coverage ledger and validate."""
    profile = get_depth_profile(inp.depth_profile)
    durations = assign_durations(specs, profile)
    beats: list[PedagogyBeat] = []
    counters: dict[str, int] = {}
    for spec, dur in zip(specs, durations, strict=True):
        counters[spec.stage] = counters.get(spec.stage, 0) + 1
        beat_id = f"{spec.stage}-{counters[spec.stage]}"
        visual = spec.visual or VisualIntent("structured_text", f"{spec.role} as structured text", list(spec.source_unit_ids))
        beats.append(
            PedagogyBeat(
                beat_id=beat_id,
                stage=spec.stage,
                role=spec.role,
                title=spec.title,
                teaching_text=spec.teaching_text,
                literal_text=spec.literal_text,
                source_unit_ids=list(spec.source_unit_ids),
                duration_seconds=dur,
                pacing=spec.pacing,
                visual_intent=visual,
                cues=_cues(spec, beat_id, dur),
                evidence_origin=spec.evidence_origin,
            )
        )
    ledger = build_coverage_ledger(inp.unit_ids, beats, omitted=omitted, missing=missing)
    plan = PedagogyPlan(
        objective_id=inp.objective_id,
        depth_profile=profile.name,
        exam_id=inp.exam_id,
        class_level=inp.class_level,
        paper=inp.paper,
        subject=inp.subject,
        medium=inp.medium,
        topic_title=inp.topic_title,
        source_mode=inp.source_mode,
        strategy_id=strategy_id,
        strategy_version=strategy_version,
        provenance_digest=inp.provenance_digest,
        source_unit_ids=list(inp.unit_ids),
        beats=beats,
        coverage=ledger,
        findings=list(findings),
        seed=inp.derived_seed(),
    )
    kinds = {u.unit_id: u.kind for u in inp.source_units}
    plan.findings.extend(validate_plan(plan, ordered_unit_kinds=kinds))
    if not is_valid(plan.findings):
        plan.status = "blocked"
    elif any(f.severity == "review" for f in plan.findings):
        plan.status = "needs_review"
    else:
        plan.status = "planned"
    return plan


def non_teaching_plan(
    inp: StrategyInput,
    *,
    strategy_id: str,
    strategy_version: str,
    status: str,
    findings: Sequence[Finding],
    unit_reason: str,
) -> PedagogyPlan:
    """Blocked / not applicable / not implemented plan: no beats, every unit accounted for."""
    try:
        depth = normalize_depth_profile(inp.depth_profile)
    except ValueError:
        depth = str(inp.depth_profile)
    ledger = [CoverageEntry(u, "omitted_with_reason", unit_reason) for u in inp.unit_ids]
    return PedagogyPlan(
        objective_id=inp.objective_id,
        depth_profile=depth,
        exam_id=inp.exam_id,
        class_level=inp.class_level,
        paper=inp.paper,
        subject=inp.subject,
        medium=inp.medium,
        topic_title=inp.topic_title,
        source_mode=inp.source_mode,
        strategy_id=strategy_id,
        strategy_version=strategy_version,
        status=status,
        provenance_digest=inp.provenance_digest,
        source_unit_ids=list(inp.unit_ids),
        beats=[],
        coverage=ledger,
        findings=list(findings),
        seed=inp.seed,
    )


def mode_gate(inp: StrategyInput, strategy_id: str, version: str, *, iq: bool = False) -> PedagogyPlan | None:
    """Handle blocked / not_applicable / contract errors / mode-evidence mismatches.

    Returns a non-teaching plan when the objective must not produce content, else ``None``.
    """
    if inp.source_mode == "blocked":
        return non_teaching_plan(
            inp,
            strategy_id=strategy_id,
            strategy_version=version,
            status="blocked",
            findings=[Finding("source_mode_blocked", "blocking", "B1 resolved this objective as blocked; no content generated")],
            unit_reason="objective blocked by source-mode resolution",
        )
    if inp.source_mode == "not_applicable":
        return non_teaching_plan(
            inp,
            strategy_id=strategy_id,
            strategy_version=version,
            status="not_applicable",
            findings=[Finding("source_mode_not_applicable", "info", "objective is not applicable; no content generated")],
            unit_reason="objective not applicable",
        )
    blockers = contract_blockers(inp)
    if inp.source_mode == "textbookless_iq" and not iq:
        blockers.append(
            Finding("wrong_source_mode", "blocking", "textbookless_iq is only valid for the IQ/reasoning strategy")
        )
    if iq and inp.source_mode == "textbook":
        blockers.append(
            Finding("wrong_source_mode", "review", "IQ objective marked textbook-based; verify textbook requirement")
        )
    if inp.source_mode in {"textbook", "syllabus", "combined", "textbookless_iq"} and not inp.source_units:
        blockers.append(Finding("source_units_missing", "blocking", f"no source units supplied for {inp.source_mode} mode"))
    if inp.source_mode == "textbook":
        for u in inp.source_units:
            if u.kind in SYLLABUS_UNIT_KINDS:
                blockers.append(
                    Finding(
                        "wrong_source_ref",
                        "blocking",
                        f"textbook mode unit {u.unit_id!r} is a {u.kind} unit",
                        unit_id=u.unit_id,
                    )
                )
    if inp.source_mode == "textbookless_iq":
        for u in inp.source_units:
            if u.page_ref:
                blockers.append(
                    Finding(
                        "fabricated_page_ref",
                        "blocking",
                        f"textbookless unit {u.unit_id!r} carries page_ref {u.page_ref!r}",
                        unit_id=u.unit_id,
                    )
                )
    empty = [u.unit_id for u in inp.source_units if not u.text.strip()]
    if blockers:
        return non_teaching_plan(
            inp,
            strategy_id=strategy_id,
            strategy_version=version,
            status="blocked",
            findings=blockers,
            unit_reason="objective blocked before planning",
        )
    if empty and len(empty) == len(inp.source_units):
        return non_teaching_plan(
            inp,
            strategy_id=strategy_id,
            strategy_version=version,
            status="blocked",
            findings=[Finding("source_text_missing", "blocking", "all source units are empty; refusing to invent content")],
            unit_reason="source unit text missing",
        )
    return None


def empty_unit_missing(inp: StrategyInput) -> dict[str, str]:
    """Units with no text are missing evidence (Q132-01: unknown/missing unit blocks qualification)."""
    return {u.unit_id: "source unit has no text" for u in inp.source_units if not u.text.strip()}


def literal(units: Sequence[SourceUnit]) -> str:
    """Join literal source text in source order, unchanged."""
    return "\n".join(u.text for u in units if u.text.strip())


def question_cues(question: str, answer: str, reason: str, medium: str) -> list[tuple[str, str, float]]:
    """Q132-07 semantic order: question -> thinking pause -> answer -> reason."""
    p = phrases(medium)
    return [
        ("question", question, 0.35),
        ("pause", "...", 0.25),
        ("answer", f"{p['answer']}: {answer}", 0.15),
        ("reason", f"{p['reason']}: {reason}", 0.25),
    ]


@runtime_checkable
class SubjectStrategy(Protocol):
    """Strategy contract: ``plan(objective, sources, depth)`` returns a validated pedagogical plan."""

    strategy_id: str
    version: str

    def plan(self, data: Mapping[str, Any] | StrategyInput) -> PedagogyPlan: ...

    def validate(self, plan: PedagogyPlan) -> list[Finding]: ...


class BaseStrategy:
    """Shared behaviour: input coercion, mode gating and plan validation."""

    strategy_id = "base"
    version = "1"
    is_iq = False

    def build_specs(self, inp: StrategyInput) -> tuple[list[BeatSpec], dict[str, str], list[Finding]]:
        """Return (beat specs, omitted units with reasons, strategy findings)."""
        raise NotImplementedError

    def plan(self, data: Mapping[str, Any] | StrategyInput) -> PedagogyPlan:
        inp = coerce_input(data)
        gated = mode_gate(inp, self.strategy_id, self.version, iq=self.is_iq)
        if gated is not None:
            return gated
        specs, omitted, findings = self.build_specs(inp)
        missing = empty_unit_missing(inp)
        for uid in missing:
            omitted.pop(uid, None)
        return build_plan(
            inp,
            strategy_id=self.strategy_id,
            strategy_version=self.version,
            specs=specs,
            omitted=omitted,
            missing=missing,
            findings=findings,
        )

    def validate(self, plan: PedagogyPlan) -> list[Finding]:
        return validate_plan(plan)
