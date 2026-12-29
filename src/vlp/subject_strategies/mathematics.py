"""Sprint 14 (B2): mathematics strategy.

Teaching sequence (docs/vlp-2.0/08-subject-exam-architecture.md):
meaning -> model -> worked method -> misconception -> application.
Worked steps are recomputed by a deterministic arithmetic evaluator; a source step whose
stated result disagrees with the computation is flagged for review, never silently fixed.
"""

from __future__ import annotations

import ast
import operator
import re
from collections.abc import Callable
from typing import Any

from vlp.lessons.pedagogy_plan import Finding, VisualIntent
from vlp.subject_strategies.base import (
    BaseStrategy,
    BeatSpec,
    SourceUnit,
    StrategyInput,
    StrategyProfileRules,
    literal,
    phrases,
    question_cues,
)

_OPS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_EXPR = re.compile(r"(?P<lhs>[\d\s()+\-*/x×÷.%^]+?)\s*=\s*(?P<rhs>-?\d+(?:\.\d+)?)")


class MathCheckError(ValueError):
    """Expression outside the bounded arithmetic grammar."""


def _eval(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        v = _eval(node.operand)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 12:
            raise MathCheckError("exponent out of bounded range")
        try:
            return _OPS[type(node.op)](left, right)
        except ZeroDivisionError as exc:
            raise MathCheckError("division by zero") from exc
    raise MathCheckError("unsupported expression")


def evaluate(expr: str) -> float:
    """Evaluate a bounded arithmetic expression deterministically (no ``eval``)."""
    norm = expr.replace("×", "*").replace("x", "*").replace("÷", "/").replace("^", "**").strip()
    if not norm or not re.search(r"\d", norm):
        raise MathCheckError("no digits")
    if len(norm) > 120:
        raise MathCheckError("expression too long")
    try:
        tree = ast.parse(norm, mode="eval")
    except SyntaxError as exc:
        raise MathCheckError("syntax") from exc
    value = _eval(tree)
    return int(value) if float(value).is_integer() else round(value, 6)


def check_worked_steps(units: list[SourceUnit]) -> tuple[list[dict[str, Any]], list[Finding]]:
    """Recompute every ``lhs = rhs`` in unit text; report mismatches as review findings."""
    steps: list[dict[str, Any]] = []
    findings: list[Finding] = []
    for unit in units:
        for m in _EXPR.finditer(unit.text):
            lhs, rhs = m.group("lhs").strip(), m.group("rhs")
            if not re.search(r"[+\-*/x×÷^]", lhs):
                continue
            try:
                computed = evaluate(lhs)
            except MathCheckError:
                continue
            stated = float(rhs)
            ok = abs(computed - stated) < 1e-9
            steps.append({"unit_id": unit.unit_id, "expression": lhs, "stated": rhs, "computed": computed, "matches": ok})
            if not ok:
                findings.append(
                    Finding(
                        "math_step_mismatch",
                        "review",
                        f"step '{lhs} = {rhs}' computes to {computed}; needs teacher review",
                        unit_id=unit.unit_id,
                    )
                )
    return steps, findings


def _numbers(text: str) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)?", text)


