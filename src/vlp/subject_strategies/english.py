"""Sprint 14 (B2): English strategy (phonics, vocabulary, grammar patterns, comprehension).

Context -> vocabulary/rule -> contrasting examples -> application. No forced number demos.
Works for English-medium objectives and English-subject objectives in other mediums; the
teaching prompts follow the lesson ``medium`` while source text stays in English as given.
"""

from __future__ import annotations

import re

from vlp.lessons.pedagogy_plan import Finding, VisualIntent
from vlp.subject_strategies._language import LanguageRoles, language_specs
from vlp.subject_strategies.base import BaseStrategy, BeatSpec, StrategyInput, phrases, question_cues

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

_PHONICS_KEYWORDS = ("sound", "phonics", "letter name", "initial sound", "associating the name of a letter")
_PHONICS_EXAMPLES: tuple[tuple[str, str, str], ...] = (
    ("S", "/s/", "Sun"),
    ("B", "/b/", "Ball"),
    ("M", "/m/", "Moon"),
    ("T", "/t/", "Top"),
    ("P", "/p/", "Pen"),
)
_LETTER_WORD_RE = re.compile(r"['\"]([A-Za-z])['\"]\s+(?:and\s+say\s+the\s+word|makes|sound|in)\s+['\"]?([A-Za-z]{2,})", re.I)


def is_phonics_objective(inp: StrategyInput) -> bool:
    blob = " ".join([inp.topic_title] + [u.title + " " + u.text for u in inp.source_units]).lower()
    return any(kw in blob for kw in _PHONICS_KEYWORDS)


def extract_letter_sound_pairs(inp: StrategyInput) -> list[dict[str, str]]:
    """Extract deterministic (letter, sound, word) triples from units, falling back to core phonics examples."""
    pairs: list[dict[str, str]] = []
    seen: set[str] = set()
    for u in inp.source_units:
        for m in _LETTER_WORD_RE.finditer(u.text or ""):
            letter = m.group(1).upper()
            word = m.group(2).strip().capitalize()
            if letter not in seen:
                seen.add(letter)
                pairs.append({"letter": letter, "sound": f"/{letter.lower()}/", "word": word})
    if not pairs:
        for letter, sound, word in _PHONICS_EXAMPLES[:4]:
            pairs.append({"letter": letter, "sound": sound, "word": word})
    return pairs


class EnglishStrategy(BaseStrategy):
    strategy_id = "english"
    version = "b2.2"

    def build_specs(self, inp: StrategyInput) -> tuple[list[BeatSpec], dict[str, str], list[Finding]]:
        if not is_phonics_objective(inp):
            return language_specs(inp, ENGLISH_ROLES)
        p = phrases(inp.medium)
        ids = [u.unit_id for u in inp.source_units if u.text.strip()]
        pairs = extract_letter_sound_pairs(inp)
        pair_summary = "; ".join(f"{pr['letter']} -> {pr['sound']} ({pr['word']})" for pr in pairs)
        practice_pair = pairs[-1]
        specs: list[BeatSpec] = [
            BeatSpec(
                "hook",
                "phonics_hook",
                f"{p['hook']}: {inp.topic_title or 'Letter names and sounds'}.",
                source_unit_ids=ids[:1],
                visual=VisualIntent("classification_cards", "pair each letter with its spoken sound", ids[:1],
                                    semantic={"pairs": pairs}),
                pacing="observation",
                evidence_origin="rule",
            ),
            BeatSpec(
                "concept",
                "letter_sound_mapping",
                f"{p['concept']}: Every letter has a name and a matching spoken sound. {pair_summary}.",
                source_unit_ids=ids,
                visual=VisualIntent("classification_cards", "show letter -> sound -> anchor word cards", ids,
                                    semantic={"pairs": pairs}),
                evidence_origin="rule",
            ),
            BeatSpec(
                "guided_application",
                "guided_phonics_blend",
                f"{p['guided']}: Say the word aloud and isolate its beginning sound: {pair_summary}.",
                source_unit_ids=ids,
                visual=VisualIntent("annotated_text", "highlight initial letter and sound in each word", ids,
                                    semantic={"pairs": pairs}),
                evidence_origin="rule",
            ),
            BeatSpec(
                "misconception",
                "letter_name_vs_sound_trap",
                f"{p['misconception']}: Do not confuse the letter's name with its sound, "
                "or mirror letters like 'b' and 'd'.",
                source_unit_ids=ids,
                visual=VisualIntent("annotated_text", "contrast letter name vs spoken sound", ids,
                                    semantic={"contrast": ["name", "sound", "b vs d"]}),
                evidence_origin="rule",
            ),
            BeatSpec(
                "practice",
                "phonics_practice",
                f"{p['practice']}: Which sound begins the word '{practice_pair['word']}'?",
                source_unit_ids=ids[:1],
                visual=VisualIntent("question_options", "independent letter-sound check with thinking pause", ids[:1],
                                    semantic={"target_word": practice_pair["word"], "answer_sound": practice_pair["sound"]}),
                cues=question_cues(
                    f"Which sound begins '{practice_pair['word']}'?",
                    practice_pair["sound"],
                    f"Listen to the first sound of {practice_pair['word']}.",
                    inp.medium,
                ),
                pacing="question",
                evidence_origin="rule",
            ),
            BeatSpec(
                "recap",
                "phonics_recap",
                f"{p['recap']}: Match the letter shape to its spoken beginning sound ({pair_summary}).",
                source_unit_ids=ids,
                visual=VisualIntent("recap_points", "recap letter-sound pairs", ids, semantic={"pairs": pairs}),
                evidence_origin="rule",
            ),
        ]
        return specs, {}, []
