"""Sprint 14 (B2): English strategy (vocabulary, grammar patterns, comprehension).

Context -> vocabulary/rule -> contrasting examples -> application. No forced number demos.
Works for English-medium objectives and English-subject objectives in other mediums; the
teaching prompts follow the lesson ``medium`` while source text stays in English as given.
"""

from __future__ import annotations

from vlp.lessons.pedagogy_plan import Finding
from vlp.subject_strategies._language import LanguageRoles, language_specs
from vlp.subject_strategies.base import BaseStrategy, BeatSpec, StrategyInput

ENGLISH_ROLES = LanguageRoles(
    read_purpose="Read the source sentences or passage in order and notice the context.",
    concept_roles=("vocabulary_or_rule", "contrasting_examples", "pattern_in_context"),
    guided_roles=("guided_application", "compare_correct_and_incorrect_usage", "comprehension_with_evidence"),
    misconception="Do not choose a word meaning that does not fit the sentence context.",
    practice_question="Use the rule or context to answer, and give the reason: {unit}",
    practice_answer_hint="answer consistent with the rule and context",
    recap="the rule or meaning, one contrasting example and how to apply it",
    source_visual="annotated_text",
)


class EnglishStrategy(BaseStrategy):
    strategy_id = "english"
    version = "b2.1"

    def build_specs(self, inp: StrategyInput) -> tuple[list[BeatSpec], dict[str, str], list[Finding]]:
        return language_specs(inp, ENGLISH_ROLES)
