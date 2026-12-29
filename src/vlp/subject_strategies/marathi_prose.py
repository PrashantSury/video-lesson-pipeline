"""Sprint 14 (B2): Marathi prose / reading-comprehension strategy.

Read the complete passage in order -> events/characters/context -> cause and meaning ->
evidence-based comprehension questions (Q132-02).
"""

from __future__ import annotations

from vlp.lessons.pedagogy_plan import Finding
from vlp.subject_strategies._language import LanguageRoles, language_specs
from vlp.subject_strategies.base import BaseStrategy, BeatSpec, StrategyInput

PROSE_ROLES = LanguageRoles(
    read_purpose="उतारा/परिच्छेद क्रमाने पूर्ण वाचा; वाक्ये अर्धवट तोडू नका",
    concept_roles=("vocabulary_in_context", "events_and_characters", "context_and_setting"),
    guided_roles=("cause_and_meaning", "evidence_based_interpretation", "inference_from_passage"),
    misconception="उताऱ्यात नसलेली माहिती गृहीत धरू नका; उत्तरासाठी उताऱ्यातील पुरावा द्या",
    practice_question="या भागात असे का घडले? उताऱ्यातील पुराव्यासह उत्तर द्या: {unit}",
    practice_answer_hint="answer supported by passage evidence",
    recap="उताऱ्यातील मुख्य घटना, कारणे आणि शिकवण",
    source_visual="source_excerpt",
)


class MarathiProseStrategy(BaseStrategy):
    strategy_id = "marathi_prose"
    version = "b2.1"

    def build_specs(self, inp: StrategyInput) -> tuple[list[BeatSpec], dict[str, str], list[Finding]]:
        return language_specs(inp, PROSE_ROLES)
