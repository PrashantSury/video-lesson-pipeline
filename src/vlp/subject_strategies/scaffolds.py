"""Sprint 14 (B2): explicit NOT_IMPLEMENTED scaffolds for subjects without a strategy.

Scaffolded subjects never fall back to mathematics or any generic strategy and never
count as qualified coverage (Sprint 14 prompt item 2). Planning returns a visible
``not_implemented`` plan with no teaching beats; ``require_strategy`` raises
:class:`StrategyNotImplementedError` for callers that prefer an exception.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from vlp.lessons.pedagogy_plan import Finding, PedagogyPlan
from vlp.subject_strategies.base import StrategyInput, StrategyNotImplementedError, coerce_input, non_teaching_plan

NOT_IMPLEMENTED = "NOT_IMPLEMENTED"

# Canonical scaffold subjects -> aliases (normalised: lowercase, spaces/hyphens -> underscore).
SCAFFOLD_SUBJECTS: dict[str, tuple[str, ...]] = {
    "hindi": ("hindi", "hindi_language"),
    "environmental_studies": ("environmental_studies", "evs", "environment"),
    "history": ("history",),
    "geography": ("geography",),
    "civics": ("civics",),
    "economics": ("economics",),
    "social_science": ("social_science", "social_studies", "sst"),
    "general_knowledge": ("general_knowledge", "gk"),
    "drawing": ("drawing",),
}


def scaffold_subject(subject: str) -> str | None:
    key = subject.strip().lower().replace("-", "_").replace(" ", "_")
    for canonical, aliases in SCAFFOLD_SUBJECTS.items():
        if key in aliases:
            return canonical
    return None


@dataclass(frozen=True)
class ScaffoldInfo:
    subject: str
    strategy_id: str
    status: str = NOT_IMPLEMENTED
    qualified_coverage: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "subject": self.subject,
            "strategy_id": self.strategy_id,
            "status": self.status,
            "qualified_coverage": self.qualified_coverage,
        }


class ScaffoldStrategy:
    """Placeholder strategy that reports NOT_IMPLEMENTED explicitly."""

    version = "scaffold.1"

    def __init__(self, subject: str) -> None:
        self.subject = subject or "unknown"
        key = self.subject.strip().lower().replace("-", "_").replace(" ", "_") or "unknown"
        self.strategy_id = f"scaffold:{key}"

    @property
    def info(self) -> ScaffoldInfo:
        return ScaffoldInfo(self.subject, self.strategy_id)

    def plan(self, data: Mapping[str, Any] | StrategyInput) -> PedagogyPlan:
        inp = coerce_input(data)
        return non_teaching_plan(
            inp,
            strategy_id=self.strategy_id,
            strategy_version=self.version,
            status="not_implemented",
            findings=[
                Finding(
                    "strategy_not_implemented",
                    "blocking",
                    f"{NOT_IMPLEMENTED}: no approved strategy for subject {inp.subject or self.subject!r}",
                )
            ],
            unit_reason=f"strategy {NOT_IMPLEMENTED} for this subject",
        )

    def validate(self, plan: PedagogyPlan) -> list[Finding]:
        return list(plan.findings)

    def require(self) -> None:
        raise StrategyNotImplementedError(self.subject, self.strategy_id)


def list_scaffolds() -> tuple[ScaffoldInfo, ...]:
    return tuple(ScaffoldStrategy(name).info for name in SCAFFOLD_SUBJECTS)
