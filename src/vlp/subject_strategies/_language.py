"""Shared deterministic planning for language strategies (Marathi poetry/prose, English).

Literal source/dialect text is kept in ``literal_text`` and never rewritten; explanations are
separate teaching text. Ordered units are grouped into contiguous beats so source order is
preserved (Q132-01). Extra beats for Standard/Deep come from additional source units when
available, otherwise from distinct teaching roles over the same units; nothing is padded
with repeated text.
"""

from __future__ import annotations

from dataclasses import dataclass

from vlp.lessons.pedagogy_plan import Finding, VisualIntent
from vlp.subject_strategies.base import BeatSpec, SourceUnit, StrategyInput, literal, phrases

_SENTENCE_END = (".", "?", "!", "|", "||", "।", "॥", ":", ";", "\"", "'", ")", "-", "—", ",")


def group_ordered(units: list[SourceUnit], n: int) -> list[list[SourceUnit]]:
    if not units:
        return []
    n = max(1, min(n, len(units)))
    size, extra = divmod(len(units), n)
    out: list[list[SourceUnit]] = []
    i = 0
    for k in range(n):
        take = size + (1 if k < extra else 0)
        out.append(units[i : i + take])
        i += take
    return out


def mid_sentence_findings(units: list[SourceUnit]) -> list[Finding]:
    """Flag sentence/paragraph units that end mid-sentence (possible OCR/extraction split)."""
    out: list[Finding] = []
    for i, u in enumerate(units):
        text = u.text.rstrip()
        if u.kind in {"sentence", "paragraph", "passage"} and text and not text.endswith(_SENTENCE_END):
            more = " and continues in the next unit" if i + 1 < len(units) else ""
            out.append(
                Finding(
                    "mid_sentence_extraction",
                    "review",
                    f"unit {u.unit_id!r} ends without sentence punctuation{more}; check extraction boundaries",
                    unit_id=u.unit_id,
                )
            )
    return out


@dataclass(frozen=True)
class LanguageRoles:
    """Subject-specific teaching role names and wording."""

    read_purpose: str
    concept_roles: tuple[str, ...]
    guided_roles: tuple[str, ...]
    misconception: str
    practice_question: str
    practice_answer_hint: str
    recap: str
    source_visual: str  # visual kind for reading the literal source
    recall_only_ok: bool = False


def language_specs(inp: StrategyInput, roles: LanguageRoles) -> tuple[list[BeatSpec], dict[str, str], list[Finding]]:
    p = phrases(inp.medium)
    units = [u for u in inp.source_units if u.text.strip()]
    ids = [u.unit_id for u in units]
    findings = mid_sentence_findings(units)
    depth = inp.depth_profile
    title = inp.topic_title or (units[0].title if units else "")
    full_literal = literal(units)
    specs: list[BeatSpec] = [
        BeatSpec(
            "hook",
            "context_hook",
            f"{p['hook']}: {title}",
            source_unit_ids=ids[:1],
            visual=VisualIntent("structured_text", "introduce the text and a guiding question", ids[:1]),
            pacing="question",
        ),
        BeatSpec(
            "concept",
            "read_literal_source",
            f"{p['concept']}: {roles.read_purpose}",
            literal_text=full_literal,
            source_unit_ids=ids,
            visual=VisualIntent(
                roles.source_visual,
                "show the complete source text in order",
                ids,
                crop_required=inp.source_mode in {"textbook", "combined"} and roles.source_visual == "source_excerpt",
                fallback_reason="" if inp.source_mode in {"textbook", "combined"} else "no textbook source; use supplied text",
            ),
            cues=[("reading", full_literal, 1.0)],
            pacing="reading",
        ),
    ]
    extra_concept = {"quick": 0, "standard": 1, "deep": 2}[depth]
    concept_groups = group_ordered(units, 1 + extra_concept) if len(units) > 1 else [units] * (1 + extra_concept)
    for n, group in enumerate(concept_groups):
        gids = [u.unit_id for u in group]
        role = roles.concept_roles[min(n, len(roles.concept_roles) - 1)]
        specs.append(
            BeatSpec(
                "concept",
                role,
                f"{role.replace('_', ' ')}: " + " ".join(f"[{u.title or u.unit_id}] {u.text}" for u in group),
                literal_text=literal(group),
                source_unit_ids=gids,
                visual=VisualIntent("phrase_highlight", f"highlight phrases for {role.replace('_', ' ')}", gids),
            )
        )
    extra_guided = {"quick": 0, "standard": 1, "deep": 2}[depth]
    guided_count = 1 + extra_guided
    for n in range(guided_count):
        group = group_ordered(units, guided_count)[min(n, len(units) - 1)] if units else []
        gids = [u.unit_id for u in group]
        role = roles.guided_roles[min(n, len(roles.guided_roles) - 1)]
        specs.append(
            BeatSpec(
                "guided_application",
                role,
                f"{p['guided']} ({role.replace('_', ' ')}): " + " ".join(u.text for u in group),
                literal_text=literal(group),
                source_unit_ids=gids,
                visual=VisualIntent("annotated_text", f"guided {role.replace('_', ' ')} with textual evidence", gids),
                pacing="observation",
            )
        )
    specs.append(
        BeatSpec(
            "misconception",
            "common_misreading",
            f"{p['misconception']}: {roles.misconception}",
            source_unit_ids=ids,
            visual=VisualIntent("phrase_highlight", "contrast the misreading with the source phrase", ids),
        )
    )
    practice_count = 1 + (1 if depth == "deep" else 0)
    for n in range(practice_count):
        target = units[min(n, len(units) - 1)] if units else None
        tid = [target.unit_id] if target else []
        q = roles.practice_question.format(unit=(target.text if target else title))
        specs.append(
            BeatSpec(
                "practice",
                "comprehension_practice" if n == 0 else "application_practice",
                f"{p['practice']}: {q}",
                source_unit_ids=tid,
                visual=VisualIntent("question_options", "question, thinking pause, answer with textual evidence", tid),
                cues=[
                    ("question", q, 0.35),
                    ("pause", "...", 0.25),
                    ("answer", f"{p['answer']}: {roles.practice_answer_hint}", 0.15),
                    ("reason", f"{p['reason']}: evidence from the source text", 0.25),
                ],
                pacing="question",
            )
        )
    specs.append(
        BeatSpec(
            "recap",
            "recap_meaning",
            f"{p['recap']}: {roles.recap}",
            source_unit_ids=ids,
            visual=VisualIntent("recap_points", "recap the meaning and takeaway", ids),
        )
    )
    return specs, {}, findings
