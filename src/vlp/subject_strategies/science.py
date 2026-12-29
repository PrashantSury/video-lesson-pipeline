"""Sprint 14 (B2): science strategy.

Observe -> label -> explain mechanism -> apply / experiment (subject architecture).
Process/step units keep source order; diagram labels come from the source units only.
A reference-style warning applies: habitat grouping is not scientific taxonomy, so
classification claims that conflict between units are flagged for teacher review.
"""

from __future__ import annotations

from vlp.lessons.pedagogy_plan import Finding, VisualIntent
from vlp.subject_strategies._language import group_ordered
from vlp.subject_strategies.base import (
    BaseStrategy,
    BeatSpec,
    StrategyInput,
    StrategyProfileRules,
    literal,
    phrases,
    question_cues,
)

PROCESS_KINDS = frozenset({"step", "process", "experiment"})
DIAGRAM_KINDS = frozenset({"diagram", "label", "figure"})


class ScienceStrategy(BaseStrategy):
    strategy_id = "science"
    version = "b2.1"

    def build_specs(self, inp: StrategyInput) -> tuple[list[BeatSpec], dict[str, str], list[Finding]]:
        p = phrases(inp.medium)
        units = [u for u in inp.source_units if u.text.strip()]
        ids = [u.unit_id for u in units]
        depth = inp.depth_profile
        findings: list[Finding] = []
        title = inp.topic_title or (units[0].title if units else "")
        process = any(u.kind in PROCESS_KINDS for u in units)
        diagram = any(u.kind in DIAGRAM_KINDS for u in units)
        specs: list[BeatSpec] = [
            BeatSpec(
                "hook",
                "observe_hook",
                f"{p['hook']}: {title}",
                source_unit_ids=ids[:1],
                visual=VisualIntent("structured_text", "observation question from daily life", ids[:1]),
                pacing="question",
            )
        ]
        groups = group_ordered(units, 1 + StrategyProfileRules.extra_concept(depth))
        for n, group in enumerate(groups):
            gids = [u.unit_id for u in group]
            labels = [u.title for u in group if u.title]
            if n == 0 and (diagram or labels):
                visual = VisualIntent(
                    "labelled_diagram",
                    "label the parts named in the source",
                    gids,
                    crop_required=inp.source_mode == "textbook" and diagram,
                    semantic={"labels": labels},
                )
                role = "label_parts"
            else:
                visual = VisualIntent("annotated_text", "explain the concept with source statements", gids)
                role = "concept_explanation"
            specs.append(
                BeatSpec(
                    "concept",
                    role,
                    f"{p['concept']}: " + " ".join(f"{u.title}: {u.text}" if u.title else u.text for u in group),
                    literal_text=literal(group),
                    source_unit_ids=gids,
                    visual=visual,
                    cues=[("observation", literal(group), 0.4), ("narration", "explanation", 0.6)],
                )
            )
        guided = 1 + StrategyProfileRules.extra_guided(depth)
        ggroups = group_ordered(units, guided)
        for n in range(guided):
            group = ggroups[min(n, len(ggroups) - 1)] if ggroups else []
            gids = [u.unit_id for u in group]
            if process:
                visual = VisualIntent(
                    "process_diagram",
                    "show process steps in source order",
                    gids,
                    semantic={"steps": [{"unit_id": u.unit_id, "text": u.text} for u in group]},
                )
                role = "process_steps" if n == 0 else "mechanism_explanation"
            else:
                visual = VisualIntent("annotated_text", "guided cause-and-effect explanation", gids)
                role = "mechanism_explanation" if n == 0 else "application_example"
            specs.append(
                BeatSpec(
                    "guided_application",
                    role,
                    f"{p['guided']}: " + " ".join(u.text for u in group),
                    literal_text=literal(group),
                    source_unit_ids=gids,
                    visual=visual,
                    pacing="observation",
                )
            )
        specs.append(
            BeatSpec(
                "misconception",
                "scientific_misconception",
                f"{p['misconception']}: " + _misconception(units),
                source_unit_ids=ids,
                visual=VisualIntent("annotated_text", "contrast the misconception with the verified fact", ids),
            )
        )
        for n in range(1 + StrategyProfileRules.extra_practice(depth)):
            target = units[min(n, len(units) - 1)] if units else None
            tid = [target.unit_id] if target else []
            q = f"Explain why or how, using the concept: {target.title or target.text}" if target else "Explain the concept."
            specs.append(
                BeatSpec(
                    "practice",
                    "apply_concept",
                    f"{p['practice']}: {q}",
                    source_unit_ids=tid,
                    visual=VisualIntent("question_options", "application question with pause and reasoned answer", tid),
                    cues=question_cues(q, "answer from the source concept", "the mechanism explained above", inp.medium),
                    pacing="question",
                )
            )
        specs.append(
            BeatSpec(
                "recap",
                "recap_concept",
                f"{p['recap']}: " + "; ".join(u.title or u.text[:60] for u in units),
                source_unit_ids=ids,
                visual=VisualIntent("recap_points", "recap concept, labels and process", ids),
            )
        )
        findings.extend(_classification_conflicts(units))
        return specs, {}, findings


def _misconception(units: list) -> str:  # type: ignore[type-arg]
    text = " ".join(u.text.lower() for u in units)
    if any(w in text for w in ("habitat", "aquatic", "water", "जलचर", "अधिवास")):
        return "grouping by where an animal lives (habitat) is not the same as scientific classification"
    return "do not confuse observation with explanation; name the cause and the effect separately"


def _classification_conflicts(units: list) -> list[Finding]:  # type: ignore[type-arg]
    """Same subject named with different classes across units -> review (never auto-correct facts)."""
    seen: dict[str, tuple[str, str]] = {}
    out: list[Finding] = []
    for u in units:
        if not u.title:
            continue
        key = u.title.strip().lower()
        val = u.text.strip().lower()
        if key in seen and seen[key][0] != val:
            out.append(
                Finding(
                    "science_fact_conflict",
                    "review",
                    f"{u.title!r} is described differently in {seen[key][1]!r} and {u.unit_id!r}",
                    unit_id=u.unit_id,
                )
            )
        seen.setdefault(key, (val, u.unit_id))
    return out
