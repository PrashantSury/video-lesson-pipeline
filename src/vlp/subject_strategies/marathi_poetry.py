"""Sprint 14 (B2): Marathi poetry strategy.

Read the complete stanza/lines in order -> vocabulary -> contextual meaning -> imagery ->
inference. Dialect/literal text is preserved exactly; paraphrase stays separate (Q132-01/02).
"""

from __future__ import annotations

from vlp.lessons.pedagogy_plan import Finding
from vlp.subject_strategies._language import LanguageRoles, language_specs
from vlp.subject_strategies.base import BaseStrategy, BeatSpec, StrategyInput

POETRY_ROLES = LanguageRoles(
    read_purpose="कविता/stanza च्या सर्व ओळी क्रमाने वाचा; मूळ शब्द आणि बोली जशीच्या तशी ठेवा",
    concept_roles=("vocabulary_in_context", "line_meaning", "stanza_meaning"),
    guided_roles=("contextual_imagery", "guided_interpretation", "inference_from_lines"),
    misconception="बोलीभाषेतील शब्द प्रमाण मराठीत बदलून अर्थ लावू नका; ओळींचा क्रम बदलू नका",
    practice_question="या ओळींत कवीला काय सांगायचे आहे? ओळीतील पुरावा देऊन उत्तर लिहा: {unit}",
    practice_answer_hint="source-supported interpretation",
    recap="कवितेचा भावार्थ, महत्त्वाचे शब्द आणि ओळींचा क्रम",
    source_visual="source_excerpt",
)


class MarathiPoetryStrategy(BaseStrategy):
    strategy_id = "marathi_poetry"
    version = "b2.1"

    def build_specs(self, inp: StrategyInput) -> tuple[list[BeatSpec], dict[str, str], list[Finding]]:
        return language_specs(inp, POETRY_ROLES)