class MathematicsStrategy(BaseStrategy):
    strategy_id = "mathematics"
    version = "b2.1"

    def build_specs(self, inp: StrategyInput) -> tuple[list[BeatSpec], dict[str, str], list[Finding]]:
        p = phrases(inp.medium)
        units = [u for u in inp.source_units if u.text.strip()]
        ids = [u.unit_id for u in units]
        steps, findings = check_worked_steps(units)
        depth = inp.depth_profile
        title = inp.topic_title or (units[0].title if units else "")
        specs: list[BeatSpec] = [
            BeatSpec(
                "hook",
                "meaning_hook",
                f"{p['hook']}: {title}. ",
                literal_text="",
                source_unit_ids=ids[:1],
                visual=VisualIntent("structured_text", "pose the topic question", ids[:1]),
                pacing="question",
            )
        ]
        groups = _groups(units, 1 + StrategyProfileRules.extra_concept(depth))
        for n, group in enumerate(groups, 1):
            gids = [u.unit_id for u in group]
            specs.append(
                BeatSpec(
                    "concept",
                    "concept_meaning" if n == 1 else "concept_model",
                    f"{p['concept']}: " + " ".join(f"{u.title}: {u.text}" if u.title else u.text for u in group),
                    literal_text=literal(group),
                    source_unit_ids=gids,
                    visual=VisualIntent("annotated_text", "show the concept with its source statement", gids),
                    cues=[("reading", literal(group), 0.4), ("narration", "explanation", 0.6)],
                    evidence_origin="source",
                )
            )
        guided_groups = _groups(units, 1 + StrategyProfileRules.extra_guided(depth))
        for n, group in enumerate(guided_groups, 1):
            gids = [u.unit_id for u in group]
            gsteps = [s for s in steps if s["unit_id"] in gids]
            specs.append(
                BeatSpec(
                    "guided_application",
                    "worked_steps" if n == 1 else "worked_steps_variation",
                    f"{p['guided']}: " + "; ".join(f"{s['expression']} = {s['computed']}" for s in gsteps)
                    if gsteps
                    else f"{p['guided']}: " + " ".join(u.text for u in group),
                    literal_text=literal(group),
                    source_unit_ids=gids,
                    visual=VisualIntent(
                        "worked_steps" if gsteps else "annotated_text",
                        "show rough work step by step",
                        gids,
                        semantic={"steps": gsteps},
                    ),
                    pacing="observation",
                )
            )
        specs.append(
            BeatSpec(
                "misconception",
                "common_error",
                f"{p['misconception']}: " + _misconception(steps),
                source_unit_ids=ids,
                visual=VisualIntent("worked_steps", "contrast the wrong and correct step", ids, semantic={"steps": steps}),
            )
        )
        practice_units = units[-1:]
        for n in range(1 + StrategyProfileRules.extra_practice(depth)):
            q, a, r = _practice(practice_units, steps, n)
            specs.append(
                BeatSpec(
                    "practice",
                    "practice_application",
                    f"{p['practice']}: {q}",
                    source_unit_ids=[u.unit_id for u in practice_units],
                    visual=VisualIntent(
                        "question_options",
                        "practice prompt with timed thinking pause",
                        [u.unit_id for u in practice_units],
                        semantic={"question": q, "answer": a},
                    ),
                    cues=question_cues(q, a, r, inp.medium),
                    pacing="question",
                    evidence_origin="generated" if steps else "source",
                )
            )
        specs.append(
            BeatSpec(
                "recap",
                "recap_method",
                f"{p['recap']}: " + "; ".join(u.title or u.text[:60] for u in units),
                source_unit_ids=ids,
                visual=VisualIntent("recap_points", "summarise method and checks", ids),
            )
        )
        return specs, {}, findings


def _groups(units: list[SourceUnit], n: int) -> list[list[SourceUnit]]:
    """Split ordered units into up to ``n`` contiguous groups (order preserved)."""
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


def _misconception(steps: list[dict[str, Any]]) -> str:
    if steps:
        s = steps[0]
        return f"check every step of {s['expression']} by recomputing it; the result must be {s['computed']}"
    return "check place value and operation order before writing the answer"


def _practice(units: list[SourceUnit], steps: list[dict[str, Any]], n: int) -> tuple[str, str, str]:
    if steps:
        s = steps[n % len(steps)]
        return (
            f"Work out {s['expression']} and explain each step.",
            str(s["computed"]),
            f"recomputing {s['expression']} gives {s['computed']}",
        )
    u = units[0] if units else None
    text = u.text if u else ""
    nums = _numbers(text)
    q = f"Explain the method used in: {text}" if text else "Explain the method."
    suffix = f" using {', '.join(nums)}" if nums else ""
    return q, "method explained with steps", "the answer follows the worked method" + suffix
