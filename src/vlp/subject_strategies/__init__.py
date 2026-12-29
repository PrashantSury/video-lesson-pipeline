"""Sprint 14 (B2): subject strategy registry and dispatcher.

``resolve_strategy(subject, ...)`` selects an independent strategy by subject (and genre
for Marathi poetry vs prose), never by exam name, and never substitutes mathematics or a
default for unknown subjects: those resolve to an explicit NOT_IMPLEMENTED scaffold.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from vlp.lessons.pedagogy_plan import PedagogyPlan
from vlp.subject_strategies.base import (
    CONTRACT_FIELDS,
    SOURCE_MODES,
    BaseStrategy,
    SourceUnit,
    StrategyError,
    StrategyInput,
    StrategyNotImplementedError,
    SubjectStrategy,
    coerce_input,
)
from vlp.subject_strategies.english import EnglishStrategy
from vlp.subject_strategies.iq import IQStrategy
from vlp.subject_strategies.marathi_poetry import MarathiPoetryStrategy
from vlp.subject_strategies.marathi_prose import MarathiProseStrategy
from vlp.subject_strategies.mathematics import MathematicsStrategy
from vlp.subject_strategies.scaffolds import (
    NOT_IMPLEMENTED,
    SCAFFOLD_SUBJECTS,
    ScaffoldInfo,
    ScaffoldStrategy,
    list_scaffolds,
    scaffold_subject,
)
from vlp.subject_strategies.science import ScienceStrategy

STRATEGIES: dict[str, BaseStrategy] = {
    s.strategy_id: s
    for s in (
        MathematicsStrategy(),
        MarathiPoetryStrategy(),
        MarathiProseStrategy(),
        EnglishStrategy(),
        ScienceStrategy(),
        IQStrategy(),
    )
}

_SUBJECT_ALIASES: dict[str, str] = {
    "mathematics": "mathematics",
    "maths": "mathematics",
    "math": "mathematics",
    "arithmetic": "mathematics",
    "गणित": "mathematics",
    "marathi": "marathi",
    "मराठी": "marathi",
    "marathi_poetry": "marathi_poetry",
    "marathi_prose": "marathi_prose",
    "english": "english",
    "science": "science",
    "general_science": "science",
    "विज्ञान": "science",
    "iq": "iq",
    "intelligence": "iq",
    "mental_ability": "iq",
    "mental_ability_test": "iq",
    "reasoning": "iq",
    "बुद्धिमापन": "iq",
}

_POETRY_KINDS = frozenset({"stanza", "line", "poem", "verse", "refrain"})
_PROSE_KINDS = frozenset({"passage", "paragraph", "sentence", "story", "prose"})
_POETRY_WORDS = ("poetry", "poem", "कविता", "पद्य", "गीत", "अभंग", "श्लोक")
_PROSE_WORDS = (
    "prose", "passage", "story", "vocabulary", "grammar", "antonym", "synonym",
    "comprehension", "idiom", "proverb", "word", "sentence", "punctuation",
    "गद्य", "उतारा", "गोष्ट", "कथा", "आकलन", "संवाद", "जाहिरात", "बातमी",
    "शब्द", "विरुद्धार्थी", "समानार्थी", "व्याकरण", "म्हणी", "वाक्प्रचार",
    "अलंकार", "काळ", "लिंग", "वचन", "विरामचिन्ह", "शुद्धलेखन", "वाक्य", "अक्षर",
)


def _norm(value: str) -> str:
    return value.strip().lower().replace("-", "_").replace(" ", "_")


def resolve_marathi_genre(inp: StrategyInput) -> str:
    """Return ``poetry``, ``prose`` or ``""`` when the genre cannot be determined."""
    subject = _norm(inp.subject)
    if subject in {"marathi_poetry", "marathi_prose"}:
        return subject.split("_", 1)[1]
    genre = _norm(inp.genre)
    if genre in {"poetry", "poem"}:
        return "poetry"
    if genre in {"prose", "passage", "story"}:
        return "prose"
    kinds = {u.kind for u in inp.source_units}
    poetry = bool(kinds & _POETRY_KINDS)
    prose = bool(kinds & _PROSE_KINDS)
    if poetry != prose:
        return "poetry" if poetry else "prose"
    title = inp.topic_title.lower()
    t_poetry = any(w in title for w in _POETRY_WORDS)
    t_prose = any(w in title for w in _PROSE_WORDS)
    if t_poetry != t_prose:
        return "poetry" if t_poetry else "prose"
    return ""


def resolve_strategy(data: Mapping[str, Any] | StrategyInput) -> BaseStrategy | ScaffoldStrategy:
    """Pick the strategy for an objective. Unknown subjects get a NOT_IMPLEMENTED scaffold."""
    inp = coerce_input(data)
    key = _SUBJECT_ALIASES.get(_norm(inp.subject))
    if key == "marathi":
        genre = resolve_marathi_genre(inp)
        if genre == "poetry":
            return STRATEGIES["marathi_poetry"]
        if genre == "prose":
            return STRATEGIES["marathi_prose"]
        return ScaffoldStrategy("marathi_unknown_genre")
    if key in STRATEGIES:
        return STRATEGIES[key]
    return ScaffoldStrategy(scaffold_subject(inp.subject) or inp.subject or "unknown")


def plan_objective(data: Mapping[str, Any] | StrategyInput) -> PedagogyPlan:
    """B1 -> B2 entry point: contract input in, validated ``PedagogyPlan`` out."""
    return resolve_strategy(data).plan(data)


def require_strategy(data: Mapping[str, Any] | StrategyInput) -> BaseStrategy:
    """Like ``resolve_strategy`` but raises ``StrategyNotImplementedError`` for scaffolds."""
    strategy = resolve_strategy(data)
    if isinstance(strategy, ScaffoldStrategy):
        strategy.require()
        raise AssertionError("unreachable")
    return strategy


def list_strategies() -> tuple[str, ...]:
    return tuple(STRATEGIES)


__all__ = [
    "CONTRACT_FIELDS",
    "NOT_IMPLEMENTED",
    "SCAFFOLD_SUBJECTS",
    "SOURCE_MODES",
    "STRATEGIES",
    "BaseStrategy",
    "EnglishStrategy",
    "IQStrategy",
    "MarathiPoetryStrategy",
    "MarathiProseStrategy",
    "MathematicsStrategy",
    "ScaffoldInfo",
    "ScaffoldStrategy",
    "ScienceStrategy",
    "SourceUnit",
    "StrategyError",
    "StrategyInput",
    "StrategyNotImplementedError",
    "SubjectStrategy",
    "coerce_input",
    "list_scaffolds",
    "list_strategies",
    "plan_objective",
    "require_strategy",
    "resolve_marathi_genre",
    "resolve_strategy",
]
