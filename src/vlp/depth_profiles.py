"""Sprint 14 (B3): content-depth profiles for pedagogical planning.

Quick (3-5 min), Standard (5-8 min) and Deep (8-12 min) budgets from
docs/vlp-2.0/04-functional-requirements.md (FR-03/FR-21). Ranges are guidance,
never padding targets: a short but complete topic may stay below the minimum when
it carries an honest note.

This module is deterministic, local-only and independent of any AI provider. It
does not change legacy ``duration_180_420s`` QA; profile-aware checks apply only
to opted-in lessons that name a depth profile.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

STAGES: tuple[str, ...] = ("hook", "concept", "guided_application", "misconception", "practice", "recap")
DEPTH_PROFILE_NAMES: tuple[str, ...] = ("quick", "standard", "deep")
DEFAULT_DEPTH_PROFILE = "standard"
LEGACY_DURATION_RANGE_SECONDS: tuple[int, int] = (180, 420)

# Per-stage share of the lesson duration. Deterministic guidance, sums to 1.0.
STAGE_SHARES: dict[str, float] = {
    "hook": 0.10,
    "concept": 0.25,
    "guided_application": 0.25,
    "misconception": 0.12,
    "practice": 0.18,
    "recap": 0.10,
}

_ALIASES = {
    "quick": "quick",
    "quick_revision": "quick",
    "standard": "standard",
    "standard_learning": "standard",
    "deep": "deep",
    "detailed": "deep",
    "detailed_learning": "deep",
}


class DepthProfileError(ValueError):
    """Unknown or malformed depth profile selection."""


@dataclass(frozen=True)
class StageBudget:
    """Pacing budget for one pedagogical stage inside a depth profile."""

    stage: str
    min_beats: int
    max_beats: int
    share: float
    min_seconds: int
    target_seconds: int
    max_seconds: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "min_beats": self.min_beats,
            "max_beats": self.max_beats,
            "share": self.share,
            "min_seconds": self.min_seconds,
            "target_seconds": self.target_seconds,
            "max_seconds": self.max_seconds,
        }


@dataclass(frozen=True)
class DepthProfile:
    """Duration, beat-count and per-stage pacing budgets for one depth profile."""

    name: str
    label: str
    min_seconds: int
    target_seconds: int
    max_seconds: int
    min_beats: int
    max_beats: int
    min_beat_seconds: int
    max_beat_seconds: int
    stage_beats: dict[str, tuple[int, int]]
    description: str

    def stage_budget(self, stage: str) -> StageBudget:
        if stage not in STAGES:
            raise DepthProfileError(f"Unknown pedagogical stage: {stage!r}")
        share = STAGE_SHARES[stage]
        lo, hi = self.stage_beats[stage]
        return StageBudget(
            stage=stage,
            min_beats=lo,
            max_beats=hi,
            share=share,
            min_seconds=round(self.min_seconds * share),
            target_seconds=round(self.target_seconds * share),
            max_seconds=round(self.max_seconds * share),
        )

    def stage_budgets(self) -> tuple[StageBudget, ...]:
        return tuple(self.stage_budget(stage) for stage in STAGES)

    def contains_duration(self, seconds: float) -> bool:
        return self.min_seconds <= seconds <= self.max_seconds

    def contains_beat_count(self, count: int) -> bool:
        return self.min_beats <= count <= self.max_beats

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "min_seconds": self.min_seconds,
            "target_seconds": self.target_seconds,
            "max_seconds": self.max_seconds,
            "min_beats": self.min_beats,
            "max_beats": self.max_beats,
            "min_beat_seconds": self.min_beat_seconds,
            "max_beat_seconds": self.max_beat_seconds,
            "stages": [b.to_dict() for b in self.stage_budgets()],
            "description": self.description,
        }


_PROFILES: dict[str, DepthProfile] = {
    "quick": DepthProfile(
        name="quick",
        label="Quick Revision",
        min_seconds=180,
        target_seconds=240,
        max_seconds=300,
        min_beats=6,
        max_beats=8,
        min_beat_seconds=10,
        max_beat_seconds=75,
        stage_beats={
            "hook": (1, 1),
            "concept": (1, 2),
            "guided_application": (1, 2),
            "misconception": (1, 1),
            "practice": (1, 1),
            "recap": (1, 1),
        },
        description="Key ideas, relevant recall/application, recap",
    ),
    "standard": DepthProfile(
        name="standard",
        label="Standard Learning",
        min_seconds=300,
        target_seconds=390,
        max_seconds=480,
        min_beats=7,
        max_beats=12,
        min_beat_seconds=10,
        max_beat_seconds=90,
        stage_beats={
            "hook": (1, 2),
            "concept": (1, 3),
            "guided_application": (1, 3),
            "misconception": (1, 2),
            "practice": (1, 2),
            "recap": (1, 1),
        },
        description="Explanation, subject-appropriate illustration, practice/recap",
    ),
    "deep": DepthProfile(
        name="deep",
        label="Detailed Learning",
        min_seconds=480,
        target_seconds=600,
        max_seconds=720,
        min_beats=9,
        max_beats=18,
        min_beat_seconds=10,
        max_beat_seconds=120,
        stage_beats={
            "hook": (1, 2),
            "concept": (2, 4),
            "guided_application": (2, 5),
            "misconception": (1, 2),
            "practice": (1, 3),
            "recap": (1, 2),
        },
        description="Prerequisites, deeper explanation, varied demonstrations and practice",
    ),
}


def normalize_depth_profile(name: object) -> str:
    """Return the canonical profile name; ``None``/empty means the Standard default."""
    if name is None:
        return DEFAULT_DEPTH_PROFILE
    if not isinstance(name, str):
        raise DepthProfileError(f"Depth profile must be a string, got {type(name).__name__}")
    key = name.strip().lower().replace("-", "_").replace(" ", "_")
    if not key:
        return DEFAULT_DEPTH_PROFILE
    if key not in _ALIASES:
        raise DepthProfileError(f"Unknown depth profile {name!r}; expected one of {', '.join(DEPTH_PROFILE_NAMES)}")
    return _ALIASES[key]


def validate_depth_profile(name: object) -> str:
    """Validate a profile selection and return its canonical name (raises ``DepthProfileError``)."""
    return normalize_depth_profile(name)


def get_depth_profile(name: object = None) -> DepthProfile:
    """Look up a depth profile by name or alias (``None`` -> Standard)."""
    return _PROFILES[normalize_depth_profile(name)]


def list_depth_profiles() -> tuple[DepthProfile, ...]:
    """All profiles in increasing depth order."""
    return tuple(_PROFILES[name] for name in DEPTH_PROFILE_NAMES)


def profile_for_duration(seconds: float) -> tuple[str, ...]:
    """Names of profiles whose duration range contains ``seconds`` (boundaries inclusive)."""
    return tuple(p.name for p in list_depth_profiles() if p.contains_duration(seconds))


def check_duration(
    profile: DepthProfile | str,
    seconds: float,
    *,
    short_complete_note: str = "",
) -> list[str]:
    """Profile-aware duration findings (empty list means within budget).

    Below the minimum is accepted only with a non-empty honest ``short_complete_note``;
    above the maximum is always flagged. Nothing here pads or truncates content.
    """
    prof = profile if isinstance(profile, DepthProfile) else get_depth_profile(profile)
    issues: list[str] = []
    if seconds > prof.max_seconds:
        issues.append(f"duration {seconds:g}s exceeds {prof.name} maximum {prof.max_seconds}s")
    elif seconds < prof.min_seconds and not short_complete_note.strip():
        issues.append(
            f"duration {seconds:g}s is below {prof.name} minimum {prof.min_seconds}s without a short-complete note"
        )
    return issues


def allocate_stage_seconds(profile: DepthProfile | str, total_seconds: int | None = None) -> dict[str, int]:
    """Split a total duration across the six stages by share; the sum equals the total exactly."""
    prof = profile if isinstance(profile, DepthProfile) else get_depth_profile(profile)
    total = prof.target_seconds if total_seconds is None else int(total_seconds)
    if total < 0:
        raise DepthProfileError("Total seconds cannot be negative")
    raw = {stage: total * STAGE_SHARES[stage] for stage in STAGES}
    alloc = {stage: int(raw[stage]) for stage in STAGES}
    remainder = total - sum(alloc.values())
    order = sorted(STAGES, key=lambda s: (-(raw[s] - alloc[s]), STAGES.index(s)))
    for stage in order[:remainder]:
        alloc[stage] += 1
    return alloc


def profile_from_mapping(data: Mapping[str, Any]) -> str:
    """Read ``depth_profile`` from a B1 input mapping (absent/empty -> Standard)."""
    return normalize_depth_profile(data.get("depth_profile"))

_COMPLEXITY_FACTORS: dict[str, float] = {
    "low": -0.10,
    "medium": 0.0,
    "high": 0.12,
}

_DEPTH_DURATION_SHIFTS: dict[str, float] = {
    "quick": -0.15,
    "standard": 0.0,
    "deep": 0.15,
    "concept_only": -0.10,
    "practice_heavy": 0.10,
}


def duration_budget_for_syllabus_weight(
    unit_weight_pct: float,
    subtopic_weight_pct: float | None = None,
    *,
    concept_complexity: str = "medium",
    depth_profile: str | None = None,
    source_length_lines: int = 0,
    worked_examples_count: int = 0,
    assessment_items_count: int = 0,
) -> dict[str, Any]:
    """Compute an honest adaptive duration budget (typically 3-6 min / 180-360s).

    May exceed 6 minutes (up to 12 min / 720s) when educationally justified by explicit
    ``deep`` depth, lengthy source material (passages/poems/dialogues), multiple worked
    demonstrations, or additional independent practice/assessment items.

    - Uses verified subtopic_weight_pct when present; never fabricates one when None.
    - Higher syllabus weight, complexity, depth, or content scope gets more time honestly.
    - Lower weight or quick depth stays concise without padding (no_padding=True).
    """
    if unit_weight_pct < 0 or unit_weight_pct > 100:
        raise DepthProfileError(f"Invalid syllabus unit weight: {unit_weight_pct!r}")
    if subtopic_weight_pct is not None and (subtopic_weight_pct < 0 or subtopic_weight_pct > 100):
        raise DepthProfileError(f"Invalid syllabus sub-topic weight: {subtopic_weight_pct!r}")
    complexity_key = str(concept_complexity or "medium").strip().lower()
    if complexity_key not in _COMPLEXITY_FACTORS:
        raise DepthProfileError(
            f"Unknown concept_complexity {concept_complexity!r}; expected one of {', '.join(_COMPLEXITY_FACTORS)}"
        )

    unit_ratio = min(float(unit_weight_pct), 40.0) / 40.0
    base_seconds = 180.0 + unit_ratio * 180.0

    # When a verified sub-topic weight is supplied, blend a bounded adjustment around the unit base
    # so higher-weight sub-topics within the same unit get more time without fabricating weights.
    weight_basis = "unit_weight"
    if subtopic_weight_pct is not None:
        weight_basis = "verified_subtopic_weight"
        sub_ratio = min(float(subtopic_weight_pct), 15.0) / 15.0
        base_seconds += (sub_ratio - 0.35) * 30.0

    complexity_shift = _COMPLEXITY_FACTORS[complexity_key]
    explicit_profile = normalize_depth_profile(depth_profile) if depth_profile is not None else None
    depth_shift = _DEPTH_DURATION_SHIFTS.get(explicit_profile, 0.0) if explicit_profile else 0.0

    adjusted = base_seconds * (1.0 + complexity_shift + depth_shift)

    # Justified adaptive extensions for rich content (never used as filler padding).
    reasons: list[str] = []
    extra_seconds = 0.0
    src_lines = max(0, int(source_length_lines or 0))
    if src_lines > 0:
        extra_seconds += min(120.0, src_lines * 8.0)
        reasons.append(f"source_material({src_lines}_lines)")
    ex_count = max(0, int(worked_examples_count or 0))
    if ex_count > 3:
        extra_seconds += min(90.0, (ex_count - 3) * 20.0)
        reasons.append(f"worked_examples({ex_count})")
    asmt_count = max(0, int(assessment_items_count or 0))
    if asmt_count > 2:
        extra_seconds += min(150.0, (asmt_count - 2) * 35.0)
        reasons.append(f"assessment_practice({asmt_count}_items)")
    if explicit_profile == "deep":
        reasons.append("deep_profile")
    elif complexity_key == "high":
        reasons.append("high_complexity")

    allow_over_six = bool(extra_seconds > 0 or explicit_profile == "deep")
    cap_seconds = 720 if allow_over_six else 360
    target_seconds = max(180, min(cap_seconds, round(adjusted + extra_seconds)))
    min_seconds = max(120, target_seconds - 45)
    max_cap = 720 if (allow_over_six or target_seconds > 360) else 360
    max_seconds = min(max_cap, target_seconds + (60 if allow_over_six else 30))
    exceeds_six = target_seconds > 360
    profile_name = explicit_profile or (
        "deep" if target_seconds > 420 else ("quick" if target_seconds <= 220 else "standard")
    )
    justification = (
        "Adaptive duration extended beyond 6 minutes for: " + ", ".join(reasons)
        if exceeds_six and reasons
        else ("Within standard 3-6 minute range." if 180 <= target_seconds <= 360 else "Short complete concept.")
    )
    return {
        "unit_weight_pct": float(unit_weight_pct),
        "subtopic_weight_pct": float(subtopic_weight_pct) if subtopic_weight_pct is not None else None,
        "weight_basis": weight_basis,
        "concept_complexity": complexity_key,
        "target_seconds": target_seconds,
        "min_seconds": min_seconds,
        "max_seconds": max_seconds,
        "target_minutes": round(target_seconds / 60.0, 2),
        "depth_profile": profile_name,
        "exceeds_six_minutes_justified": exceeds_six,
        "duration_justification": justification,
        "no_padding": True,
        "allow_short_without_padding": True,
    }
